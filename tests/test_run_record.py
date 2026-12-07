"""The run record: `<job>/run_record.json`, written by WorkflowStateManager for each run."""

from __future__ import annotations

import json

import pytest

import services.llm_orchestrator.workflow_state_manager as wsm_module
from services.llm_orchestrator import WorkflowStateManager
from services.llm_orchestrator.orchestrator import VERBOSITY_LOW, WorkflowOrchestrator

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
        output_base=str(sm.job_dir.parent), verbosity=VERBOSITY_LOW, on_message=lambda _m: None)
    orchestrator.call_mcp_tool = call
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
