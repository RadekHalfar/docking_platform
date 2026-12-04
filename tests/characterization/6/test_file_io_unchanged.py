"""What `common/file_io` does today, pinned at its public interface (exit criterion
"Characterisation tests over `file_io` and `workflow_state_manager` stay green").

Left out on purpose — the behaviour the stage changes: `load_json_dict`'s `None` for a corrupt or
unreadable file (R0-4), the stale-lock busy loop and the double holder (R0-11, R0-12), the fixed
temp-file name and its leftovers after a failed write, and the empty lock file.

    python3 -m pytest tests/characterization/6 -p no:cacheprovider
"""

from __future__ import annotations

import json
import os
import stat
import sys
import threading
import time

import pytest

# ---------------------------------------------------------------------------
# atomic_write_json
# ---------------------------------------------------------------------------

def test_atomic_write_json_writes_indented_ascii_json_without_a_trailing_newline(tmp_path):
    from common.file_io import atomic_write_json

    target = tmp_path / "out.json"
    result = atomic_write_json(target, {"é": 1, "a": [1, 2], "n": None})

    assert result is None
    assert target.read_bytes().replace(b"\r\n", b"\n") == (
        b'{\n  "\\u00e9": 1,\n  "a": [\n    1,\n    2\n  ],\n  "n": null\n}')


def test_atomic_write_json_honours_indent(tmp_path):
    from common.file_io import atomic_write_json

    target = tmp_path / "out.json"
    atomic_write_json(target, {"a": {"b": 1}}, indent=4)
    assert target.read_text(encoding="utf-8").replace("\r\n", "\n") == '{\n    "a": {\n        "b": 1\n    }\n}'
    atomic_write_json(target, {"a": {"b": 1}}, indent=None)
    assert target.read_text(encoding="utf-8") == '{"a": {"b": 1}}'


def test_atomic_write_json_creates_missing_parent_folders_and_accepts_a_str_path(tmp_path):
    from common.file_io import atomic_write_json

    target = tmp_path / "a" / "b" / "c.json"
    atomic_write_json(str(target), {"x": 1})
    assert json.loads(target.read_text(encoding="utf-8")) == {"x": 1}


def test_atomic_write_json_replaces_an_existing_file_and_leaves_only_the_target(tmp_path):
    from common.file_io import atomic_write_json

    target = tmp_path / "out.json"
    target.write_text('{"old": true, "padding": "' + "x" * 1000 + '"}', encoding="utf-8")
    atomic_write_json(target, {"new": True})

    assert json.loads(target.read_text(encoding="utf-8")) == {"new": True}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out.json"]


def test_atomic_write_json_writes_any_json_value_it_is_given(tmp_path):
    """The annotation says dict, but a list is written as is (nothing checks the type)."""
    from common.file_io import atomic_write_json

    target = tmp_path / "list.json"
    atomic_write_json(target, [1, 2])  # type: ignore[arg-type]
    assert json.loads(target.read_text(encoding="utf-8")) == [1, 2]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_atomic_write_json_mode_and_umask(tmp_path, umask_022):
    from common.file_io import atomic_write_json

    plain = tmp_path / "plain.json"
    atomic_write_json(plain, {"a": 1})
    assert stat.S_IMODE(os.stat(plain).st_mode) == 0o644

    secret = tmp_path / "secret.json"
    secret.write_text("{}", encoding="utf-8")
    os.chmod(secret, 0o666)
    atomic_write_json(secret, {"k": "v"}, mode=0o600)
    assert stat.S_IMODE(os.stat(secret).st_mode) == 0o600


# ---------------------------------------------------------------------------
# load_json_dict (the good and the missing case)
# ---------------------------------------------------------------------------

def test_load_json_dict_returns_the_object(tmp_path):
    from common.file_io import load_json_dict

    path = tmp_path / "x.json"
    path.write_text('{"a": [1, {"b": null}], "c": "\\u00e9"}', encoding="utf-8")
    assert load_json_dict(path) == {"a": [1, {"b": None}], "c": "é"}
    assert load_json_dict(str(path)) == {"a": [1, {"b": None}], "c": "é"}


def test_load_json_dict_returns_an_empty_object_as_an_empty_dict(tmp_path):
    from common.file_io import load_json_dict

    path = tmp_path / "x.json"
    path.write_text("{}", encoding="utf-8")
    assert load_json_dict(path) == {}


def test_load_json_dict_returns_none_for_a_missing_file(tmp_path):
    from common.file_io import load_json_dict

    assert load_json_dict(tmp_path / "missing.json") is None
    assert load_json_dict(tmp_path / "missing_dir" / "missing.json") is None


def test_load_json_dict_reads_what_atomic_write_json_wrote(tmp_path):
    from common.file_io import atomic_write_json, load_json_dict

    payload = {"current_revision": 3, "events": [{"revision": 1, "details": {"source": "x"}}]}
    atomic_write_json(tmp_path / "m.json", payload)
    assert load_json_dict(tmp_path / "m.json") == payload


# ---------------------------------------------------------------------------
# FileLock
# ---------------------------------------------------------------------------

def test_file_lock_creates_the_lock_file_while_held_and_removes_it_on_release(tmp_path):
    from common.file_io import FileLock

    lock_path = tmp_path / ".x.lock"
    lock = FileLock(lock_path)
    assert (lock.lock_path, lock.timeout, lock.stale_after) == (lock_path, 10.0, 30.0)

    lock.acquire()
    assert lock_path.exists()
    lock.release()
    assert not lock_path.exists()


def test_file_lock_is_a_context_manager_returning_itself(tmp_path):
    from common.file_io import FileLock

    lock = FileLock(str(tmp_path / ".x.lock"))
    with lock as entered:
        assert entered is lock
        assert (tmp_path / ".x.lock").exists()
    assert not (tmp_path / ".x.lock").exists()


def test_file_lock_releases_when_the_body_raises(tmp_path):
    from common.file_io import FileLock

    with pytest.raises(RuntimeError):
        with FileLock(tmp_path / ".x.lock"):
            raise RuntimeError("body failed")
    assert not (tmp_path / ".x.lock").exists()
    with FileLock(tmp_path / ".x.lock", timeout=0.5):
        pass


def test_file_lock_release_without_acquire_is_harmless(tmp_path):
    from common.file_io import FileLock

    FileLock(tmp_path / ".never.lock").release()
    assert not (tmp_path / ".never.lock").exists()


def test_file_lock_times_out_on_a_live_lock(tmp_path):
    from common.file_io import FileLock

    holder = FileLock(tmp_path / ".x.lock")
    holder.acquire()
    try:
        started = time.monotonic()
        with pytest.raises(TimeoutError):
            FileLock(tmp_path / ".x.lock", timeout=0.3).acquire()
        assert time.monotonic() - started >= 0.3
    finally:
        holder.release()


def test_file_lock_breaks_a_stale_lock_and_acquires(tmp_path):
    """A lock file older than `stale_after` (a holder that crashed) is broken."""
    from common.file_io import FileLock

    lock_path = tmp_path / ".x.lock"
    lock_path.write_text("", encoding="utf-8")
    old = time.time() - 120
    os.utime(lock_path, (old, old))

    lock = FileLock(lock_path, timeout=2.0, stale_after=60.0)
    lock.acquire()
    try:
        assert lock_path.exists()
        assert time.time() - lock_path.stat().st_mtime < 60
    finally:
        lock.release()
    assert not lock_path.exists()


def test_file_lock_serialises_threads(tmp_path):
    """Four threads doing a read-modify-write of a counter under the lock lose no update."""
    from common.file_io import FileLock

    counter = tmp_path / "counter.txt"
    counter.write_text("0", encoding="utf-8")
    errors = []

    def work():
        try:
            for _ in range(25):
                with FileLock(tmp_path / ".counter.lock"):
                    value = int(counter.read_text(encoding="utf-8"))
                    time.sleep(0.001)
                    counter.write_text(str(value + 1), encoding="utf-8")
        except Exception as exc:
            errors.append(repr(exc))

    threads = [threading.Thread(target=work) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    assert not errors
    assert counter.read_text(encoding="utf-8") == "100"
    assert not (tmp_path / ".counter.lock").exists()
