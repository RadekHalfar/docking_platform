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
