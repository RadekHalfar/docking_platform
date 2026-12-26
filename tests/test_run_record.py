"""The run record: `<job>/run_record.json`, written by WorkflowStateManager for each run."""

from __future__ import annotations

import json

import pytest

import services.llm_orchestrator.workflow_state_manager as wsm_module
from common.file_io import UnreadableJsonError
from services.llm_orchestrator import WorkflowStateManager
from services.llm_orchestrator.orchestrator import VERBOSITY_LOW, WorkflowOrchestrator
from services.llm_orchestrator.workflow_definition import CORE_PARAMS, WORKFLOW_STEPS
from tests.tool_doubles import mock_tools

PARAMS = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}
PREPARATION = {"receptor": 2, "ligand": 3}


@pytest.fixture
def sm(tmp_path):
    manager = WorkflowStateManager(tmp_path / "job_x")
    manager.save_parameters_checkpoint(PARAMS, source="initial_parse")
    return manager


# ---------------------------------------------------------------------------
# Writing it
# ---------------------------------------------------------------------------

def test_a_begun_run_is_on_disk_as_running(sm):
    assert sm.begin_run(["dock"]) == 1

    record = json.loads(sm.run_record_file.read_text(encoding="utf-8"))
    assert (record["version"], record["job_id"]) == (1, "job_x")
    (run,) = record["runs"]
    started = run.pop("started_at")
    assert started.endswith("+00:00")
    assert run == {
        "run": 1, "status": "running", "ended_at": None, "services": ["dock"], "services_executed": [],
        "parameters_revisions": [1], "end_revision": None, "preparation_version": None,
    }


def test_an_ended_run_keeps_its_start_and_gains_its_end(sm):
    run = sm.begin_run(["dock"])
    begun = sm.list_runs()[0]
    sm.save_execution_state_checkpoint({}, step="dock")

    sm.end_run(run, "completed", ["dock"], PREPARATION)

    ended = sm.list_runs()[0]
    assert ended.pop("ended_at").endswith("+00:00")
    assert ended == {
        **{k: v for k, v in begun.items() if k != "ended_at"},
        "status": "completed", "services_executed": ["dock"], "end_revision": 2, "preparation_version": PREPARATION,
    }


def test_ending_a_run_leaves_the_other_runs_alone(sm):
    first, second = sm.begin_run(["dock"]), sm.begin_run(["visualize"])

    sm.end_run(first, "failed", [], PREPARATION)

    assert [(r["run"], r["status"]) for r in sm.list_runs()] == [(1, "failed"), (2, "running")]
    assert sm.unended_run()["run"] == second


def test_a_run_whose_record_is_gone_is_not_written_back(sm, caplog):
    run = sm.begin_run(["dock"])
    sm.run_record_file.unlink()

    sm.note_run_parameters(run)
    sm.end_run(run, "completed", ["dock"], PREPARATION)

    assert not sm.run_record_file.exists()
    assert "run 1" in caplog.text


# ---------------------------------------------------------------------------
# execute_workflow
# ---------------------------------------------------------------------------

def _dock(sm, call):
    sm.save_execution_state_checkpoint(
        {"prepared_protein": "/app/x/receptor.pdbqt", "prepared_ligands": ["/app/x/A.pdbqt"]}, step="prepare_protein")
    orchestrator = WorkflowOrchestrator(
        output_base=str(sm.job_dir.parent), tools=mock_tools(side_effect=call), verbosity=VERBOSITY_LOW,
        on_message=lambda _m: None)
    return orchestrator.execute_workflow(
        {"services": ["dock"], "parameters": PARAMS}, job_id=sm.job_dir.name, state_manager=sm)


def test_execute_workflow_records_the_run_around_its_steps(sm):
    during = []

    def call(_url, _tool, _arguments, timeout=300):
        during.append(sm.unended_run())
        return {"status": "ok", "results": [], "successful": 1}

    assert _dock(sm, call)["status"] == "completed"
    assert (during[0]["status"], during[0]["services"]) == ("running", ["dock"])
    (run,) = sm.list_runs()
    assert (run["status"], run["services_executed"]) == ("completed", ["dock"])
    assert run["preparation_version"] == {"receptor": None, "ligand": None}


def test_execute_workflow_takes_the_preparation_versions_from_the_jobs_results(sm):
    (sm.job_dir / "workflow_results.json").write_text(json.dumps({"results": {
        "prepare_protein": {"preparation_version": 2}, "prepare_ligands": {"preparation_version": 3}}}))

    _dock(sm, lambda *_a, **_k: {"status": "ok", "results": []})

    assert sm.list_runs()[0]["preparation_version"] == PREPARATION


def test_a_killed_run_stays_running(sm):
    def ctrl_c(*_args, **_kwargs):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        _dock(sm, ctrl_c)

    assert sm.unended_run()["run"] == 1


def test_a_failure_to_record_the_end_is_logged_and_the_run_stays_running(sm, monkeypatch, caplog):
    def no_lock(*_args):
        raise TimeoutError("locked")

    monkeypatch.setattr(wsm_module.WorkflowStateManager, "end_run", no_lock)

    assert _dock(sm, lambda *_a, **_k: {"status": "ok", "results": []})["status"] == "completed"
    assert sm.unended_run() is not None and "locked" in caplog.text


# ---------------------------------------------------------------------------
# What is pending
# ---------------------------------------------------------------------------

def _change(sm, **updates):
    return sm.save_parameters_checkpoint({**PARAMS, **updates}, source="interactive_update")


def _run(sm, status="completed"):
    run = sm.begin_run(["dock"])
    sm.save_execution_state_checkpoint({}, step="dock")
    if status != "running":
        sm.end_run(run, status, ["dock"], PREPARATION)


def test_only_what_differs_from_the_completed_run_is_pending(sm):
    _run(sm)
    assert sm.pending_parameters() == set() and sm.parameters_ran()

    _change(sm, ph=6.5)

    assert sm.recorded_pending_parameters() == sm.pending_parameters() == {"ph"}
    assert not sm.parameters_ran()


def test_a_failed_run_after_the_completed_one_counts_after_an_undo(sm):
    _run(sm)
    _change(sm, protein_id="1HSG")
    _run(sm, "failed")
    sm.restore_revision(1)

    assert sm.pending_parameters() == {"protein_id"}


def test_the_record_cannot_say_without_a_completed_run(sm):
    _run(sm, "failed")
    assert sm.recorded_pending_parameters() is None
    assert sm.pending_parameters() == set()
    _change(sm, ph=6.5)
    assert sm.pending_parameters() == CORE_PARAMS


def test_the_fallback_is_a_set_of_its_own(sm):
    sm.pending_parameters().add("ph")
    assert sm.pending_parameters() == CORE_PARAMS


def test_steps_no_run_recorded_make_the_record_stale(sm):
    _run(sm)
    sm.save_execution_state_checkpoint({}, step="dock")
    assert sm.recorded_pending_parameters() is None


def test_an_earlier_run_that_ended_last_keeps_the_record_fresh(sm):
    """Two overlapping runs: the first one's Steps ended after the second's end."""
    first = sm.begin_run(["dock"])
    _run(sm)
    sm.save_execution_state_checkpoint({}, step="dock")
    sm.end_run(first, "completed", ["dock"], PREPARATION)
    assert sm.recorded_pending_parameters() == set()


def test_a_job_that_never_had_parameters_has_nothing_pending(tmp_path):
    sm = WorkflowStateManager(tmp_path / "job_y")
    _run(sm)
    assert sm.recorded_pending_parameters() == set()


def test_unreadable_latest_parameters_mean_the_record_cannot_say(sm):
    _run(sm)
    (sm.job_dir / "workflow_parameters.json").write_text("{", encoding="utf-8")
    assert sm.recorded_pending_parameters() is None


def test_an_unreadable_revision_means_the_record_cannot_say(sm):
    _run(sm)
    sm._checkpoint_path(1, "parameters").write_text("{", encoding="utf-8")
    assert sm.recorded_pending_parameters() is None


@pytest.mark.parametrize("field, value", [
    ("run", True), ("run", "1"), ("status", "done"), ("services", "dock"), ("parameters_revisions", 1),
    ("parameters_revisions", ["1"]), ("end_revision", None),
])
def test_a_run_with_a_field_of_the_wrong_kind_is_damage(sm, field, value):
    _run(sm)
    record = json.loads(sm.run_record_file.read_text(encoding="utf-8"))
    record["runs"][0][field] = value
    sm.run_record_file.write_text(json.dumps(record), encoding="utf-8")

    assert sm.run_record_damaged() and sm.list_runs() == []


def test_the_steps_to_redo(sm):
    assert sm.steps_to_redo() == [] and not sm.run_record_damaged()
    _run(sm, "running")
    assert sm.steps_to_redo() == ["dock"]
    _run(sm)
    assert sm.steps_to_redo() == []
    sm.run_record_file.write_text("{", encoding="utf-8")
    assert sm.steps_to_redo() == list(WORKFLOW_STEPS)


def _run_steps(sm, steps, status="completed", executed=None):
    run = sm.begin_run(steps)
    sm.save_execution_state_checkpoint({}, step="dock")
    sm.end_run(run, status, steps if executed is None else executed, PREPARATION)


def test_a_run_that_reused_a_steps_files_does_not_count_for_the_keys_of_that_step(sm):
    _run_steps(sm, list(WORKFLOW_STEPS))
    _change(sm, protein_id="1HSG", center=[9.0, 9.0, 9.0])

    _run_steps(sm, ["dock", "visualize"])

    assert sm.pending_parameters() == {"protein_id"}


def test_the_run_that_last_ran_a_step_decides_after_an_undo(sm):
    _run_steps(sm, list(WORKFLOW_STEPS))
    _change(sm, protein_id="1HSG")
    _run_steps(sm, ["get_input_files", "prepare_protein", "dock", "visualize"])
    sm.restore_revision(1)

    _run_steps(sm, ["dock", "visualize"])

    assert sm.pending_parameters() == {"protein_id"}


def test_a_rerun_of_only_the_steps_a_failed_run_never_reached_counts_for_everything(sm):
    _run_steps(sm, list(WORKFLOW_STEPS), "failed", ["get_input_files", "prepare_ligands", "prepare_protein"])
    _run_steps(sm, ["dock", "visualize"])
    assert sm.pending_parameters() == set()


def test_a_failed_runs_finished_steps_are_its_own(sm):
    _run_steps(sm, list(WORKFLOW_STEPS))
    _change(sm, protein_id="1HSG")
    _run_steps(sm, ["get_input_files", "prepare_protein", "dock", "visualize"], "failed",
               ["get_input_files", "prepare_protein"])
    _run_steps(sm, ["dock", "visualize"])

    assert sm.pending_parameters() == set()


def test_a_run_that_could_not_be_recorded_keeps_the_jobs_results(sm, monkeypatch):
    (sm.job_dir / "workflow_results.json").write_text(json.dumps({
        "status": "completed", "services_executed": ["dock"], "results": {"dock": {"results": []}}}))
    before = (sm.job_dir / "workflow_results.json").read_bytes()

    def no_lock(*_args):
        raise TimeoutError("locked")

    monkeypatch.setattr(wsm_module.WorkflowStateManager, "begin_run", no_lock)
    result = _dock(sm, lambda *_a, **_k: pytest.fail("a tool was called"))

    assert (result["status"], result["errors"]) == ("failed", ["locked"])
    assert (sm.job_dir / "workflow_results.json").read_bytes() == before


@pytest.mark.parametrize("field", ["services", "services_executed"])
def test_a_run_whose_steps_are_not_names_is_damage(sm, field):
    _run(sm)
    record = json.loads(sm.run_record_file.read_text(encoding="utf-8"))
    record["runs"][0][field] = [{}]
    sm.run_record_file.write_text(json.dumps(record), encoding="utf-8")

    assert sm.run_record_damaged() and sm.steps_to_redo() == list(WORKFLOW_STEPS)


def test_a_record_that_cannot_be_read_is_not_replaced(sm, monkeypatch):
    _run(sm)

    def unreadable(path):
        raise UnreadableJsonError(path, "no permission")

    with monkeypatch.context() as m:
        m.setattr(wsm_module, "load_json_dict", unreadable)
        with pytest.raises(UnreadableJsonError):
            sm.begin_run(["dock"])
    assert [r["run"] for r in sm.list_runs()] == [1]


def test_a_step_a_failed_run_did_not_finish_still_has_the_earlier_runs_files(sm):
    _run_steps(sm, list(WORKFLOW_STEPS))
    _change(sm, protein_id="1HSG")
    _run_steps(sm, ["get_input_files", "prepare_protein", "dock", "visualize"], "failed", ["get_input_files"])

    _run_steps(sm, ["dock", "visualize"])

    assert sm.pending_parameters() == {"protein_id"}


def test_a_completed_run_counts_for_every_step_it_was_asked_for(sm):
    _run_steps(sm, list(WORKFLOW_STEPS))
    _change(sm, center=[9.0, 9.0, 9.0])

    _run_steps(sm, ["dock", "visualize"], executed=["dock"])

    assert sm.pending_parameters() == set()


def test_a_key_that_affects_no_step_is_pending_until_the_next_run(sm):
    _run_steps(sm, list(WORKFLOW_STEPS))
    _change(sm, note="x")
    assert sm.pending_parameters() == {"note"}
    _run_steps(sm, ["dock", "visualize"])
    assert sm.pending_parameters() == set()


def test_an_unreadable_record_counts_as_damaged_and_a_corrupt_one_is_replaced(sm, monkeypatch):
    def unreadable(path):
        raise UnreadableJsonError(path, "no permission")

    with monkeypatch.context() as m:
        m.setattr(wsm_module, "load_json_dict", unreadable)
        assert sm.run_record_damaged()
    sm.run_record_file.write_text("{", encoding="utf-8")
    assert sm.begin_run(["dock"]) == 1


def test_a_revision_saved_during_a_run_is_recorded_when_the_next_step_reads_it(sm):
    sm.save_execution_state_checkpoint(
        {"prepared_protein": "/app/x/receptor.pdbqt", "prepared_ligands": ["/app/x/A.pdbqt"]}, step="prepare_protein")
    saved = []

    def call(_url, tool, _arguments, timeout=300):
        if not saved:
            sm.save_parameters_checkpoint({**PARAMS, "exhaustiveness": 16}, source="followup")
            saved.append(sm.get_parameters_revision())
        return {"status": "ok", "results": [], "successful": 1}

    WorkflowOrchestrator(
        output_base=str(sm.job_dir.parent), tools=mock_tools(side_effect=call), verbosity=VERBOSITY_LOW,
        on_message=lambda _m: None,
    ).execute_workflow({"services": ["dock", "visualize"], "parameters": PARAMS},
                       job_id=sm.job_dir.name, state_manager=sm)

    assert sm.list_runs()[0]["parameters_revisions"] == [1, *saved]


def test_a_record_whose_runs_are_no_objects_is_damaged(sm):
    sm.run_record_file.write_text(json.dumps({"version": 1, "job_id": "job_x", "runs": ["dock"]}), encoding="utf-8")

    assert sm.run_record_damaged()
    assert sm.steps_to_redo() == list(WORKFLOW_STEPS)
