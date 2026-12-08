"""Tests for common/docking_stop.py -- per-run file names, the run pointer and the stop flag."""
import json

import pytest

from common.docking_stop import (
    LEGACY_STOP_FLAG_NAME,
    RUN_POINTER_NAME,
    docking_stop_requested,
    new_run_id,
    read_current_run,
    request_docking_stop,
    run_file_path,
    run_id_of,
    validate_run_id,
    write_current_run,
)


def test_new_run_ids_are_valid_and_distinct():
    ids = {new_run_id() for _ in range(50)}
    assert len(ids) == 50
    for run_id in ids:
        assert validate_run_id(run_id) == run_id


@pytest.mark.parametrize("bad", ["", "a/b", "..", "has space", "x" * 65, "ünï", None, 7])
def test_validate_run_id_refuses_anything_unsafe_in_a_file_name(bad):
    with pytest.raises(ValueError):
        validate_run_id(bad)


@pytest.mark.parametrize("good", ["a", "A-b_9", "x" * 64])
def test_validate_run_id_accepts_the_pattern(good):
    assert validate_run_id(good) == good


def test_run_file_path_names_each_kind_after_the_run(tmp_path):
    assert run_file_path(tmp_path, "center", "r1") == tmp_path / "center_r1.txt"
    assert run_file_path(str(tmp_path), "parameters", "r1") == tmp_path / "parameters_r1.txt"
    assert run_file_path(tmp_path, "progress", "r1") == tmp_path / "docking_progress_r1.json"
    assert run_file_path(tmp_path, "stop", "r1") == tmp_path / "STOP_REQUESTED_r1"


def test_run_file_path_refuses_an_unknown_kind_or_bad_id(tmp_path):
    with pytest.raises(ValueError):
        run_file_path(tmp_path, "log", "r1")
    with pytest.raises(ValueError):
        run_file_path(tmp_path, "stop", "../r1")


def test_pointer_round_trip(tmp_path):
    assert read_current_run(tmp_path) is None
    write_current_run(tmp_path, "r1")
    data = json.loads((tmp_path / RUN_POINTER_NAME).read_text())
    assert data["run_id"] == "r1" and data["started_at"].endswith("+00:00")
    assert read_current_run(tmp_path) == "r1"
    write_current_run(tmp_path, "r2")
    assert read_current_run(tmp_path) == "r2"
    assert sorted(p.name for p in tmp_path.iterdir()) == [RUN_POINTER_NAME]


@pytest.mark.parametrize("content", ["{oops", "[]", '{"run_id": "../x"}', '{"run_id": 3}', "{}"])
def test_an_unreadable_or_unsafe_pointer_reads_as_none(tmp_path, content):
    (tmp_path / RUN_POINTER_NAME).write_text(content)
    assert read_current_run(tmp_path) is None


def test_stop_by_run_id_only_stops_that_run(tmp_path):
    assert request_docking_stop(tmp_path, "r1") is True
    assert docking_stop_requested(tmp_path, "r1") is True
    assert docking_stop_requested(tmp_path, "r2") is False


def test_stop_without_run_id_uses_the_pointer(tmp_path):
    write_current_run(tmp_path, "pointed")
    assert request_docking_stop(tmp_path) is True
    assert (tmp_path / "STOP_REQUESTED_pointed").exists()
    assert not (tmp_path / LEGACY_STOP_FLAG_NAME).exists()


def test_stop_without_run_id_or_pointer_writes_the_legacy_flag(tmp_path):
    assert request_docking_stop(tmp_path) is True
    assert sorted(p.name for p in tmp_path.iterdir()) == [LEGACY_STOP_FLAG_NAME]


def test_request_is_a_noop_when_docking_dir_does_not_exist(tmp_path):
    missing = tmp_path / "job_x" / "docking_results"

    assert request_docking_stop(missing, "r1") is False
    assert request_docking_stop(missing) is False
    assert not missing.exists()  # never created by the requester


def test_request_twice_is_fine(tmp_path):
    assert request_docking_stop(tmp_path, "r1") is True
    assert request_docking_stop(tmp_path, "r1") is True
    assert docking_stop_requested(tmp_path, "r1") is True


def test_current_run_file_follows_the_pointer(tmp_path):
    from common.docking_stop import current_run_file

    write_current_run(tmp_path, "r9")
    assert current_run_file(tmp_path, "progress") == tmp_path / "docking_progress_r9.json"
    assert current_run_file(tmp_path, "center") == tmp_path / "center_r9.txt"


def test_current_run_file_falls_back_to_the_fixed_names_without_a_pointer(tmp_path):
    from common.docking_stop import current_run_file

    assert current_run_file(tmp_path, "progress") == tmp_path / "docking_progress.json"
    assert current_run_file(tmp_path, "center") == tmp_path / "center.txt"
    with pytest.raises(ValueError):
        current_run_file(tmp_path, "parameters")


def test_the_pointer_is_readable_by_other_users(tmp_path):
    import os
    import stat
    import sys

    write_current_run(tmp_path, "r1")
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(tmp_path / RUN_POINTER_NAME).st_mode) & 0o044 == 0o044


def test_error_messages_name_the_bad_value(tmp_path):
    with pytest.raises(ValueError, match=r"Invalid run_id '\.\./x': expected 1-64"):
        validate_run_id("../x")
    with pytest.raises(ValueError, match="Unknown per-run file kind 'log'"):
        run_file_path(tmp_path, "log", "r1")
    from common.docking_stop import current_run_file

    with pytest.raises(ValueError, match="No fixed-name fallback for per-run file kind 'stop'"):
        current_run_file(tmp_path, "stop")


def test_the_pointer_has_mode_0644_and_a_failed_write_leaves_nothing(tmp_path):
    import os
    import stat
    import sys
    from unittest.mock import patch

    if sys.platform != "win32":
        write_current_run(tmp_path, "r1")
        assert stat.S_IMODE(os.stat(tmp_path / RUN_POINTER_NAME).st_mode) == 0o644
        (tmp_path / RUN_POINTER_NAME).unlink()
    with patch("os.replace", side_effect=OSError("disk gone")):
        with pytest.raises(OSError, match="disk gone"):
            write_current_run(tmp_path, "r2")
    assert list(tmp_path.iterdir()) == []


def test_the_pointer_is_0644_whatever_the_umask(tmp_path):
    import os
    import stat
    import sys

    if sys.platform == "win32":
        pytest.skip("POSIX permission bits")
    old = os.umask(0)
    try:
        write_current_run(tmp_path, "r1")
    finally:
        os.umask(old)
    assert stat.S_IMODE(os.stat(tmp_path / RUN_POINTER_NAME).st_mode) == 0o644


@pytest.mark.parametrize("kind", ["center", "parameters", "progress", "stop"])
def test_the_run_of_a_per_run_file_is_read_back_from_its_name(tmp_path, kind):
    assert run_id_of(run_file_path(tmp_path, kind, "ab_1-2").name) == "ab_1-2"


@pytest.mark.parametrize("name", ["center.txt", "STOP_REQUESTED", "ATP_out.pdbqt", "xcenter_r1.txt", "center_r1.txt.bak"])
def test_a_file_that_is_not_per_run_has_no_run(name):
    assert run_id_of(name) is None
