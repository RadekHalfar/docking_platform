"""The dock step when its run_docking call fails: the run pointer and the error it reports."""

from __future__ import annotations

import json

import services.llm_orchestrator.orchestrator as orchestrator_module
from services.llm_orchestrator import WorkflowStateManager
from services.llm_orchestrator.orchestrator import WorkflowOrchestrator
from tests.tool_doubles import mock_tools

PARAMS = {
    "protein_id": "6lu7",
    "ligand_ids": ["A"],
    "center": [0.0, 0.0, 0.0],
    "box_size": [20.0, 20.0, 20.0],
}


def _dock_ready(tmp_path, job_id):
    state_manager = WorkflowStateManager(tmp_path / job_id)
    state_manager.save_parameters_checkpoint(PARAMS, source="test")
    state_manager.save_execution_state_checkpoint(
        {
            "prepared_protein": "/app/orchestrator_output/x/prepared/receptor.pdbqt",
            "prepared_ligands": ["/app/orchestrator_output/x/prepared/A.pdbqt"],
        },
        step="prepare_protein",
    )
    return state_manager


def _run_dock(tmp_path, job_id, call):
    state_manager = _dock_ready(tmp_path, job_id)
    tools = mock_tools()
    orchestrator = WorkflowOrchestrator(output_base=str(tmp_path), tools=tools)
    tools.call = call
    return orchestrator.execute_workflow(
        {"services": ["dock"], "parameters": PARAMS}, job_id=job_id, state_manager=state_manager,
    )


def test_a_refused_second_run_leaves_the_pointer_on_the_live_run(tmp_path):
    job_id = "job_live"
    docking_dir = tmp_path / job_id / "docking_results"
    docking_dir.mkdir(parents=True)
    (docking_dir / "current_docking_run.json").write_text(
        json.dumps({"run_id": "liverun", "started_at": "2026-12-04T00:00:00+00:00"}), encoding="utf-8")
    (docking_dir / "center_liverun.txt").write_text("center_x = 0\n", encoding="utf-8")

    def refused(service_url, tool_name, arguments, timeout=300):
        raise RuntimeError(
            f"Tool execution failed: a docking run is already live in {docking_dir} (run liverun)")

    results = _run_dock(tmp_path, job_id, refused)

    assert results["status"] == "failed"
    pointer = json.loads((docking_dir / "current_docking_run.json").read_text(encoding="utf-8"))
    assert pointer["run_id"] == "liverun"
    assert not (docking_dir / "STOP_REQUESTED_liverun").exists()


def test_a_run_that_started_keeps_the_pointer_when_its_call_fails(tmp_path):
    job_id = "job_started"
    docking_dir = tmp_path / job_id / "docking_results"
    docking_dir.mkdir(parents=True)
    (docking_dir / "current_docking_run.json").write_text(
        json.dumps({"run_id": "oldrun", "started_at": "2026-12-04T00:00:00+00:00"}), encoding="utf-8")
    seen = {}

    def started_then_timed_out(service_url, tool_name, arguments, timeout=300):
        seen["run_id"] = arguments["run_id"]
        (docking_dir / f"center_{arguments['run_id']}.txt").write_text("center_x = 0\n", encoding="utf-8")
        raise RuntimeError("MCP call to run_docking timed out")

    _run_dock(tmp_path, job_id, started_then_timed_out)

    pointer = json.loads((docking_dir / "current_docking_run.json").read_text(encoding="utf-8"))
    assert pointer["run_id"] == seen["run_id"]
    assert (docking_dir / f"STOP_REQUESTED_{seen['run_id']}").exists()


def test_a_failing_stop_write_does_not_hide_the_dock_error(tmp_path, monkeypatch):
    def unwritable(docking_dir, run_id=None):
        raise PermissionError(f"Permission denied: {docking_dir}/STOP_REQUESTED_{run_id}")

    monkeypatch.setattr(orchestrator_module, "request_docking_stop", unwritable)

    def timed_out(service_url, tool_name, arguments, timeout=300):
        raise RuntimeError("MCP call to run_docking timed out")

    results = _run_dock(tmp_path, "job_masked", timed_out)

    assert results["status"] == "failed"
    assert any("timed out" in error for error in results["errors"]), results["errors"]
    assert not any("Permission denied" in error for error in results["errors"]), results["errors"]


def test_a_programming_error_in_the_cleanup_is_not_logged_away(tmp_path, monkeypatch):
    # Only I/O failures (and a bad run id) are expected here; anything else is
    # a bug and must surface, not become a one-line warning.
    def broken(docking_dir, run_id=None):
        raise TypeError("unexpected keyword")

    monkeypatch.setattr(orchestrator_module, "request_docking_stop", broken)

    import pytest

    with pytest.raises(TypeError):
        orchestrator_module._after_failed_dock_call(tmp_path, "run1", None)


def test_an_invalid_run_id_in_the_cleanup_is_logged_not_raised(tmp_path, caplog):
    orchestrator_module._after_failed_dock_call(tmp_path, "bad/id", None)

    assert "Could not write the stop flag of docking run bad/id" in caplog.text
