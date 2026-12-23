"""Tests for shared file and path utility helpers."""

import os
import platform
import time
from pathlib import Path

import pytest

from common.file_io import (
    CorruptJsonError,
    FileLock,
    UnreadableJsonError,
    atomic_write_json,
    load_json_dict,
    load_json_dict_or_none,
)
from common.path_utils import from_container_path, normalize_path_for_docker, to_container_path


def test_atomic_write_json_and_load_json_dict_roundtrip(tmp_path):
    """Atomic write helper should persist dict payloads readable by loader."""
    output_path = tmp_path / "nested" / "meta.json"
    payload = {"alpha": 1, "beta": {"x": True}}

    atomic_write_json(output_path, payload)
    loaded = load_json_dict(output_path)

    assert loaded == payload


@pytest.mark.skipif(platform.system() == "Windows", reason="POSIX file modes")
def test_atomic_write_json_applies_a_mode_and_otherwise_keeps_the_umask_default(tmp_path):
    secret, plain = tmp_path / "secret.json", tmp_path / "plain.json"
    # A leftover temp file from a crashed write, readable by everyone.
    leftover = tmp_path / "secret.json.tmp"
    leftover.write_text("{}")
    leftover.chmod(0o644)

    atomic_write_json(secret, {"key": "s"}, mode=0o600)
    atomic_write_json(plain, {"key": "p"})

    assert secret.stat().st_mode & 0o777 == 0o600
    assert load_json_dict(secret) == {"key": "s"}
    assert plain.stat().st_mode & 0o777 == 0o666 & ~_umask()


def test_atomic_write_json_leaves_no_temp_file_when_the_dump_fails(tmp_path):
    target = tmp_path / "manifest.json"
    target.write_text('{"kept": 1}', encoding="utf-8")

    with pytest.raises(TypeError):
        atomic_write_json(target, {"bad": object()})

    assert sorted(p.name for p in tmp_path.iterdir()) == ["manifest.json"]
    assert load_json_dict(target) == {"kept": 1}


def test_atomic_write_json_retries_a_transient_permission_error_on_replace(tmp_path, monkeypatch):
    """Windows refuses a replace while another writer replaces the same target."""
    target = tmp_path / "manifest.json"
    real_replace = os.replace
    failures = iter([PermissionError(13, "busy"), PermissionError(13, "busy")])

    def flaky_replace(src, dst):
        failure = next(failures, None)
        if failure is not None:
            raise failure
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", flaky_replace)
    atomic_write_json(target, {"n": 1})

    assert load_json_dict(target) == {"n": 1}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["manifest.json"]


def _umask() -> int:
    import os

    current = os.umask(0)
    os.umask(current)
    return current


def test_load_json_dict_refuses_non_object_json_as_corrupt(tmp_path):
    """A caller expecting an object must not mistake a list for "no file"."""
    output_path = tmp_path / "list_payload.json"
    output_path.write_text("[1, 2, 3]", encoding="utf-8")

    with pytest.raises(CorruptJsonError) as caught:
        load_json_dict(output_path)
    assert caught.value.path == output_path


def test_load_json_dict_refuses_truncated_json_as_corrupt(tmp_path):
    output_path = tmp_path / "manifest.json"
    output_path.write_text('{"current_revision": 3, "ev', encoding="utf-8")

    with pytest.raises(CorruptJsonError, match="manifest.json"):
        load_json_dict(output_path)


def test_load_json_dict_returns_none_only_for_a_missing_file(tmp_path):
    assert load_json_dict(tmp_path / "absent.json") is None


def test_load_json_dict_refuses_a_directory_as_unreadable(tmp_path):
    folder = tmp_path / "folder.json"
    folder.mkdir()

    with pytest.raises(UnreadableJsonError):
        load_json_dict(folder)


def test_load_json_dict_or_none_reads_a_corrupt_file_as_none(tmp_path):
    output_path = tmp_path / "bad.json"
    output_path.write_text("{", encoding="utf-8")

    assert load_json_dict_or_none(output_path) is None


def test_normalize_path_for_docker_converts_backslashes():
    """Path separator normalization should be platform-agnostic."""
    assert normalize_path_for_docker("demo\\folder\\file.pdb") == "demo/folder/file.pdb"


def test_to_container_path_maps_workspace_relative_paths(tmp_path):
    """Paths under workspace root should be mapped into /app container path."""
    workspace_root = tmp_path / "workspace"
    target_file = workspace_root / "orchestrator_output" / "job_x" / "workflow.json"
    target_file.parent.mkdir(parents=True, exist_ok=True)
    target_file.write_text("{}", encoding="utf-8")

    mapped = to_container_path(str(target_file), workspace_root=workspace_root)
    assert mapped.endswith("/orchestrator_output/job_x/workflow.json")
    assert mapped.startswith("/app/")


@pytest.mark.skipif(platform.system() != "Windows", reason="Windows drive-letter paths only")
def test_to_container_path_preserves_absolute_windows_drive_style():
    """Absolute Windows paths should stay drive-qualified and slash-normalized."""
    mapped = to_container_path("C:\\Users\\test\\file.pdbqt", workspace_root=Path.cwd())
    assert mapped == "C:/Users/test/file.pdbqt"


# ---------------------------------------------------------------------------
# from_container_path -- reverse direction (CLI reading a
# prepared-protein path an MCP service returned, e.g. "/app/orchestrator_
# output/job_x/..."). Shared by the GUI (ui/core) and nlp_orchestrator.py.
# ---------------------------------------------------------------------------

def test_from_container_path_maps_default_container_root(tmp_path):
    local_root = tmp_path / "orchestrator_output"
    mapped = from_container_path(
        "/app/orchestrator_output/job_x/prepared/6lu7_prepared.pdb", local_root
    )
    assert mapped == local_root / "job_x" / "prepared" / "6lu7_prepared.pdb"


def test_from_container_path_custom_container_root(tmp_path):
    local_root = tmp_path / "orchestrator_output"
    mapped = from_container_path(
        "/workspace/orchestrator_output/job_x/file.pdb",
        local_root,
        container_root="/workspace/orchestrator_output",
    )
    assert mapped == local_root / "job_x" / "file.pdb"


def test_from_container_path_returns_unchanged_path_outside_container_root(tmp_path):
    local_root = tmp_path / "orchestrator_output"
    already_local = str(local_root / "job_x" / "file.pdb")
    mapped = from_container_path(already_local, local_root)
    assert mapped == Path(already_local)


def test_from_container_path_normalizes_backslashes(tmp_path):
    local_root = tmp_path / "orchestrator_output"
    mapped = from_container_path(
        "/app/orchestrator_output/job_x\\prepared\\6lu7_prepared.pdb", local_root
    )
    assert mapped == local_root / "job_x" / "prepared" / "6lu7_prepared.pdb"


def test_from_container_path_is_inverse_of_to_container_path(tmp_path):
    """Round-trip: to_container_path() then from_container_path() should
    recover the original local file (this is exactly what happens when the
    orchestrator sends a path to an MCP service and later reads a result
    path that service derived from it)."""
    workspace_root = tmp_path / "workspace"
    local_root = workspace_root / "orchestrator_output"
    target_file = local_root / "job_x" / "prepared" / "6lu7_prepared.pdb"
    target_file.parent.mkdir(parents=True, exist_ok=True)
    target_file.write_text("ATOM", encoding="utf-8")

    container_path = to_container_path(str(target_file), workspace_root=workspace_root)
    recovered = from_container_path(container_path, local_root)

    assert recovered == target_file
    assert recovered.read_text(encoding="utf-8") == "ATOM"


# --- FileLock: a crashed holder's lock is broken once stale; a live one times out ---

def _leftover_lock(path: Path, age_seconds: float) -> Path:
    path.write_text("")
    then = time.time() - age_seconds
    os.utime(path, (then, then))
    return path


def test_a_stale_lock_left_by_a_crashed_holder_is_broken_and_acquired(tmp_path):
    lock_path = _leftover_lock(tmp_path / "manifest.lock", age_seconds=120)
    lock = FileLock(lock_path, timeout=0.5, stale_after=30)

    started = time.monotonic()
    lock.acquire()
    try:
        assert time.monotonic() - started < 0.5  # broken at once, not after the timeout
        assert lock._fd is not None
        assert time.time() - lock_path.stat().st_mtime < 30  # our own, freshly created file
    finally:
        lock.release()
    assert not lock_path.exists()


def test_a_live_lock_is_not_broken_and_the_wait_times_out(tmp_path):
    lock_path = _leftover_lock(tmp_path / "manifest.lock", age_seconds=1)
    lock = FileLock(lock_path, timeout=0.2, stale_after=30)

    started = time.monotonic()
    with pytest.raises(TimeoutError, match="Could not acquire lock .*manifest.lock within 0.2s"):
        lock.acquire()

    assert time.monotonic() - started >= 0.2
    assert lock._fd is None
    assert lock_path.exists()  # the live holder's lock is left alone


def test_a_lock_released_between_the_failed_open_and_the_age_check_is_acquired(tmp_path, monkeypatch):
    lock_path = _leftover_lock(tmp_path / "manifest.lock", age_seconds=1)
    real_stat = Path.stat
    calls = []

    def stat_after_the_holder_released(self, *args, **kwargs):
        if self == lock_path and not calls:
            calls.append(self)
            os.remove(self)  # the holder releases right after our open() failed
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", stat_after_the_holder_released)

    with FileLock(lock_path, timeout=1.0, stale_after=30) as lock:
        assert lock._fd is not None
        assert calls == [lock_path]
    assert not lock_path.exists()


def test_the_lock_file_holds_the_holders_token(tmp_path):
    lock_path = tmp_path / "manifest.lock"
    with FileLock(lock_path):
        token = lock_path.read_text(encoding="utf-8")
    assert len(token) == 32 and int(token, 16) >= 0


def test_release_leaves_a_lock_that_another_holder_took_over(tmp_path):
    lock_path = tmp_path / "manifest.lock"
    lock = FileLock(lock_path)
    lock.acquire()
    os.close(lock._fd)
    lock._fd = None
    lock_path.write_text("a" * 32, encoding="utf-8")  # broken and re-taken while we overstayed

    lock.release()

    assert lock_path.read_text(encoding="utf-8") == "a" * 32


def test_a_stale_lock_that_cannot_be_removed_still_times_out(tmp_path, monkeypatch):
    lock_path = _leftover_lock(tmp_path / "manifest.lock", age_seconds=120)
    real_rename, real_unlink = os.rename, os.unlink

    def refuse_for_the_lock(real):
        def wrapper(src, *args, **kwargs):
            if Path(src).name.startswith("manifest.lock") and ".break-" not in Path(src).name:
                raise PermissionError(13, "denied", str(src))
            return real(src, *args, **kwargs)
        return wrapper

    monkeypatch.setattr(os, "rename", refuse_for_the_lock(real_rename))
    monkeypatch.setattr(os, "unlink", refuse_for_the_lock(real_unlink))

    started = time.monotonic()
    with pytest.raises(TimeoutError):
        FileLock(lock_path, timeout=0.3, stale_after=30).acquire()
    assert time.monotonic() - started < 1.0


def test_the_context_manager_creates_and_removes_the_lock(tmp_path):
    lock_path = tmp_path / "manifest.lock"
    with FileLock(lock_path):
        assert lock_path.exists()
        with pytest.raises(TimeoutError):
            FileLock(lock_path, timeout=0.1).acquire()  # a second caller waits
    assert not lock_path.exists()


# ---------------------------------------------------------------------------
# Failure paths found by mutation testing
# ---------------------------------------------------------------------------

def _open_fds() -> int:
    return len(os.listdir("/proc/self/fd")) if os.path.isdir("/proc/self/fd") else -1


def test_atomic_write_json_closes_the_descriptor_when_the_write_fails(tmp_path, monkeypatch):
    target = tmp_path / "manifest.json"
    before = _open_fds()

    def failing_write(*args, **kwargs):
        raise MemoryError("injected")

    monkeypatch.setattr(os, "write", failing_write)
    with pytest.raises(MemoryError):
        atomic_write_json(target, {"n": 1})
    monkeypatch.undo()

    assert list(tmp_path.iterdir()) == []
    assert _open_fds() == before


@pytest.mark.parametrize("content,reason", [
    ("[1]", "holds a JSON list, not an object"),
    ("{", "is not valid JSON"),
])
def test_a_corrupt_json_error_says_why(tmp_path, content, reason):
    path = tmp_path / "f.json"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(CorruptJsonError) as caught:
        load_json_dict(path)
    assert str(caught.value).startswith(f"{path}: {reason}")


def test_an_unreadable_json_error_says_why(tmp_path):
    (tmp_path / "d.json").mkdir()

    with pytest.raises(UnreadableJsonError, match="cannot be read"):
        load_json_dict(tmp_path / "d.json")


def test_load_json_dict_or_none_warns_with_the_path_and_reason(tmp_path, caplog):
    path = tmp_path / "bad.json"
    path.write_text("[]", encoding="utf-8")

    with caplog.at_level("WARNING", logger="common.file_io"):
        load_json_dict_or_none(path)
    assert caplog.messages == [f"Ignoring unusable JSON file {path}: holds a JSON list, not an object"]


def test_a_failed_token_write_releases_the_new_lock_and_reraises(tmp_path, monkeypatch):
    lock_path = tmp_path / "manifest.lock"

    def failing_write(fd, data):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "write", failing_write)
    with pytest.raises(OSError, match="No space"):
        FileLock(lock_path).acquire()
    assert not lock_path.exists()


def test_a_stale_lock_holding_garbage_is_broken_without_stray_files(tmp_path):
    lock_path = tmp_path / "manifest.lock"
    lock_path.write_bytes(b"../\xff\xfe not a token")
    then = time.time() - 120
    os.utime(lock_path, (then, then))

    with FileLock(lock_path, timeout=0.5, stale_after=30):
        assert len(lock_path.read_text(encoding="ascii")) == 32
    assert list(tmp_path.iterdir()) == []
    assert list(tmp_path.parent.glob("*.break-*")) == []


def test_a_guard_left_by_a_crashed_breaker_is_cleared(tmp_path):
    lock_path = _leftover_lock(tmp_path / "manifest.lock", age_seconds=120)
    guard = _leftover_lock(tmp_path / "manifest.lock.break-unknown", age_seconds=120)

    with FileLock(lock_path, timeout=1.0, stale_after=30):
        pass
    assert not guard.exists() and not lock_path.exists()


def _count_lock_opens(monkeypatch, lock_path):
    attempts = []
    real_open = os.open

    def counting_open(path, flags, *args):
        if Path(path) == lock_path:
            attempts.append(path)
        return real_open(path, flags, *args)

    monkeypatch.setattr(os, "open", counting_open)
    return attempts


def test_a_live_guard_on_a_stale_lock_makes_waiters_wait_not_spin(tmp_path, monkeypatch):
    """Another waiter is breaking the lock (its guard is fresh): wait at the poll interval."""
    lock_path = _leftover_lock(tmp_path / "manifest.lock", age_seconds=120)
    (tmp_path / "manifest.lock.break-unknown").write_text("")
    attempts = _count_lock_opens(monkeypatch, lock_path)

    with pytest.raises(TimeoutError):
        FileLock(lock_path, timeout=0.3, stale_after=30).acquire()
    assert len(attempts) <= round(0.3 / 0.05) + 2  # the first try, each poll, the deadline


def test_a_stale_lock_that_cannot_be_renamed_is_retried_at_the_poll_interval(tmp_path, monkeypatch):
    lock_path = _leftover_lock(tmp_path / "manifest.lock", age_seconds=120)
    real_rename = os.rename

    def refuse(src, dst):
        if Path(src) == lock_path:
            raise PermissionError(13, "denied")
        return real_rename(src, dst)

    monkeypatch.setattr(os, "rename", refuse)
    attempts = _count_lock_opens(monkeypatch, lock_path)

    with pytest.raises(TimeoutError):
        FileLock(lock_path, timeout=0.3, stale_after=30).acquire()
    assert len(attempts) <= round(0.3 / 0.05) + 2  # the first try, each poll, the deadline


def test_release_retries_a_transient_permission_error(tmp_path, monkeypatch):
    lock_path = tmp_path / "manifest.lock"
    lock = FileLock(lock_path)
    lock.acquire()
    real_unlink = os.unlink
    failures = iter([PermissionError(13, "open by a reader")] * 2)

    def flaky_unlink(path, *args, **kwargs):
        failure = next(failures, None) if Path(path) == lock_path else None
        if failure is not None:
            raise failure
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", flaky_unlink)
    lock.release()
    assert not lock_path.exists()


def test_release_gives_up_on_a_lasting_permission_error_without_raising(tmp_path, monkeypatch):
    lock_path = tmp_path / "manifest.lock"
    lock = FileLock(lock_path)
    lock.acquire()
    real_unlink = os.unlink
    attempts = []

    def refuse(path, *args, **kwargs):
        if Path(path) == lock_path:
            attempts.append(path)
            raise PermissionError(13, "denied")
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", refuse)
    lock.release()
    monkeypatch.undo()
    assert len(attempts) > 1  # retried, not given up at once
    assert lock_path.exists()
    lock_path.unlink()


def test_atomic_write_json_gives_up_on_a_lasting_permission_error(tmp_path, monkeypatch):
    target = tmp_path / "manifest.json"
    target.write_text('{"kept": 1}', encoding="utf-8")

    def refuse(src, dst):
        raise PermissionError(13, "denied")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(PermissionError):
        atomic_write_json(target, {"n": 1})
    assert sorted(p.name for p in tmp_path.iterdir()) == ["manifest.json"]


def test_a_live_lock_is_polled_not_spun(tmp_path, monkeypatch):
    lock_path = _leftover_lock(tmp_path / "manifest.lock", age_seconds=1)
    attempts = _count_lock_opens(monkeypatch, lock_path)

    with pytest.raises(TimeoutError):
        FileLock(lock_path, timeout=0.3, stale_after=30).acquire()
    assert len(attempts) <= round(0.3 / 0.05) + 2  # the first try, each poll, the deadline


def test_a_guard_windows_refuses_to_create_counts_as_busy(tmp_path, monkeypatch):
    lock_path = _leftover_lock(tmp_path / "manifest.lock", age_seconds=120)
    real_open = os.open
    attempts = []

    def open_refusing_guards(path, flags, *args):
        if ".break-" in Path(path).name:
            raise PermissionError(13, "being deleted")
        if Path(path) == lock_path:
            attempts.append(path)
        return real_open(path, flags, *args)

    monkeypatch.setattr(os, "open", open_refusing_guards)
    with pytest.raises(TimeoutError):
        FileLock(lock_path, timeout=0.3, stale_after=30).acquire()
    assert len(attempts) <= round(0.3 / 0.05) + 2
    assert lock_path.read_text() == ""  # not broken without its guard


def test_a_lock_timeout_says_when_a_crashed_holders_lock_clears(tmp_path):
    from common.file_io import FileLock

    lock_path = tmp_path / "busy.lock"
    holder = FileLock(lock_path, timeout=0.2, stale_after=30.0)
    holder.acquire()
    try:
        with pytest.raises(TimeoutError, match=r"clears after 30(\.0)?s"):
            FileLock(lock_path, timeout=0.2, stale_after=30.0).acquire()
    finally:
        holder.release()


def test_atomic_write_bytes_writes_bytes_with_the_mode_and_no_temp(tmp_path):
    import stat
    import sys

    from common.file_io import atomic_write_bytes

    target = tmp_path / "x.sdf"
    target.write_bytes(b"old")
    atomic_write_bytes(target, b"new body\n", mode=0o644)

    assert target.read_bytes() == b"new body\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["x.sdf"]
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(target).st_mode) & 0o044 == 0o044


def test_an_atomic_write_is_flushed_to_disk_before_it_replaces_the_target(tmp_path, monkeypatch):
    from common.file_io import atomic_write_json

    events = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (events.append("fsync"), real_fsync(fd))[1])
    monkeypatch.setattr(os, "replace", lambda s, d: (events.append("replace"), real_replace(s, d))[1])

    atomic_write_json(tmp_path / "m.json", {"n": 1})

    assert events == ["fsync", "replace"]


def test_a_longer_retry_window_outlasts_a_reader_holding_the_target(tmp_path, monkeypatch):
    from common.file_io import atomic_write_json

    target = tmp_path / "progress.json"
    real_replace = os.replace
    refusals = []

    def refused_for_a_while(src, dst):
        if len(refusals) < 30:
            refusals.append(dst)
            raise PermissionError(13, "file in use")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", refused_for_a_while)
    atomic_write_json(target, {"status": "completed"}, retry_seconds=2.0)

    assert load_json_dict(target) == {"status": "completed"}


def test_the_default_retry_window_outlasts_a_target_held_for_a_while(tmp_path, monkeypatch):
    """A caller that names no window gets one long enough for a busy target: eight writers on one
    path make Windows refuse a replace repeatedly, and a write must not fail because of it."""
    from common.file_io import atomic_write_json

    target = tmp_path / "workflow_results.json"
    real_replace = os.replace
    refusals = []

    def refused_for_a_while(src, dst):
        if len(refusals) < 25:
            refusals.append(dst)
            raise PermissionError(13, "Access is denied")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", refused_for_a_while)
    atomic_write_json(target, {"status": "completed"})

    assert load_json_dict(target) == {"status": "completed"}
    assert len(refusals) == 25


def test_each_retry_waits_longer_than_the_last_up_to_a_cap(tmp_path, monkeypatch):
    """Writers that retry in lockstep keep colliding, so the wait grows (jittered) to a cap."""
    import common.file_io as file_io

    waits = []
    monkeypatch.setattr(file_io.time, "sleep", waits.append)
    attempts = []

    def busy():
        attempts.append(1)
        if len(attempts) < 12:
            raise PermissionError(13, "Access is denied")

    file_io.retry_while_busy(busy, 10.0)

    assert len(waits) == 11
    assert waits[0] < waits[-1], waits
    assert max(waits) <= file_io._WINDOWS_RETRY_MAX_POLL_SECONDS * 1.5, waits
    assert len(set(waits)) > 1, waits


def test_a_lock_in_an_unwritable_folder_fails_at_once_off_windows(tmp_path, monkeypatch):
    import common.file_io as file_io

    lock_path = tmp_path / "job.lock"
    real_open = os.open

    def no_permission(path, *args, **kwargs):
        if str(path) == str(lock_path):
            raise PermissionError(13, "Permission denied", str(path))
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(file_io, "_WINDOWS", False)
    monkeypatch.setattr(os, "open", no_permission)
    with pytest.raises(PermissionError):
        file_io.FileLock(lock_path, timeout=5.0).acquire()


def test_a_release_whose_unlink_keeps_failing_logs_and_does_not_raise(tmp_path, monkeypatch, caplog):
    from common.file_io import FileLock

    lock_path = tmp_path / "held.lock"
    lock = FileLock(lock_path)
    lock.acquire()

    def refuse(path, *args, **kwargs):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(os, "unlink", refuse)
    lock.release()
    monkeypatch.undo()

    assert lock_path.exists()
    assert "held.lock" in caplog.text


def test_on_windows_a_refused_lock_create_is_busy_not_fatal(tmp_path, monkeypatch):
    import common.file_io as file_io

    lock_path = tmp_path / "job.lock"
    real_open = os.open

    def refused(path, *args, **kwargs):
        if str(path) == str(lock_path):
            raise PermissionError(13, "in use", str(path))
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(file_io, "_WINDOWS", True)
    monkeypatch.setattr(os, "open", refused)
    with pytest.raises(TimeoutError):
        file_io.FileLock(lock_path, timeout=0.2).acquire()


def test_releasing_twice_is_harmless(tmp_path):
    from common.file_io import FileLock

    lock = FileLock(tmp_path / "twice.lock")
    lock.acquire()
    lock.release()
    lock.release()
    assert not (tmp_path / "twice.lock").exists()


def test_from_container_path_takes_a_container_root_written_with_a_trailing_slash(tmp_path):
    assert from_container_path("/data/x/f.pdb", tmp_path, container_root="/data/x/") == tmp_path / "f.pdb"
