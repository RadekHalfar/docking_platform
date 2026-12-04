"""Shared file I/O utilities for JSON persistence."""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


def atomic_write_json(
    path: str | Path, payload: Dict[str, Any], indent: int = 2, mode: Optional[int] = None
) -> None:
    """Atomically write a JSON dictionary to disk.

    The payload goes to a temporary file of its own beside *path*, which then
    replaces *path*, so a reader sees the old file or the new one, never part
    of one, and concurrent writers never share a temporary file. Any failure
    removes the temporary file and leaves *path* as it was.

    The temporary file is always new, created with *mode* (e.g. ``0o600`` for
    a file holding a secret, so it is never readable by others) or else
    ``0o666``; the umask applies to both, so a shared file stays readable by
    the other uid as before.
    """
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    tmp_path = output_path.parent / f".{output_path.name}.{uuid.uuid4().hex}.tmp"
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666 if mode is None else mode)
    try:
        try:
            handle = os.fdopen(fd, "w", encoding="utf-8")
        except BaseException:
            os.close(fd)
            raise
        with handle as f:
            json.dump(payload, f, indent=indent)
        _replace_with_retry(tmp_path, output_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


# On Windows, os.replace onto a target that another writer is replacing at
# that moment raises PermissionError; on Linux the first attempt succeeds.
_REPLACE_ATTEMPTS = 20
_REPLACE_RETRY_SECONDS = 0.01


def _replace_with_retry(source: Path, target: Path) -> None:
    for attempt in range(_REPLACE_ATTEMPTS):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == _REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(_REPLACE_RETRY_SECONDS)


class JsonFileError(Exception):
    """A JSON file exists but cannot be used; ``path`` names it."""

    def __init__(self, path: str | Path, reason: str):
        self.path = Path(path)
        self.reason = reason
        super().__init__(f"{self.path}: {reason}")

    def __str__(self) -> str:
        return f"{self.path}: {self.reason}"


class CorruptJsonError(JsonFileError, ValueError):
    """The file was read but is not valid UTF-8 JSON holding an object."""


class UnreadableJsonError(JsonFileError, OSError):
    """The file is there but could not be read (a directory, no permission)."""


def load_json_dict(path: str | Path) -> Optional[Dict[str, Any]]:
    """Load a JSON file expected to contain an object.

    Returns ``None`` only when the file does not exist. Raises
    :class:`UnreadableJsonError` when it cannot be read and
    :class:`CorruptJsonError` when it is not UTF-8 JSON holding an object,
    with the original exception as the cause: a caller that would otherwise
    start afresh must not mistake a damaged file for a missing one.
    """
    input_path = Path(path)
    try:
        with open(input_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise UnreadableJsonError(input_path, f"cannot be read ({exc.__class__.__name__}: {exc})") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CorruptJsonError(input_path, f"is not valid JSON ({exc})") from exc

    if not isinstance(data, dict):
        raise CorruptJsonError(input_path, f"holds a JSON {type(data).__name__}, not an object")
    return data


def load_json_dict_or_none(path: str | Path) -> Optional[Dict[str, Any]]:
    """:func:`load_json_dict` for a reader that can do without the file:
    ``None`` for a missing, corrupt or unreadable one, with a warning for the
    last two."""
    try:
        return load_json_dict(path)
    except JsonFileError as exc:
        logger.warning("Ignoring unusable JSON file %s", exc)
        return None


class FileLock:
    """Cross-platform advisory lock via exclusive file creation.

    Serializes a read-modify-write sequence (e.g. "read a JSON manifest,
    bump a counter, write it back") across threads *and* separate processes
    that all lock the same path, without depending on fcntl (POSIX-only) or
    msvcrt (Windows-only). Not a kernel-enforced lock -- it only protects
    callers that go through this class for the same lock_path.

    A lock file left behind by a process that crashed while holding it would
    otherwise wedge every future run forever; stale_after bounds how long a
    lock can be held before a new acquirer is allowed to break it.
    """

    def __init__(self, lock_path: str | Path, timeout: float = 10.0, stale_after: float = 30.0):
        self.lock_path = Path(lock_path)
        self.timeout = timeout
        self.stale_after = stale_after
        self._fd: Optional[int] = None

    def acquire(self) -> None:
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                self._fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                return
            except FileExistsError:
                pass

            try:
                age = time.time() - self.lock_path.stat().st_mtime
            except OSError:
                age = None  # lock file vanished between the open() failing and this stat()

            if age is not None and age > self.stale_after:
                # NOTE (known gap): two waiters can both see the same lock as
                # stale. The first unlinks it and creates its own; the second
                # then unlinks *that* one and creates another, so both hold
                # it. release() also unlinks whatever lock file is there. It
                # needs a crashed holder plus two writers waiting at once.
                # Fix if a lost update to a shared manifest is seen after a
                # crash: break a stale lock by renaming it to a unique name
                # (atomic, so only one waiter succeeds), and write a token
                # into the lock file for release() to check before unlinking.
                try:
                    self.lock_path.unlink()
                except OSError:
                    pass
                continue

            if time.monotonic() >= deadline:
                raise TimeoutError(f"Could not acquire lock {self.lock_path} within {self.timeout}s")
            time.sleep(0.05)

    def release(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None
        try:
            self.lock_path.unlink()
        except OSError:
            pass

    def __enter__(self) -> "FileLock":
        self.acquire()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.release()
