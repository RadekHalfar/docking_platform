"""The save gate: `save_block` decides whether a Session's results can be saved.

Both front ends call it (the CLI's `_handle_save_results`, the GUI's `save_block_reason`); each
words the refusal itself.
"""

from __future__ import annotations

import json
from pathlib import Path

from services.llm_orchestrator import InteractiveSession, WorkflowStateManager
from services.llm_orchestrator.interactive_session import SaveBlock, save_block

PARAMS = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}


def _session(tmp_path: Path, status="completed", ran=True) -> InteractiveSession:
    sm = WorkflowStateManager(tmp_path / "job_x")
    sm.save_parameters_checkpoint(dict(PARAMS), source="initial_parse")
    if ran:
        sm.save_execution_state_checkpoint({"dock_output": "/out"}, step="dock")
    if status is not None:
        (sm.job_dir / "workflow_results.json").write_text(json.dumps({"status": status}), encoding="utf-8")
    session = InteractiveSession()
    session.activate("job_x", sm, last_results={"status": status})
    return session


def test_no_active_job_is_refused_as_no_job():
    assert save_block(InteractiveSession()).code == "no_job"


def test_a_completed_run_with_nothing_pending_can_be_saved(tmp_path):
    assert save_block(_session(tmp_path)) is None


def test_a_running_session_is_refused_before_anything_else(tmp_path):
    session = _session(tmp_path)
    session.pending_changed_params = {"ph"}
    assert save_block(session, running=True).code == "running"


def test_pending_changes_are_named_sorted(tmp_path):
    session = _session(tmp_path)
    session.pending_changed_params = {"ph", "center"}
    block = save_block(session)
    assert (block.code, block.changed) == ("pending_changes", ("center", "ph"))


def test_parameters_no_step_ran_with_carry_their_revision(tmp_path):
    session = _session(tmp_path)
    revision = session.state_manager.save_parameters_checkpoint({**PARAMS, "ph": 6.0}, source="interactive_update")
    block = save_block(session)
    assert (block.code, block.revision) == ("parameters_not_run", revision)


def test_a_failed_last_run_on_disk_is_refused_with_its_status(tmp_path):
    block = save_block(_session(tmp_path, status="failed"))
    assert (block.code, block.status) == ("last_run_not_completed", "failed")


def test_the_status_on_disk_decides_not_the_in_memory_result(tmp_path):
    session = _session(tmp_path, status="cancelled")
    session.last_results = {"status": "completed"}
    assert save_block(session).status == "cancelled"


def test_a_missing_or_corrupt_results_file_is_refused_with_no_status(tmp_path):
    missing = _session(tmp_path / "a", status=None)
    assert (save_block(missing).code, save_block(missing).status) == ("last_run_not_completed", None)
    corrupt = _session(tmp_path / "b")
    (corrupt.state_manager.job_dir / "workflow_results.json").write_text("{", encoding="utf-8")
    assert save_block(corrupt).status is None


def test_a_status_that_is_not_text_is_refused_with_no_status(tmp_path):
    session = _session(tmp_path)
    (session.state_manager.job_dir / "workflow_results.json").write_text('{"status": 5}', encoding="utf-8")
    block = save_block(session)
    assert (block.code, block.status) == ("last_run_not_completed", None)


def test_a_run_that_has_not_ended_is_refused_before_the_pending_changes(tmp_path):
    session = _session(tmp_path)
    session.pending_changed_params = {"ph"}
    run = session.state_manager.begin_run(["dock"])
    assert save_block(session) == SaveBlock("last_run_not_completed", status="running")

    session.pending_changed_params = set()
    session.state_manager.end_run(run, "completed", ["dock"], {})
    assert save_block(session) is None


def test_a_damaged_run_record_is_refused_with_no_status(tmp_path):
    session = _session(tmp_path)
    session.state_manager.run_record_file.write_text("{", encoding="utf-8")
    assert save_block(session) == SaveBlock("last_run_not_completed", status=None)


def test_an_unreadable_latest_parameters_copy_is_refused_not_saved_unlabelled(tmp_path):
    """R9-3: a run completed, then a change was not run, then the latest Parameters copy was
    damaged. A fresh Session (a Load) must not be told it can save: the bundle would carry no
    Parameters while its Poses came from an earlier Revision."""
    from services.llm_orchestrator.interactive_session import save_session_results

    sm = WorkflowStateManager(tmp_path / "job_x")
    sm.save_parameters_checkpoint(dict(PARAMS), source="initial_parse")
    run = sm.begin_run(["dock"])
    sm.save_execution_state_checkpoint({"dock_output": "/out"}, step="dock")
    sm.end_run(run, "completed", ["dock"], {"receptor": None, "ligand": None})
    (sm.job_dir / "workflow_results.json").write_text(json.dumps({"status": "completed"}), encoding="utf-8")
    sm.save_parameters_checkpoint({**PARAMS, "center": [9.0, 9.0, 9.0]}, source="interactive_update")
    sm.parameters_file.write_text("{", encoding="utf-8")
    session = InteractiveSession()
    session.activate("job_x", sm)
    session.refresh_pending()

    assert save_block(session) is not None
    saved = save_session_results(sm, "trial", "all")
    assert saved["success"] is False and saved["bundle_path"] is None
    assert not (sm.job_dir / "saved_results").exists() or not any((sm.job_dir / "saved_results").iterdir())
