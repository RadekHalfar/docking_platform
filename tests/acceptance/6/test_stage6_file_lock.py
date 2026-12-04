"""Exit criterion "FileLock": no busy loop, no double holder after a stale lock, a token in the
lock file, a guarded `release()`, and a crashed holder's lock still broken.

Faults are injected at the `os` level (`os.rename`/`os.replace`/`os.unlink`/`os.remove` refuse
the lock; `os.open` is counted; `os.stat`/`os.fstat`/`os.lstat` hold a waiter at a barrier the
first time it sees the stale lock), so the checks do not depend on how `FileLock` is built
inside.

    python3 -m pytest tests/acceptance/6/test_stage6_file_lock.py -p no:cacheprovider
"""

from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path

import pytest
from stage6_support import same_path

pytestmark = pytest.mark.acceptance

TOKEN = re.compile(r"^[0-9a-f]{32}$")
AN_HOUR_AGO = 3600.0


def _make_stale(path: Path, content: str = "0123456789abcdef0123456789abcdef") -> float:
    path.write_text(content, encoding="utf-8")
    old = time.time() - AN_HOUR_AGO
    os.utime(path, (old, old))
    return old


# ---------------------------------------------------------------------------
# A stale lock that cannot be removed: no busy loop, timeout holds
# ---------------------------------------------------------------------------

class _Runaway(Exception):
    """Raised by the counting `os.open` to stop a loop that never sleeps."""


def test_a_stale_lock_that_cannot_be_removed_times_out_without_a_busy_loop(tmp_path, monkeypatch):
    """EC "FileLock": "When removing a stale lock keeps failing (rename and unlink raise
    `PermissionError`), `acquire()` raises `TimeoutError` within `timeout` + 0.5 s and makes at
    most `timeout / 0.05 + 5` open attempts" (R0-11)."""
    from common.file_io import FileLock

    lock = tmp_path / ".manifest.lock"
    _make_stale(lock)
    timeout = 1.0
    max_attempts = int(timeout / 0.05 + 5)
    attempts = []

    real_open, real_rename, real_replace = os.open, os.rename, os.replace
    real_unlink, real_remove = os.unlink, os.remove

    def is_lock(path) -> bool:
        # The lock itself, or the name it would be renamed to before the unlink.
        try:
            name = os.path.basename(os.fspath(path))
        except TypeError:
            return False
        return same_path(path, lock) or name.startswith(lock.name + ".stale")

    def counting_open(path, flags, *args, **kwargs):
        if same_path(path, lock) and flags & os.O_EXCL:
            attempts.append(time.monotonic())
            if len(attempts) > 2000:
                raise _Runaway(f"{len(attempts)} open attempts on the lock without a sleep")
        return real_open(path, flags, *args, **kwargs)

    def refusing(real):
        def wrapper(src, *args, **kwargs):
            if is_lock(src):
                raise PermissionError(13, "Permission denied (injected by the Stage 6 check)", os.fspath(src))
            return real(src, *args, **kwargs)
        return wrapper

    monkeypatch.setattr(os, "open", counting_open)
    monkeypatch.setattr(os, "rename", refusing(real_rename))
    monkeypatch.setattr(os, "replace", refusing(real_replace))
    monkeypatch.setattr(os, "unlink", refusing(real_unlink))
    monkeypatch.setattr(os, "remove", refusing(real_remove))

    started = time.monotonic()
    with pytest.raises(TimeoutError):
        FileLock(lock, timeout=timeout, stale_after=0.5).acquire()
    elapsed = time.monotonic() - started

    assert elapsed <= timeout + 0.5, f"acquire() took {elapsed:.2f}s for timeout={timeout}s"
    assert 1 <= len(attempts) <= max_attempts, f"{len(attempts)} open attempts (at most {max_attempts})"


# ---------------------------------------------------------------------------
# Two waiters that both observe one stale lock
# ---------------------------------------------------------------------------

def _run_two_waiters_on_one_stale_lock(tmp_path: Path, monkeypatch, attempt: int):
    from common.file_io import FileLock

    lock = tmp_path / f".race_{attempt}.lock"
    old_mtime = _make_stale(lock)
    barrier = threading.Barrier(2)
    waiters: set = set()
    held_barrier: set = set()
    guard = threading.Lock()
    inside = [0]
    max_inside = [0]
    errors: list = []

    def observe(result):
        """The first time a waiter sees the stale lock's age, hold it until the other waiter
        has seen it too (or 1 s passed: an implementation that lets only one waiter look)."""
        ident = threading.get_ident()
        if ident in waiters and ident not in held_barrier and abs(result.st_mtime - old_mtime) < 1.0:
            held_barrier.add(ident)
            try:
                barrier.wait(timeout=1.0)
            except threading.BrokenBarrierError:
                pass
        return result

    real_stat, real_fstat, real_lstat = os.stat, os.fstat, os.lstat
    with monkeypatch.context() as patched:
        patched.setattr(os, "stat", lambda *a, **k: observe(real_stat(*a, **k)))
        patched.setattr(os, "fstat", lambda *a, **k: observe(real_fstat(*a, **k)))
        patched.setattr(os, "lstat", lambda *a, **k: observe(real_lstat(*a, **k)))

        def waiter():
            waiters.add(threading.get_ident())
            try:
                fl = FileLock(lock, timeout=5.0, stale_after=1.0)
                fl.acquire()
                try:
                    with guard:
                        inside[0] += 1
                        max_inside[0] = max(max_inside[0], inside[0])
                    time.sleep(0.05)
                    with guard:
                        inside[0] -= 1
                finally:
                    fl.release()
            except Exception as exc:  # reported below
                errors.append(repr(exc))

        threads = [threading.Thread(target=waiter) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)
        assert not any(t.is_alive() for t in threads), "a waiter never finished"

    return lock, max_inside[0], errors, len(held_barrier)


def test_two_waiters_that_both_see_one_stale_lock_are_never_inside_together(tmp_path, monkeypatch):
    """EC "FileLock": "Two waiters that both observe one stale lock are never inside the lock at
    the same time (a test that makes both observe it before either breaks it, repeated 50
    times)" (R0-12)."""
    both_observed = 0
    for attempt in range(50):
        lock, max_inside, errors, observers = _run_two_waiters_on_one_stale_lock(tmp_path, monkeypatch, attempt)

        assert not errors, f"attempt {attempt}: {errors}"
        assert max_inside == 1, f"attempt {attempt}: {max_inside} holders inside the lock at once"
        assert not lock.exists(), f"attempt {attempt}: the lock file was left behind"
        both_observed += observers == 2

    # The barrier only proves something if both waiters really looked at the stale lock.
    assert both_observed >= 45, f"both waiters observed the stale lock in only {both_observed}/50 attempts"


# ---------------------------------------------------------------------------
# Token and release()
# ---------------------------------------------------------------------------

def test_the_lock_file_holds_its_holders_token(tmp_path):
    """EC "FileLock": "The lock file holds its holder's token" — 32 hex characters (public
    interface), a fresh one per acquisition."""
    from common.file_io import FileLock

    lock = tmp_path / ".token.lock"
    seen = []
    for _ in range(2):
        with FileLock(lock):
            token = lock.read_text(encoding="utf-8").strip()
            assert TOKEN.match(token), repr(token)
            seen.append(token)
        assert not lock.exists(), "release() did not remove its own lock"
    assert seen[0] != seen[1], "two acquisitions wrote the same token"


def test_release_leaves_a_lock_file_that_holds_another_token(tmp_path):
    """EC "FileLock": "`release()` leaves a lock file that holds another token in place" (the
    lock was broken and re-taken by someone else while this holder overstayed)."""
    from common.file_io import FileLock

    lock = tmp_path / ".taken_over.lock"
    other = "f" * 32
    fl = FileLock(lock)
    fl.acquire()
    with open(lock, "w", encoding="utf-8") as handle:  # another holder's lock now sits here
        handle.write(other)

    fl.release()

    assert lock.exists(), "release() removed a lock it no longer holds"
    assert lock.read_text(encoding="utf-8") == other


@pytest.mark.parametrize("content", ["0123456789abcdef0123456789abcdef", ""],
                         ids=["token_lock", "empty_lock_from_an_older_version"])
def test_a_crashed_holders_lock_is_still_broken_and_acquired(tmp_path, content):
    """EC "FileLock": "A crashed holder's lock (older than `stale_after`) is still broken and
    acquired, as today." Also a lock left empty by the version before this stage."""
    from common.file_io import FileLock

    lock = tmp_path / ".crashed.lock"
    _make_stale(lock, content)

    started = time.monotonic()
    fl = FileLock(lock, timeout=3.0, stale_after=1.0)
    fl.acquire()
    try:
        assert time.monotonic() - started < 3.0
        token = lock.read_text(encoding="utf-8").strip()
        assert TOKEN.match(token) and token != content, repr(token)
    finally:
        fl.release()
    assert not lock.exists()
    leftovers = sorted(p.name for p in tmp_path.iterdir())
    assert leftovers == [], f"breaking the lock left files behind: {leftovers}"


def test_a_live_lock_still_times_out(tmp_path):
    """Negative case: a lock younger than `stale_after` is never broken; the waiter gets
    `TimeoutError` after about `timeout`."""
    from common.file_io import FileLock

    lock = tmp_path / ".live.lock"
    holder = FileLock(lock)
    holder.acquire()
    try:
        started = time.monotonic()
        with pytest.raises(TimeoutError):
            FileLock(lock, timeout=0.5, stale_after=30.0).acquire()
        elapsed = time.monotonic() - started
        assert 0.45 <= elapsed <= 1.0, elapsed
    finally:
        holder.release()
    assert not lock.exists()
