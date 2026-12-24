"""Tests for WorkflowStateManager: revision history, load, and undo/restore."""

from __future__ import annotations

import os
import threading

import pytest

from services.llm_orchestrator.workflow_definition import with_default_parameters
import services.llm_orchestrator.workflow_state_manager as wsm_module
from common.file_io import CorruptJsonError, load_json_dict
from services.llm_orchestrator.workflow_state_manager import (
    ManifestMissingError,
    WorkflowStateManager,
    describe_revision,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

PARAMS_A = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0], "box_size": [25.0, 25.0, 25.0]}
PARAMS_B = {**PARAMS_A, "ligand_ids": ["HEM"], "center": [5.0, 6.0, 7.0]}
STATE_A = {"protein_file": "/app/prepared/6lu7.pdbqt", "ligand_files": ["/app/prepared/ATP.pdbqt"]}
STATE_B = {"protein_file": "/app/prepared/6lu7.pdbqt", "docking_results": {"successful": 1}}


@pytest.fixture
def mgr(tmp_path):
    return WorkflowStateManager(tmp_path / "job_test")


# ---------------------------------------------------------------------------
# list_revisions
# ---------------------------------------------------------------------------

def test_list_revisions_empty_initially(mgr):
    assert mgr.list_revisions() == []


def test_list_revisions_is_monotonic(mgr):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr.save_execution_state_checkpoint(STATE_A, step="get_input_files")
    mgr.save_parameters_checkpoint(PARAMS_B, source="interactive_update")

    revisions = mgr.list_revisions()
    nums = [r["revision"] for r in revisions]

    assert nums == sorted(nums), "Revisions must be in ascending order"
    assert nums == [1, 2, 3]


def test_list_revisions_event_types(mgr):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr.save_execution_state_checkpoint(STATE_A, step="dock")

    revisions = mgr.list_revisions()
    types = {r["revision"]: r["event_type"] for r in revisions}

    assert types[1] == "parameters_update"
    assert types[2] == "state_update"


def test_list_revisions_has_parameters_flag(mgr):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    revisions = mgr.list_revisions()

    assert revisions[0]["has_parameters"] is True
    assert revisions[0]["has_state"] is False


def test_list_revisions_has_state_flag(mgr):
    mgr.save_execution_state_checkpoint(STATE_A, step="dock")
    revisions = mgr.list_revisions()

    assert revisions[0]["has_state"] is True
    assert revisions[0]["has_parameters"] is False


@pytest.mark.parametrize("details, has_parameters, has_state, expected", [
    ({"source": "initial_parse"}, True, False, "source=initial_parse [params]"),
    ({"step": "dock", "n": 2}, False, True, "step=dock, n=2 [state]"),
    ({}, True, True, "[params, state]"),
    ({"note": "x"}, False, False, "note=x"),
    ({}, False, False, ""),
])
def test_describe_revision(details, has_parameters, has_state, expected):
    revision = {"details": details, "has_parameters": has_parameters, "has_state": has_state}
    assert describe_revision(revision) == expected


# ---------------------------------------------------------------------------
# load_checkpoint
# ---------------------------------------------------------------------------

def test_load_checkpoint_parameters(mgr):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")

    data = mgr.load_checkpoint(1)

    assert data["revision"] == 1
    assert data["parameters"] == with_default_parameters(PARAMS_A)
    assert data["runtime_state"] is None


def test_load_checkpoint_state(mgr):
    mgr.save_execution_state_checkpoint(STATE_A, step="dock")

    data = mgr.load_checkpoint(1)

    assert data["revision"] == 1
    assert data["parameters"] is None
    assert data["runtime_state"] == STATE_A


def test_load_checkpoint_both(mgr):
    """When a revision has BOTH param and state files, both are returned."""
    # Force them onto the same revision number by writing files directly.
    import json
    rev = 1
    mgr.checkpoints_dir.mkdir(parents=True, exist_ok=True)
    (mgr.checkpoints_dir / f"rev_{rev:06d}_parameters.json").write_text(
        json.dumps({"parameters": PARAMS_A})
    )
    (mgr.checkpoints_dir / f"rev_{rev:06d}_state.json").write_text(
        json.dumps({"state": STATE_A})
    )

    data = mgr.load_checkpoint(rev)
    assert data["parameters"] == with_default_parameters(PARAMS_A)
    assert data["runtime_state"] == STATE_A


def test_load_checkpoint_invalid_revision_raises(mgr):
    with pytest.raises(ValueError, match="No checkpoint files found for revision 99"):
        mgr.load_checkpoint(99)


# ---------------------------------------------------------------------------
# restore_revision
# ---------------------------------------------------------------------------

def test_restore_revision_updates_latest_parameters(mgr):
    r1 = mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr.save_parameters_checkpoint(PARAMS_B, source="interactive_update")

    # Latest is PARAMS_B; restore to PARAMS_A.
    mgr.restore_revision(r1)

    restored = mgr.load_latest_parameters()
    assert restored == with_default_parameters(PARAMS_A)


def test_restore_revision_records_undo_event(mgr):
    r1 = mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr.save_parameters_checkpoint(PARAMS_B, source="interactive_update")

    mgr.restore_revision(r1)

    revisions = mgr.list_revisions()
    undo_events = [r for r in revisions if r["event_type"] == "undo_restore"]
    assert len(undo_events) == 1
    assert undo_events[0]["details"]["restored_from_revision"] == r1


def test_restore_revision_increments_current_revision(mgr):
    r1 = mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    before = mgr.get_current_revision()

    mgr.restore_revision(r1)

    assert mgr.get_current_revision() == before + 1


def test_restore_revision_also_restores_state_when_available(mgr):
    mgr.save_execution_state_checkpoint(STATE_A, step="dock")
    r1 = mgr.get_current_revision()

    mgr.save_execution_state_checkpoint(STATE_B, step="visualize")

    mgr.restore_revision(r1)

    restored_state = mgr.load_latest_state()
    assert restored_state == STATE_A


def test_restore_revision_invalid_revision_raises(mgr):
    with pytest.raises(ValueError):
        mgr.restore_revision(999)


def test_restore_revision_does_not_resurrect_stale_values(mgr):
    """Only the restored revision's own checkpoint fields are applied; nothing extra."""
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    r1 = mgr.save_parameters_checkpoint(PARAMS_B, source="interactive_update")

    # Restore to revision with PARAMS_B values.
    mgr.restore_revision(r1)

    restored = mgr.load_latest_parameters()
    # Must be PARAMS_B exactly, not a merge of A and B.
    assert restored == with_default_parameters(PARAMS_B)
    assert restored["ligand_ids"] == ["HEM"]


# ---------------------------------------------------------------------------
# _available_revisions helper
# ---------------------------------------------------------------------------

def test_available_revisions_returns_sorted(mgr):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr.save_execution_state_checkpoint(STATE_A, step="dock")
    mgr.save_parameters_checkpoint(PARAMS_B, source="interactive_update")

    available = mgr._available_revisions()
    assert available == sorted(available)
    assert len(available) == 3


# ---------------------------------------------------------------------------
# Edge cases — fresh manager behaviour (C2)
# ---------------------------------------------------------------------------

def test_get_current_revision_zero_on_fresh_manager(mgr):
    """A brand-new manager with no checkpoints must report revision 0."""
    assert mgr.get_current_revision() == 0


def test_load_latest_parameters_returns_none_when_no_checkpoint(mgr):
    """load_latest_parameters() on a fresh manager must return None, not raise."""
    assert mgr.load_latest_parameters() is None


def test_load_latest_state_returns_none_when_no_checkpoint(mgr):
    """load_latest_state() on a fresh manager must return None, not raise."""
    assert mgr.load_latest_state() is None


# ---------------------------------------------------------------------------
# Concurrent writers -- _next_revision race condition
# ---------------------------------------------------------------------------

def test_next_revision_is_safe_under_concurrent_writers(mgr):
    """Two writers racing to save a checkpoint at the same time must not
    clobber each other's revision bump. Before the FileLock fix, both could
    read current_revision=N, both compute N+1, and the second writer's
    manifest write would silently drop the first writer's event (though its
    checkpoint file would still exist on disk, permanently orphaned)."""
    import threading

    n_threads = 8
    barrier = threading.Barrier(n_threads)
    revisions: list[int] = []
    revisions_lock = threading.Lock()

    def _save(i: int) -> None:
        barrier.wait()  # maximize actual overlap of the read-modify-write window
        rev = mgr.save_parameters_checkpoint({**PARAMS_A, "worker": i}, source=f"worker_{i}")
        with revisions_lock:
            revisions.append(rev)

    threads = [threading.Thread(target=_save, args=(i,)) for i in range(n_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    # Every revision number handed out must be unique (no two writers got
    # the same "next" revision) and dense from 1..n_threads (no gaps from a
    # lost update), and the manifest's own counter must agree.
    assert sorted(revisions) == list(range(1, n_threads + 1))
    assert mgr.get_current_revision() == n_threads
    assert len(mgr.list_revisions()) == n_threads

    # No orphaned checkpoint files: every revision 1..n_threads has one.
    available = mgr._available_revisions()
    assert available == list(range(1, n_threads + 1))


# ---------------------------------------------------------------------------
# Draft parameters -- unconfirmed edits, separate from the revisioned
# checkpoint/audit system
# ---------------------------------------------------------------------------

def test_load_draft_parameters_returns_none_when_none_saved(mgr):
    assert mgr.load_draft_parameters() is None


def test_save_and_load_draft_parameters_round_trips(mgr):
    mgr.save_draft_parameters(PARAMS_A)
    assert mgr.load_draft_parameters() == with_default_parameters(PARAMS_A)


def test_save_draft_parameters_overwrites_in_place(mgr):
    mgr.save_draft_parameters(PARAMS_A)
    mgr.save_draft_parameters(PARAMS_B)
    assert mgr.load_draft_parameters() == with_default_parameters(PARAMS_B)


def test_clear_draft_parameters_removes_it(mgr):
    mgr.save_draft_parameters(PARAMS_A)
    mgr.clear_draft_parameters()
    assert mgr.load_draft_parameters() is None


def test_clear_draft_parameters_is_a_noop_when_nothing_to_clear(mgr):
    mgr.clear_draft_parameters()  # must not raise
    assert mgr.load_draft_parameters() is None


def test_draft_parameters_do_not_bump_revision_or_appear_in_history(mgr):
    """The draft must stay outside the audit/revision system entirely --
    that's what makes it safe to write on every casual edit without either
    spamming job.log or corrupting the redock diff baseline
    (load_latest_parameters(), which only ever reflects real checkpoints)."""
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    before_revision = mgr.get_current_revision()
    before_history_len = len(mgr.list_revisions())

    mgr.save_draft_parameters(PARAMS_B)

    assert mgr.get_current_revision() == before_revision
    assert len(mgr.list_revisions()) == before_history_len
    # The real checkpoint (used for the redock diff) is untouched by the draft.
    assert mgr.load_latest_parameters() == with_default_parameters(PARAMS_A)
    assert mgr.load_draft_parameters() == with_default_parameters(PARAMS_B)


# ---------------------------------------------------------------------------
# job.log
# ---------------------------------------------------------------------------

def _job_log_text(mgr) -> str:
    log_path = mgr.job_dir / "job.log"
    assert log_path.exists(), "job.log should have been created"
    return log_path.read_text(encoding="utf-8")


def test_save_parameters_checkpoint_logs_a_diff_line(mgr):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr.save_parameters_checkpoint(PARAMS_B, source="interactive_update")

    text = _job_log_text(mgr)
    lines = [line for line in text.splitlines() if "source=interactive_update" in line]
    assert len(lines) == 1, f"expected exactly one diff line for the second save, got: {lines}"

    diff_line = lines[0]
    assert "source=interactive_update" in diff_line
    # Only the keys that actually changed between PARAMS_A and PARAMS_B.
    assert "ligand_ids: ['ATP'] -> ['HEM']" in diff_line
    assert "center: [1.0, 2.0, 3.0] -> [5.0, 6.0, 7.0]" in diff_line
    assert "protein_id" not in diff_line
    assert "box_size" not in diff_line


def test_save_parameters_checkpoint_first_call_logs_all_keys_as_new(mgr):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")

    text = _job_log_text(mgr)
    assert "source=initial_parse" in text
    assert "protein_id: None -> '6lu7'" in text


def test_save_execution_state_checkpoint_logs_a_line(mgr):
    mgr.save_execution_state_checkpoint(STATE_A, step="get_input_files")

    text = _job_log_text(mgr)
    assert "State checkpoint saved (step=get_input_files)" in text


def test_restore_revision_logs_a_line(mgr):
    r1 = mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr.save_parameters_checkpoint(PARAMS_B, source="interactive_update")

    mgr.restore_revision(r1)

    text = _job_log_text(mgr)
    assert f"Restored revision {r1}" in text


def test_job_log_lines_are_timestamped_and_ordered(mgr):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr.save_execution_state_checkpoint(STATE_A, step="get_input_files")

    lines = [line for line in _job_log_text(mgr).splitlines() if line.strip()]
    assert len(lines) == 2
    for line in lines:
        assert line.startswith("20"), f"expected an ISO timestamp prefix, got: {line}"
    assert "Parameters updated" in lines[0] or "Parameters checkpoint saved" in lines[0]
    assert "State checkpoint saved" in lines[1]


# ---------------------------------------------------------------------------
# get_parameters_revision
# ---------------------------------------------------------------------------

def test_get_parameters_revision_none_before_any_checkpoint(mgr):
    assert mgr.get_parameters_revision() is None


def test_get_parameters_revision_ignores_later_state_updates(mgr):
    rev = mgr.save_parameters_checkpoint(PARAMS_A, source="test")
    mgr.save_execution_state_checkpoint(STATE_A, step="dock")
    assert mgr.get_parameters_revision() == rev
    assert mgr.get_current_revision() == rev + 1


def test_get_parameters_revision_follows_a_restore(mgr):
    rev_a = mgr.save_parameters_checkpoint(PARAMS_A, source="test")
    mgr.save_parameters_checkpoint(PARAMS_B, source="test")
    mgr.restore_revision(rev_a)
    assert mgr.get_parameters_revision() == mgr.get_current_revision()


def test_parameters_ran_true_without_any_parameter_checkpoint(mgr):
    assert mgr.parameters_ran() is True


def test_parameters_ran_false_until_a_step_runs(mgr):
    mgr.save_parameters_checkpoint(PARAMS_A, source="test")
    assert mgr.parameters_ran() is False
    mgr.save_execution_state_checkpoint(STATE_A, step="dock")
    assert mgr.parameters_ran() is True


def test_parameters_ran_false_after_a_restore_and_survives_a_new_manager(mgr):
    # The real case that motivated it: results from an earlier
    # run, then a restore never redocked -- still detected after a Load,
    # which builds a fresh manager over the same job_dir.
    rev_a = mgr.save_parameters_checkpoint(PARAMS_A, source="test")
    mgr.save_execution_state_checkpoint(STATE_A, step="dock")
    mgr.save_parameters_checkpoint(PARAMS_B, source="test")
    mgr.save_execution_state_checkpoint(STATE_A, step="dock")
    mgr.restore_revision(rev_a)

    assert mgr.parameters_ran() is False
    assert WorkflowStateManager(mgr.job_dir).parameters_ran() is False


# ---------------------------------------------------------------------------
# Parameters stored and read with defaults filled
# ---------------------------------------------------------------------------

def _write_checkpoint_without_algorithm(mgr):
    """What an old session has on disk: no docking_algorithm key."""
    import json
    payload = {"revision": 1, "timestamp": "2026-09-01T00:00:00+00:00", "source": "initial_parse",
               "parameters": dict(PARAMS_A)}
    mgr.parameters_file.write_text(json.dumps(payload))
    mgr._checkpoint_path(1, "parameters").write_text(json.dumps(payload))


def test_old_checkpoint_reads_with_the_defaults_it_ran_with(mgr):
    _write_checkpoint_without_algorithm(mgr)
    assert mgr.load_latest_parameters()["docking_algorithm"] == "moldina"
    assert mgr.load_checkpoint(1)["parameters"]["docking_algorithm"] == "moldina"


def test_restating_a_default_on_an_old_checkpoint_logs_no_change(mgr):
    """job.log said "docking_algorithm: None -> 'moldina'" on the first save
    of an old session, although nothing changed."""
    _write_checkpoint_without_algorithm(mgr)
    mgr.save_parameters_checkpoint({**PARAMS_A, "docking_algorithm": "moldina"}, source="interactive_update")
    log = (mgr.job_dir / "job.log").read_text()
    assert "no changes" in log
    assert "None ->" not in log


def test_saved_parameters_are_stored_full(mgr):
    import json
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr.save_draft_parameters(PARAMS_B)
    assert json.loads(mgr.parameters_file.read_text())["parameters"] == with_default_parameters(PARAMS_A)
    assert json.loads(mgr.draft_parameters_file.read_text())["parameters"] == with_default_parameters(PARAMS_B)


# ---------------------------------------------------------------------------
# Shared directories
# ---------------------------------------------------------------------------

@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_job_and_checkpoint_dirs_are_writable_by_every_uid(tmp_path, umask_022):
    # Different uids (the non-root GUI and services, root containers)
    # write the same session's checkpoints.
    mgr = WorkflowStateManager(tmp_path / "job_shared")
    assert mgr.job_dir.stat().st_mode & 0o777 == 0o777
    assert mgr.checkpoints_dir.stat().st_mode & 0o777 == 0o777


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_job_log_is_writable_by_every_uid(mgr, umask_022):
    # job.log is appended to in place, so a directory's permissions alone
    # don't let the other GUI's uid log to it.
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    log = mgr.job_dir / "job.log"
    assert log.stat().st_mode & 0o777 == 0o666


# ---------------------------------------------------------------------------
# Refusing a damaged history; one locked section
# ---------------------------------------------------------------------------

def _history(job_dir):
    """The manifest and every checkpoint, as bytes."""
    files = [job_dir / "workflow_manifest.json", *sorted((job_dir / "checkpoints").iterdir())]
    return {path.name: path.read_bytes() for path in files}


def test_a_truncated_manifest_is_refused_and_history_survives(mgr):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr.save_parameters_checkpoint(PARAMS_B, source="interactive_update")
    mgr.manifest_file.write_text('{"current_revision": 2, "ev', encoding="utf-8")
    before = _history(mgr.job_dir)

    with pytest.raises(CorruptJsonError):
        WorkflowStateManager(mgr.job_dir)
    with pytest.raises(CorruptJsonError):
        mgr.save_parameters_checkpoint(PARAMS_A, source="after_corruption")

    assert _history(mgr.job_dir) == before


def test_a_manifest_with_a_non_integer_revision_is_corrupt(mgr):
    mgr.manifest_file.write_text('{"current_revision": true, "events": []}', encoding="utf-8")

    with pytest.raises(CorruptJsonError):
        mgr.save_execution_state_checkpoint(STATE_A, step="dock")


def test_a_missing_manifest_beside_checkpoints_is_refused(mgr):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr.manifest_file.unlink()

    with pytest.raises(ManifestMissingError):
        WorkflowStateManager(mgr.job_dir)
    assert not mgr.manifest_file.exists()


def test_a_corrupt_checkpoint_is_refused_on_restore(mgr):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr._checkpoint_path(1, "parameters").write_text("{", encoding="utf-8")

    with pytest.raises(CorruptJsonError):
        mgr.restore_revision(1)
    assert mgr.get_current_revision() == 1


def test_a_failed_checkpoint_write_records_no_revision(mgr, monkeypatch):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    manifest_before = mgr.manifest_file.read_bytes()
    real_write = wsm_module.atomic_write_json

    def failing_for_checkpoints(path, payload, *args, **kwargs):
        if "checkpoints" in str(path):
            raise OSError("disk full")
        return real_write(path, payload, *args, **kwargs)

    monkeypatch.setattr(wsm_module, "atomic_write_json", failing_for_checkpoints)
    with pytest.raises(OSError):
        mgr.save_parameters_checkpoint(PARAMS_B, source="doomed")

    assert mgr.manifest_file.read_bytes() == manifest_before
    assert mgr.load_latest_parameters()["center"] == PARAMS_A["center"]


def test_concurrent_writers_leave_latest_and_manifest_agreeing(tmp_path):
    job_dir = tmp_path / "job_race"
    WorkflowStateManager(job_dir)

    def writer(n):
        sm = WorkflowStateManager(job_dir)
        for i in range(10):
            sm.save_parameters_checkpoint({**PARAMS_A, "center": [float(n), float(i), 0.0]}, source=f"w{n}")
            sm.save_execution_state_checkpoint({"step": i, "writer": n}, step="dock")

    threads = [threading.Thread(target=writer, args=(n,)) for n in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    sm = WorkflowStateManager(job_dir)
    revisions = [r["revision"] for r in sm.list_revisions()]
    assert revisions == list(range(1, 61))
    last_params = max(r["revision"] for r in sm.list_revisions() if r["event_type"] == "parameters_update")
    last_state = max(r["revision"] for r in sm.list_revisions() if r["event_type"] == "state_update")
    assert sm.get_parameters_revision() == last_params
    assert sm.load_latest_parameters() == sm.load_checkpoint(last_params)["parameters"]
    assert sm.load_latest_state() == sm.load_checkpoint(last_state)["runtime_state"]


@pytest.mark.parametrize("manifest,expected", [
    ("{}", (0, [])),
    ('{"current_revision": 0}', (0, [])),
    ('{"events": []}', (0, [])),
])
def test_a_manifest_missing_its_optional_keys_reads_as_empty_history(mgr, manifest, expected):
    mgr.manifest_file.write_text(manifest, encoding="utf-8")

    assert (mgr.get_current_revision(), mgr.list_revisions()) == expected
    assert mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse") == 1


@pytest.mark.parametrize("manifest", ["{}", '{"current_revision": 2}', '{"events": []}'])
def test_a_manifest_missing_a_key_beside_checkpoints_is_corrupt_and_nothing_is_overwritten(mgr, manifest):
    """R9-2: with Revisions on disk, a missing key is damage, not an empty history: reading it as
    one would number the next Revision 1 and overwrite rev 1's checkpoint (or drop the events)."""
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr.save_parameters_checkpoint({**PARAMS_A, "ligand_ids": ["ADP"]}, source="interactive_update")
    first = mgr._checkpoint_path(1, "parameters").read_bytes()
    mgr.manifest_file.write_text(manifest, encoding="utf-8")

    with pytest.raises(CorruptJsonError) as caught:
        mgr.save_parameters_checkpoint({**PARAMS_A, "ligand_ids": ["NEW"]}, source="interactive_update")
    assert caught.value.path == mgr.manifest_file
    assert mgr._checkpoint_path(1, "parameters").read_bytes() == first
    assert mgr.manifest_file.read_text(encoding="utf-8") == manifest



def test_a_checkpoint_file_the_history_does_not_list_is_not_restored(mgr):
    """R9-19: a stray rev_7 file (an orphan, or one copied in) was promoted to the latest
    Parameters and recorded as an undo; only a Revision of the history can be restored."""
    import json as _json

    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr.save_parameters_checkpoint({**PARAMS_A, "ligand_ids": ["ADP"]}, source="interactive_update")
    mgr._checkpoint_path(7, "parameters").write_text(_json.dumps(
        {"revision": 7, "timestamp": "t", "source": "stray", "parameters": {**PARAMS_A, "ligand_ids": ["EVIL"]}}),
        encoding="utf-8")

    with pytest.raises(ValueError, match="7"):
        mgr.restore_revision(7)
    assert [r["revision"] for r in mgr.list_revisions()] == [1, 2]
    assert mgr.load_latest_parameters()["ligand_ids"] == ["ADP"]

def test_the_bad_shape_errors_name_the_manifest_and_the_field(mgr):
    mgr.manifest_file.write_text('{"current_revision": "2", "events": []}', encoding="utf-8")
    with pytest.raises(CorruptJsonError) as caught:
        mgr.get_current_revision()
    assert caught.value.path == mgr.manifest_file
    assert str(caught.value) == f"{mgr.manifest_file}: current_revision is '2', not an integer"

    mgr.manifest_file.write_text('{"current_revision": 2, "events": {}}', encoding="utf-8")
    with pytest.raises(CorruptJsonError) as caught:
        mgr.list_revisions()
    assert caught.value.path == mgr.manifest_file
    assert str(caught.value) == f"{mgr.manifest_file}: events is not a list"


def test_the_missing_manifest_error_says_what_to_do(mgr):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr.manifest_file.unlink()

    with pytest.raises(ManifestMissingError) as caught:
        mgr.list_revisions()
    message = str(caught.value)
    assert message.startswith(f"{mgr.manifest_file} is missing but {mgr.checkpoints_dir} holds Revisions")
    assert message.endswith("restore the manifest instead of starting a new history")


def test_a_manifest_deleted_before_any_checkpoint_starts_at_revision_one(mgr):
    mgr.manifest_file.unlink()

    assert mgr.get_current_revision() == 0
    assert mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse") == 1
    assert [r["revision"] for r in mgr.list_revisions()] == [1]


def test_a_restore_writes_full_payloads(mgr):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    mgr.save_execution_state_checkpoint(STATE_A, step="dock")
    mgr.restore_revision(1)
    mgr.restore_revision(2)

    params = load_json_dict(mgr._checkpoint_path(3, "parameters"))
    state = load_json_dict(mgr._checkpoint_path(4, "state"))
    assert set(params) == {"revision", "timestamp", "source", "parameters"}
    assert set(state) == {"revision", "timestamp", "step", "state"}


# ---------------------------------------------------------------------------
# A commit interrupted around the manifest write
# ---------------------------------------------------------------------------

def _fail_manifest_write_once(monkeypatch, mgr):
    real_write = wsm_module.atomic_write_json
    state = {"failed": False}

    def failing_once_for_manifest(path, payload, *args, **kwargs):
        if path == mgr.manifest_file and not state["failed"]:
            state["failed"] = True
            raise OSError("disk full")
        return real_write(path, payload, *args, **kwargs)

    monkeypatch.setattr(wsm_module, "atomic_write_json", failing_once_for_manifest)


def test_an_orphan_checkpoint_of_the_other_kind_does_not_join_the_next_revision(mgr, monkeypatch):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    _fail_manifest_write_once(monkeypatch, mgr)
    with pytest.raises(OSError):
        mgr.save_parameters_checkpoint(PARAMS_B, source="never_committed")

    revision = mgr.save_execution_state_checkpoint(STATE_A, step="dock")

    assert revision == 2
    assert mgr.load_checkpoint(2)["parameters"] is None
    assert [r["has_parameters"] for r in mgr.list_revisions()] == [True, False]
    mgr.restore_revision(2)
    assert mgr.load_latest_parameters()["center"] == PARAMS_A["center"]


def test_a_failed_latest_file_write_keeps_the_recorded_revision_without_raising(mgr, monkeypatch, caplog):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    real_write = wsm_module.atomic_write_json

    def failing_for_latest(path, payload, *args, **kwargs):
        if path == mgr.parameters_file:
            raise OSError("disk full")
        return real_write(path, payload, *args, **kwargs)

    monkeypatch.setattr(wsm_module, "atomic_write_json", failing_for_latest)
    revision = mgr.save_parameters_checkpoint(PARAMS_B, source="edit")

    assert revision == 2
    assert mgr.get_current_revision() == 2
    assert "workflow_parameters.json" in caplog.text
    # The Revision's checkpoint is the truth while the latest copy lags.
    assert mgr.load_latest_parameters()["center"] == PARAMS_B["center"]
    assert mgr.get_parameters_revision() == 2


def test_a_failed_job_log_append_keeps_the_recorded_revision_without_raising(mgr, monkeypatch):
    def lock_timeout(*args, **kwargs):
        raise TimeoutError("Could not acquire lock job.log")

    monkeypatch.setattr(wsm_module, "append_job_log", lock_timeout)
    assert mgr.save_execution_state_checkpoint(STATE_A, step="dock") == 1
    assert mgr.load_latest_state() == STATE_A


def test_a_refused_construction_creates_no_directory(tmp_path):
    job_dir = tmp_path / "job_corrupt"
    job_dir.mkdir()
    (job_dir / "workflow_manifest.json").write_text("{", encoding="utf-8")

    with pytest.raises(CorruptJsonError):
        WorkflowStateManager(job_dir)

    assert sorted(p.name for p in job_dir.iterdir()) == ["workflow_manifest.json"]


def _fail_latest_write(monkeypatch, mgr, latest_path):
    real_write = wsm_module.atomic_write_json

    def failing(path, payload, *args, **kwargs):
        if path == latest_path:
            raise OSError("disk full")
        return real_write(path, payload, *args, **kwargs)

    monkeypatch.setattr(wsm_module, "atomic_write_json", failing)


def test_a_lagging_parameters_copy_is_found_past_later_state_revisions(mgr, monkeypatch):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    _fail_latest_write(monkeypatch, mgr, mgr.parameters_file)
    mgr.save_parameters_checkpoint(PARAMS_B, source="edit")
    monkeypatch.undo()
    mgr.save_execution_state_checkpoint(STATE_A, step="dock")  # Revision 3: no parameters

    assert mgr.load_latest_parameters()["center"] == PARAMS_B["center"]


def test_a_lagging_state_copy_falls_back_to_its_checkpoint(mgr, monkeypatch):
    mgr.save_execution_state_checkpoint(STATE_A, step="prepare")
    _fail_latest_write(monkeypatch, mgr, mgr.state_file)
    mgr.save_execution_state_checkpoint(STATE_B, step="dock")

    assert mgr.load_latest_state() == STATE_B


def test_the_lagging_copy_check_skips_malformed_events(mgr, monkeypatch):
    import json as _json

    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    _fail_latest_write(monkeypatch, mgr, mgr.parameters_file)
    mgr.save_parameters_checkpoint(PARAMS_B, source="edit")
    monkeypatch.undo()
    manifest = _json.loads(mgr.manifest_file.read_text(encoding="utf-8"))
    manifest["events"] += ["not an event", {"revision": "3"}, {"revision": True}]
    mgr.manifest_file.write_text(_json.dumps(manifest), encoding="utf-8")

    assert mgr.load_latest_parameters()["center"] == PARAMS_B["center"]


def test_a_bool_revision_is_not_read_as_revision_one(mgr):
    import json as _json

    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    copy = _json.loads(mgr.parameters_file.read_text(encoding="utf-8"))
    copy["revision"] = 0
    copy["parameters"] = {**copy["parameters"], "center": [9.0, 9.0, 9.0]}
    mgr.parameters_file.write_text(_json.dumps(copy), encoding="utf-8")
    manifest = _json.loads(mgr.manifest_file.read_text(encoding="utf-8"))
    manifest["events"] = [{"revision": True}]
    mgr.manifest_file.write_text(_json.dumps(manifest), encoding="utf-8")

    assert mgr.load_latest_parameters()["center"] == [9.0, 9.0, 9.0]


@pytest.mark.parametrize("kind", ["parameters", "state"])
def test_a_first_revision_whose_copy_was_never_written_falls_back_to_its_checkpoint(mgr, monkeypatch, kind):
    # The copy's write failed on the first Revision of its kind, so there is no
    # copy at all: the recorded Revision's checkpoint is still the truth.
    latest = mgr.parameters_file if kind == "parameters" else mgr.state_file
    _fail_latest_write(monkeypatch, mgr, latest)
    if kind == "parameters":
        mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    else:
        mgr.save_execution_state_checkpoint(STATE_A, step="dock")
    monkeypatch.undo()

    assert not latest.exists()
    if kind == "parameters":
        assert mgr.load_latest_parameters()["center"] == PARAMS_A["center"]
        assert mgr.get_parameters_revision() == 1
    else:
        assert mgr.load_latest_state() == STATE_A


@pytest.mark.parametrize("revision", ["drop", "keep"], ids=["copy-without-revision", "copy-at-its-revision"])
def test_a_copy_that_is_not_behind_its_revision_is_read_as_it_is(mgr, revision):
    # Only a copy older than the newest Revision falls back to the checkpoint:
    # one with no revision number, or at that Revision, is the truth.
    import json as _json

    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    copy = _json.loads(mgr.parameters_file.read_text(encoding="utf-8"))
    if revision == "drop":
        del copy["revision"]
    copy["parameters"] = {**copy["parameters"], "center": [7.0, 7.0, 7.0]}
    mgr.parameters_file.write_text(_json.dumps(copy), encoding="utf-8")

    assert mgr.load_latest_parameters()["center"] == [7.0, 7.0, 7.0]


# ---------------------------------------------------------------------------
# open_existing
# ---------------------------------------------------------------------------

def test_open_existing_writes_nothing_into_a_folder_without_history(tmp_path):
    assert WorkflowStateManager.open_existing(tmp_path / "job_none") is None
    (tmp_path / "job_prep").mkdir()
    assert WorkflowStateManager.open_existing(tmp_path / "job_prep") is None
    assert [p.name for p in tmp_path.rglob("*")] == ["job_prep"]


def test_open_existing_opens_a_job_and_refuses_one_without_its_manifest(mgr):
    mgr.save_parameters_checkpoint(PARAMS_A, source="initial_parse")
    assert WorkflowStateManager.open_existing(mgr.job_dir).get_current_revision() == 1
    mgr.manifest_file.unlink()
    with pytest.raises(ManifestMissingError):
        WorkflowStateManager.open_existing(mgr.job_dir)


def test_a_box_of_numbers_is_saved_as_floats_and_anything_else_as_given(tmp_path):
    sm = WorkflowStateManager(tmp_path / "job_floats")

    sm.save_parameters_checkpoint({"center": [1, 2, 3], "box_size": (20, 20.5, 20)}, source="test")
    saved = sm.load_latest_parameters()
    assert [type(v) for v in saved["center"] + saved["box_size"]] == [float] * 6
    assert saved["box_size"] == [20.0, 20.5, 20.0]

    sm.save_parameters_checkpoint({"center": ["", 2, 3], "box_size": [True, 1, 1]}, source="test")
    saved = sm.load_latest_parameters()
    assert saved["center"] == ["", 2, 3] and saved["box_size"] == [True, 1, 1]
