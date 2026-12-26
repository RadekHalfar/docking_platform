"""The OS lock a live run holds on its Job (`common.run_lock`) and the Job's run guard
(`services.llm_orchestrator.job_run`).

The lock is the kernel's (`fcntl.flock` on Linux, `msvcrt.locking` on Windows): each open is its own
owner, so a second holder in the same process is refused as one in another process is, and the OS
frees it when the holder's process dies.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from common.run_lock import try_hold
from services.llm_orchestrator.job_run import RUN_LOCK_NAME, JobAlreadyRunning, held_run

REPO = Path(__file__).resolve().parents[1]


def test_a_free_lock_is_held_and_a_second_holder_is_refused(tmp_path):
    lock = tmp_path / "x.lock"
    first = try_hold(lock)
    assert first is not None
    try:
        assert try_hold(lock) is None
    finally:
        first.release()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_the_lock_file_another_uid_runs_the_job_as_can_open(tmp_path, umask_022):
    """The CLI may run as root and the GUI as uid 1000 on the same Job; each opens the file to
    lock it, so it is readable and writable by every uid whatever the umask."""
    lock = tmp_path / "x.lock"
    try_hold(lock).release()

    assert lock.stat().st_mode & 0o777 == 0o666


def test_a_lock_call_that_raises_closes_the_file_and_passes_its_error_on(tmp_path, monkeypatch):
    import os

    from common import run_lock

    opened = []

    def refusing(fd):
        opened.append(fd)
        raise OSError("the lock call failed")

    monkeypatch.setattr(run_lock, "_lock", refusing)
    with pytest.raises(OSError, match="the lock call failed"):
        try_hold(tmp_path / "x.lock")

    [fd] = opened
    with pytest.raises(OSError):
        os.fstat(fd)  # closed


def test_a_released_lock_can_be_held_again(tmp_path):
    lock = tmp_path / "x.lock"
    try_hold(lock).release()
    again = try_hold(lock)
    assert again is not None
    again.release()


def test_release_twice_is_harmless(tmp_path):
    handle = try_hold(tmp_path / "x.lock")
    handle.release()
    handle.release()

    again = try_hold(tmp_path / "x.lock")
    assert again is not None
    again.release()


def test_the_lock_file_is_left_in_place(tmp_path):
    lock = tmp_path / "x.lock"
    try_hold(lock).release()
    assert lock.exists()


def _child_holding(lock: Path, started: Path) -> subprocess.Popen:
    code = textwrap.dedent(f"""
        import sys, time
        sys.path.insert(0, {str(REPO)!r})
        from common.run_lock import try_hold
        handle = try_hold({str(lock)!r})
        assert handle is not None
        open({str(started)!r}, "w").close()
        while True:
            time.sleep(1)
    """)
    return subprocess.Popen([sys.executable, "-c", code], stderr=subprocess.PIPE)


def _wait(path: Path, process: subprocess.Popen) -> None:
    deadline = time.monotonic() + 60
    while not path.exists():
        assert process.poll() is None, process.stderr.read().decode("utf-8", "replace")
        assert time.monotonic() < deadline, "the child did not take the lock"
        time.sleep(0.05)


def test_a_lock_held_by_another_process_is_refused_and_freed_when_it_dies(tmp_path):
    lock, started = tmp_path / "x.lock", tmp_path / "started"
    child = _child_holding(lock, started)
    try:
        _wait(started, child)
        assert try_hold(lock) is None
    finally:
        child.kill()
        child.wait(30)
        child.stderr.close()
    handle = try_hold(lock)
    assert handle is not None
    handle.release()


def test_held_run_refuses_a_second_run_of_the_job(tmp_path):
    with held_run(tmp_path):
        with pytest.raises(JobAlreadyRunning, match="already running"):
            with held_run(tmp_path):
                pass
    assert (tmp_path / RUN_LOCK_NAME).exists()
    assert RUN_LOCK_NAME.endswith(".lock")


def test_held_run_frees_the_job_when_the_run_raises(tmp_path):
    with pytest.raises(KeyboardInterrupt):
        with held_run(tmp_path):
            raise KeyboardInterrupt
    with held_run(tmp_path):
        pass


def test_the_refusal_names_the_job(tmp_path):
    job = tmp_path / "job_x"
    job.mkdir()
    with held_run(job):
        with pytest.raises(JobAlreadyRunning) as refused:
            with held_run(job):
                pass
    assert "job_x" in str(refused.value) and refused.value.job_id == "job_x"
