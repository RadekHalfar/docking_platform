"""Shared file I/O utilities for JSON persistence."""

from __future__ import annotations

import json
import logging
import os
import random
import re
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)


# On Windows, os.replace onto a target another process has open (a reader,
# or a writer replacing it at that moment) and unlinking a file a waiter has
# open both raise PermissionError for a moment; on Linux the first attempt
# succeeds. Such a call is retried for this long before the error stands.
# Several writers on one path keep each other busy for tens of milliseconds
# at a time, and longer on a loaded host, so the window is seconds rather
# than the one refusal it takes on an idle one.
_WINDOWS_RETRY_SECONDS = 2.0
_WINDOWS_RETRY_POLL_SECONDS = 0.01
_WINDOWS_RETRY_MAX_POLL_SECONDS = 0.04
_WINDOWS = os.name == "nt"


def retry_while_busy(action: Callable[[], object], retry_seconds: float = _WINDOWS_RETRY_SECONDS) -> None:
    """Run *action*, retrying it while it raises PermissionError, for up to
    *retry_seconds*; the last PermissionError is raised.

    Each wait is half again as long as the one before, up to a cap, and
    jittered, so writers that collide do not go on retrying in lockstep.
    """
    deadline = time.monotonic() + retry_seconds
    wait = _WINDOWS_RETRY_POLL_SECONDS
    while True:
        try:
            action()
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(wait * (0.5 + random.random()))
            wait = min(wait * 1.5, _WINDOWS_RETRY_MAX_POLL_SECONDS)


def atomic_write_bytes(
    path: str | Path,
    data: bytes,
    mode: Optional[int] = None,
    retry_seconds: float = _WINDOWS_RETRY_SECONDS,
) -> None:
    """Atomically write *data* to *path*.

    The data goes to a temporary file of its own beside *path*, is flushed
    to disk, and then replaces *path*, so a reader sees the old file or the
    new one, never part of one (also after a host crash), and concurrent
    writers never share a temporary file. Any failure removes the temporary
    file and leaves *path* as it was.

    The temporary file is always new, created with *mode* (e.g. ``0o600`` for
    a file holding a secret, so it is never readable by others, or ``0o644``
    for a file other containers read) or else ``0o666``; the umask applies to
    both. A replace Windows refuses because another process has *path* open
    is retried for *retry_seconds*.
    """
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    tmp_path = output_path.parent / f".{output_path.name}.{uuid.uuid4().hex}.tmp"
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                 0o666 if mode is None else mode)
    try:
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view):]
            os.fsync(fd)
        finally:
            os.close(fd)
        retry_while_busy(lambda: os.replace(tmp_path, output_path), retry_seconds)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def atomic_write_json(
    path: str | Path,
    payload: Dict[str, Any],
    indent: Optional[int] = 2,
    mode: Optional[int] = None,
    retry_seconds: float = _WINDOWS_RETRY_SECONDS,
) -> None:
    """Atomically write a JSON dictionary to disk, as UTF-8 text through
    :func:`atomic_write_bytes` (which documents the guarantees and *mode*)."""
    atomic_write_bytes(path, json.dumps(payload, indent=indent).encode("utf-8"), mode, retry_seconds)


_TOKEN_PATTERN = re.compile(r"[0-9a-f]{32}")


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

    The lock file holds its holder's token (32 hex characters). Breaking a
    stale lock holding token T needs the guard file ``<lock>.break-T``,
    created exclusively, so only one waiter breaks it; that waiter re-reads
    the token under the guard and renames the lock away only if T is still
    there. (A bare rename would move whatever lock sits at the path, so a
    second waiter that judged the *old* lock stale could move the *new*
    holder's lock away.) ``release()`` removes the lock only while it holds
    its own token. Revisit (.scratch/stage19b-findings/issues/01-filelock-stale-break-window.md):
    the remaining gap, a holder that outlives stale_after and releases inside
    the breaker's re-read-to-rename window. Fix: compare the token after the
    rename and move the lock back when it is not the stale one. Trigger: a lock
    seen broken under a live holder.

    On Windows, opening or removing a lock file that another thread has open
    or is deleting raises PermissionError; that counts as "busy".
    """

    _POLL_SECONDS = 0.05

    def __init__(self, lock_path: str | Path, timeout: float = 10.0, stale_after: float = 30.0):
        self.lock_path = Path(lock_path)
        self.timeout = timeout
        self.stale_after = stale_after
        self._fd: Optional[int] = None
        self._token: Optional[str] = None

    def acquire(self) -> None:
        deadline = time.monotonic() + self.timeout
        while True:
            if self._try_create():
                return
            # A successful break retries the create at once; every other path
            # (a failed break, a vanished or live lock) waits, so timeout holds.
            if self._break_if_stale() and self._try_create():
                return
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"Could not acquire lock {self.lock_path} within {self.timeout}s; "
                    f"a lock left by a crashed holder clears after {self.stale_after}s"
                )
            time.sleep(self._POLL_SECONDS)

    def _try_create(self) -> bool:
        try:
            fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666)
        except FileExistsError:
            return False
        except PermissionError:
            # Windows refuses to create a lock file that another thread has
            # open or is deleting: busy. Elsewhere it means the folder is
            # not writable, which waiting cannot fix.
            if _WINDOWS or self.lock_path.exists():
                return False
            raise
        token = uuid.uuid4().hex
        try:
            os.write(fd, token.encode("ascii"))
        except BaseException:
            os.close(fd)
            self.lock_path.unlink(missing_ok=True)
            raise
        self._fd, self._token = fd, token
        return True

    def _read_token(self) -> Optional[str]:
        """The lock file's content, or None if it is gone or cannot be read."""
        try:
            with open(self.lock_path, "r", encoding="ascii", errors="replace") as f:
                return f.read().strip()
        except OSError:
            return None

    def _stale_age(self) -> Optional[float]:
        """The lock file's age if it is older than stale_after, else None."""
        try:
            age = time.time() - self.lock_path.stat().st_mtime
        except OSError:
            return None  # the lock vanished since the token was read
        return age if age > self.stale_after else None

    def _break_if_stale(self) -> bool:
        """Remove the lock if it is stale and this waiter wins its guard;
        True if it was removed."""
        # The token first, then the age: a lock replaced in between shows a
        # young age, so a new holder is never judged by its predecessor's age.
        seen = self._read_token()
        if seen is None or self._stale_age() is None:
            return False

        suffix = seen if _TOKEN_PATTERN.fullmatch(seen) else "unknown"
        guard = self.lock_path.with_name(f"{self.lock_path.name}.break-{suffix}")
        try:
            os.close(os.open(str(guard), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666))
        except FileExistsError:
            self._clear_stale_guard(guard)
            return False
        except PermissionError:
            return False

        try:
            if self._read_token() != seen or self._stale_age() is None:
                return False  # someone else broke it (and maybe re-took it) first
            moved = self.lock_path.with_name(f"{self.lock_path.name}.stale-{uuid.uuid4().hex}")
            try:
                os.rename(self.lock_path, moved)
            except OSError:
                return False
            try:
                os.unlink(moved)
            except OSError:
                logger.warning("Could not remove the broken lock %s", moved)
            logger.warning("Broke the stale lock %s", self.lock_path)
            return True
        finally:
            try:
                os.unlink(guard)
            except OSError:
                pass

    def _clear_stale_guard(self, guard: Path) -> None:
        """Remove a guard left by a breaker that crashed between two calls."""
        try:
            if time.time() - guard.stat().st_mtime > self.stale_after:
                os.unlink(guard)
        except OSError:
            pass

    def release(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None
        token, self._token = self._token, None
        if token is None:
            return
        current = self._read_token()
        if current != token:
            if current is not None:
                logger.warning(
                    "Lock %s was broken while held past %ss; leaving the new holder's lock",
                    self.lock_path, self.stale_after,
                )
            return
        def unlink() -> None:
            # Windows: a waiter may have the file open to read its token.
            self.lock_path.unlink(missing_ok=True)

        try:
            retry_while_busy(unlink)
        except PermissionError as exc:
            # Raising here would replace any exception leaving the locked
            # section; the leftover holds our token and is broken as stale.
            logger.warning("Could not remove the released lock %s (%s); it clears after %ss",
                           self.lock_path, exc, self.stale_after)

    def __enter__(self) -> "FileLock":
        self.acquire()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.release()
