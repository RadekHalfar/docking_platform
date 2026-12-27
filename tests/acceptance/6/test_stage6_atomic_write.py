"""Exit criterion "atomic_write_json": a unique temp file beside the target, nothing left behind
by a failed write, concurrent writers safe, `mode` unchanged.

    python3 -m pytest tests/acceptance/6/test_stage6_atomic_write.py -p no:cacheprovider
"""

from __future__ import annotations

import json
import os
import stat
import sys
import threading
from pathlib import Path

import pytest
from stage6_support import open_fd_count, tmp_files

pytestmark = pytest.mark.acceptance

ORIGINAL = {"keep": "me", "revision": 7}


def _target(tmp_path: Path) -> Path:
    target = tmp_path / "job" / "workflow_manifest.json"
    target.parent.mkdir()
    target.write_text(json.dumps(ORIGINAL), encoding="utf-8")
    return target


def test_the_temp_file_is_unique_per_call_and_beside_the_target(tmp_path, monkeypatch):
    """EC "atomic_write_json": "Its temp file is unique per call and in the target's folder"
    (observed at the `os.replace` calls that publish it, recorded per write).

    Windows may refuse any replace for a moment and the write then retries it, so a write may
    call `os.replace` more than once, always with its one temp file. The first replace of the
    second write is refused here, so every run covers that case on every platform."""
    from common.file_io import atomic_write_json

    target = _target(tmp_path)
    replaces: list[list[tuple[Path, Path]]] = []  # one list of (source, target) per write
    real_replace = os.replace

    def recording_replace(src, dst, *args, **kwargs):
        replaces[-1].append((Path(os.fspath(src)), Path(os.fspath(dst))))
        if len(replaces) == 2 and len(replaces[-1]) == 1:
            raise PermissionError(13, "Permission denied (injected by the Stage 6 check)", os.fspath(dst))
        return real_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", recording_replace)
    for n, path in enumerate((target, target, str(target)), start=1):
        replaces.append([])
        atomic_write_json(path, {"n": n})
        assert json.loads(target.read_text(encoding="utf-8")) == {"n": n}

    assert all(replaces), f"a write published without a temp file: {replaces}"
    assert len(replaces[1]) >= 2, f"the refused replace was not retried: {replaces}"
    assert all(dst == target for calls in replaces for _src, dst in calls), replaces
    temps_per_write = [{src for src, _dst in calls} for calls in replaces]
    assert all(len(temps) == 1 for temps in temps_per_write), f"a write used several temp files: {replaces}"
    temps = set().union(*temps_per_write)
    assert len(temps) == 3, f"writes share a temp name: {replaces}"
    assert all(src.parent == target.parent for src in temps), temps
    assert all(src.name.endswith(".tmp") for src in temps), temps
    assert tmp_files(target.parent) == []


def test_a_failed_dump_leaves_the_target_and_no_temp_file(tmp_path):
    """EC "atomic_write_json": "A failed dump (a non-serializable value) … leaves the target
    byte-identical, no `*.tmp` file in the folder, and no open descriptor (the temp file is
    deletable on Windows)". The error itself reaches the caller."""
    from common.file_io import atomic_write_json

    target = _target(tmp_path)
    before = target.read_bytes()
    fds_before = open_fd_count()

    with pytest.raises(TypeError):
        atomic_write_json(target, {"fine": 1, "bad": object()})

    assert target.read_bytes() == before
    # On Windows an open descriptor makes the temp file undeletable, so it would remain here.
    assert tmp_files(target.parent) == []
    assert sorted(p.name for p in target.parent.iterdir()) == [target.name]
    if fds_before >= 0:
        assert open_fd_count() == fds_before, "atomic_write_json leaked a descriptor"


def test_a_failed_replace_leaves_the_target_and_no_temp_file(tmp_path, monkeypatch):
    """EC "atomic_write_json": "… or a failed `os.replace` leaves the target byte-identical, no
    `*.tmp` file in the folder, and no open descriptor"."""
    from common.file_io import atomic_write_json

    target = _target(tmp_path)
    before = target.read_bytes()
    fds_before = open_fd_count()

    def failing_replace(src, dst, *args, **kwargs):
        raise PermissionError(13, "Permission denied (injected by the Stage 6 check)", os.fspath(dst))

    with monkeypatch.context() as patched:
        patched.setattr(os, "replace", failing_replace)
        with pytest.raises(OSError):
            atomic_write_json(target, {"new": True})

    assert target.read_bytes() == before
    assert tmp_files(target.parent) == []
    assert sorted(p.name for p in target.parent.iterdir()) == [target.name]
    if fds_before >= 0:
        assert open_fd_count() == fds_before, "atomic_write_json leaked a descriptor"


def test_eight_threads_writing_one_path_leave_one_whole_payload(tmp_path):
    """EC "atomic_write_json": "Eight threads writing one path 50 times each raise nothing and
    leave a valid JSON object equal to one of the payloads and no `*.tmp` file"."""
    from common.file_io import atomic_write_json

    target = tmp_path / "shared" / "workflow_results.json"
    payloads = {(w, n): {"writer": w, "n": n, "pad": "x" * 512} for w in range(8) for n in range(50)}
    errors = []

    def writer(w: int) -> None:
        for n in range(50):
            try:
                atomic_write_json(target, payloads[(w, n)])
            except Exception as exc:  # reported below
                errors.append(f"writer {w} write {n}: {exc!r}")

    threads = [threading.Thread(target=writer, args=(w,)) for w in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    assert not errors, f"{len(errors)} writes raised, e.g. {errors[:3]}"
    final = json.loads(target.read_text(encoding="utf-8"))
    assert isinstance(final, dict)
    assert final in payloads.values()
    assert tmp_files(target.parent) == []


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_mode_is_applied_and_the_default_follows_the_umask(tmp_path, umask_022):
    """EC "atomic_write_json": "The `mode` behaviour is unchanged" — `mode=0o600` gives 0o600,
    also when replacing a file that had other bits; no `mode` gives 0o666 under the umask
    (0o644 under 022), so a file another uid must read stays readable."""
    from common.file_io import atomic_write_json

    secret = tmp_path / "settings.json"
    secret.write_text("{}", encoding="utf-8")
    os.chmod(secret, 0o644)
    atomic_write_json(secret, {"api_key": "not-a-real-key"}, mode=0o600)
    assert stat.S_IMODE(os.stat(secret).st_mode) == 0o600

    shared = tmp_path / "workflow_manifest.json"
    atomic_write_json(shared, {"current_revision": 0, "events": []})
    assert stat.S_IMODE(os.stat(shared).st_mode) == 0o644

    os.umask(0)
    open_file = tmp_path / "open.json"
    atomic_write_json(open_file, {"a": 1})
    assert stat.S_IMODE(os.stat(open_file).st_mode) == 0o666


def test_mode_is_accepted_and_the_content_is_written(tmp_path):
    """EC "atomic_write_json" ("The `mode` behaviour is unchanged") on every platform: the
    signature still takes `indent` and `mode`, and the bytes are `json.dump(payload, indent)`."""
    from common.file_io import atomic_write_json

    target = tmp_path / "a" / "b" / "c.json"
    atomic_write_json(target, {"b": [1, 2], "a": "é"}, indent=4, mode=0o600)

    assert target.read_text(encoding="utf-8") == json.dumps({"b": [1, 2], "a": "é"}, indent=4)
    assert tmp_files(tmp_path) == []
