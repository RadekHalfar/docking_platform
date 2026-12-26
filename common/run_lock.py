"""A non-blocking OS lock on a file, held for as long as a process needs it.

The kernel's own lock (``fcntl.flock`` on POSIX, ``msvcrt.locking`` on Windows), not
:class:`common.file_io.FileLock`'s exclusive-create file: the OS frees it the moment the holding
process dies, so a crashed holder never blocks the next one and no staleness threshold is needed.
Each :func:`try_hold` opens the file anew, and each open is its own owner, so two holders in one
process refuse each other as two processes do.

The lock file is left in place on release: removing it would race an opener that already holds
the old file open and would lock a file no longer at the path.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

if sys.platform == "win32":
    import msvcrt

    def _lock(fd: int) -> bool:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _lock(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


class RunLockHandle:
    """A held lock; :meth:`release` (or the process's end) frees it."""

    def __init__(self, fd: int):
        self._fd: Optional[int] = fd

    def release(self) -> None:
        """Unlock and close; a second call does nothing."""
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            _unlock(fd)
        finally:
            os.close(fd)


def try_hold(path: "str | Path") -> Optional[RunLockHandle]:
    """The lock on *path* (created if missing), or None when another holder has it. Raises
    ``OSError`` when the file cannot be opened.

    A file this call creates is made readable and writable by every uid, whatever the umask:
    the front ends may run as different users (a root CLI container, the GUI as uid 1000) and
    each must open it to lock it. Best effort, as for every shared Job file."""
    # Follows a symlink planted at *path*: open with O_NOFOLLOW and chmod the descriptor if the
    # platform ever runs where other local users can write the Job folder.
    created = not os.path.exists(path)
    fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o666)
    if created:
        try:
            os.chmod(path, 0o666)
        except OSError:
            pass  # not the owner (another opener created it first), or no POSIX modes here
    try:
        if not _lock(fd):
            os.close(fd)
            return None
    except BaseException:
        os.close(fd)
        raise
    return RunLockHandle(fd)
