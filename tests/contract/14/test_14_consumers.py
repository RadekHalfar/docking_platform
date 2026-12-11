"""Stage 14's contract examples run against the consumers (EC3): each consumer code path runs
on its contract's example payloads without error and reads the values the example holds.

- the orchestrator's Step readers: a Workflow whose five Tools answer with their contracts'
  `<tool>.ok.json` examples (through `FakeToolServices`, built by `harness.orchestrator`);
- `step_outcome`: every result example of the five Workflow Tools;
- the comparator, the Results view, Load (`load_workflow_results`, the Sessions listing) and the
  save gate (`save_block`, `save_results_bundle`): every `workflow_results.<case>.json` example
  of `job-folder`, written as a Job's `workflow_results.json`;
- `WorkflowStateManager` on the `run_record` examples; the progress reader on the
  `current_docking_run` and `docking_progress` examples.

Host tier, no socket.

    python3 -m pytest tests/contract/14 -p no:cacheprovider
"""

from __future__ import annotations

import copy
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "acceptance" / "14"))
from stage14_support import (  # noqa: E402
    ALL_TOOLS,
    CONTRACT_OF_TOOL,
    STEP_OF_TOOL,
    STEPS,
    WORKFLOW_TOOLS,
    example,
    examples_of,
    load,
)

from tests import harness  # noqa: E402

pytestmark = pytest.mark.acceptance

BOX = {"center": [13.0, 22.5, 5.6], "box_size": [22.0, 22.0, 22.0]}


# ---------------------------------------------------------------------------
# The orchestrator's Step readers
# ---------------------------------------------------------------------------

def _ok_examples() -> dict:
    return {tool: example(CONTRACT_OF_TOOL[tool], tool, "ok") for tool in ALL_TOOLS}


def _subset_equal(stored: dict, expected: dict, label: str) -> None:
    for key, value in expected.items():
        assert key in stored and stored[key] == value, (label, key, stored.get(key), value)


def test_a_workflow_on_the_ok_examples_completes_and_stores_what_they_hold(tmp_path):
    """EC3, the orchestrator's Step readers: each Step reads the example reply of the Tool
    before it and passes its values on; the Steps store the replies' values."""
    from common.tool_fake import FakeToolServices

    replies = _ok_examples()
    handlers = {tool: (lambda reply: lambda _arguments: copy.deepcopy(reply))(replies[tool]) for tool in ALL_TOOLS}
    tools = FakeToolServices(handlers)
    download = replies["download_structures"]
    parameters = {"protein_id": Path(download["protein_path"]).stem.upper(),
                  "ligand_ids": [Path(p).stem for p in download["ligand_paths"]], **BOX}

    results = harness.orchestrator(tmp_path, tools).execute_workflow(
        {"services": list(STEPS), "parameters": parameters}, job_id="job_s14_examples")

    assert results["status"] == "completed", results.get("errors")
    assert results["services_executed"] == STEPS
    sent = {call.tool: dict(call.arguments) for call in tools.calls}
    assert sent["prepare_ligands"]["ligand_paths"] == download["ligand_paths"]
    assert sent["prepare_proteins"]["protein_paths"] == [download["protein_path"]]
    assert sent["run_docking"]["receptor_path"] == replies["prepare_proteins"]["prepared_proteins"][0]["pdbqt_path"]
    assert set(sent["run_docking"]["ligand_paths"]) == {
        e["pdbqt_path"] for e in replies["prepare_ligands"]["prepared_ligands"]}
    assert [r["ligand_id"] for r in sent["convert_docked_poses"]["pose_results"]] == [
        r["ligand_id"] for r in replies["run_docking"]["results"]]

    stored = results["results"]
    assert stored["get_input_files"]["protein_path"] == download["protein_path"]
    for tool in ("prepare_ligands", "prepare_proteins", "run_docking", "convert_docked_poses"):
        _subset_equal(stored[STEP_OF_TOOL[tool]], replies[tool], tool)
    on_disk = json.loads((tmp_path / "job_s14_examples" / "workflow_results.json").read_text(encoding="utf-8"))
    assert on_disk["results"] == json.loads(json.dumps(stored))


# ---------------------------------------------------------------------------
# step_outcome
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("tool", WORKFLOW_TOOLS)
def test_step_outcome_reads_every_result_example(tool):
    """EC3, `step_outcome`: `interpret_step` runs on each result example of the Tool, reports
    the example's own `status`, and names every per-item error the example carries."""
    from services.llm_orchestrator.step_outcome import interpret_step

    found = examples_of(CONTRACT_OF_TOOL[tool], tool)
    assert found, f"no result example for {tool}"
    for path in found:
        payload = load(path)
        outcome = interpret_step(STEP_OF_TOOL[tool], payload)
        if isinstance(payload.get("status"), str):
            assert outcome.status == payload["status"], (path.name, outcome)
        if payload.get("status") in ("partial", "failed"):
            assert not outcome.ok and outcome.notes, (path.name, outcome)
        notes = "\n".join(outcome.notes)
        for entry in payload.get("errors") or []:
            if isinstance(entry, dict) and isinstance(entry.get("error"), str):
                assert entry["error"] in notes, (path.name, entry["error"], notes)


# ---------------------------------------------------------------------------
# workflow_results.json: comparator, Results view, Load, save gate
# ---------------------------------------------------------------------------

def _results_examples():
    found = examples_of("job-folder", "workflow_results")
    assert found, "job-folder has no workflow_results example"
    return [(path.name, load(path)) for path in found]


def _job_with(root: Path, job_id: str, payload: dict) -> Path:
    job = root / job_id
    job.mkdir(parents=True)
    (job / "workflow_results.json").write_text(json.dumps(payload), encoding="utf-8")
    return job


def _dock_entries(payload: dict) -> list:
    dock = (payload.get("results") or {}).get("dock") or {}
    return [e for e in dock.get("results") or [] if isinstance(e, dict) and isinstance(e.get("ligand_id"), str)]


def _expected_affinities(payload: dict) -> dict:
    expected, seen = {}, {}
    for entry in _dock_entries(payload):
        seen[entry["ligand_id"]] = seen.get(entry["ligand_id"], 0) + 1
        key = entry["ligand_id"] if seen[entry["ligand_id"]] == 1 else f"{entry['ligand_id']} #{seen[entry['ligand_id']]}"
        expected[key] = entry.get("best_affinity")
    return expected


def test_the_comparator_reads_the_affinities_and_preparation_each_example_holds(tmp_path):
    """EC3, the comparator: `load_job_affinities`, `compare_jobs` and `preparation_of_job`."""
    from services.llm_orchestrator.job_comparator import compare_jobs, load_job_affinities, preparation_of_job

    for index, (name, payload) in enumerate(_results_examples()):
        job = _job_with(tmp_path, f"job_s14_cmp_{index}", payload)
        assert load_job_affinities(str(job)) == _expected_affinities(payload), name
        if _dock_entries(payload):
            compared = compare_jobs([str(job)])
            assert compared["ligands"] == sorted(_expected_affinities(payload)), name
        steps = payload.get("results") or {}
        preparation = preparation_of_job(job)
        if "preparation_version" in (steps.get("prepare_protein") or {}):
            assert preparation["version"] == steps["prepare_protein"]["preparation_version"], name
        if "preparation_version" in (steps.get("prepare_ligands") or {}):
            assert preparation["ligand"]["version"] == steps["prepare_ligands"]["preparation_version"], name


def test_the_results_view_reads_each_example(tmp_path):
    """EC3, the Results view (`ui/core/results_view.py`, what both front ends show)."""
    from ui.core import results_view

    for index, (name, payload) in enumerate(_results_examples()):
        by_ligand = results_view.dock_results_by_ligand(payload)
        assert {e["ligand_id"] for e in _dock_entries(payload)} <= set(by_ligand), name
        assert isinstance(results_view.outcome_notes(payload), list), name
        caption = results_view.docked_with_caption(payload)
        assert (caption is not None) == bool((payload.get("results") or {}).get("dock")), (name, caption)
        job_id = f"job_s14_view_{index}"
        _job_with(tmp_path, job_id, payload)
        results_view.read_results_data(tmp_path, job_id, payload)


def test_load_and_the_sessions_listing_read_each_example(tmp_path):
    """EC3, Load: `load_workflow_results` gives the file's values; the Sessions listing shows the
    Job with the name and protein the example holds."""
    from ui.core.sessions import list_sessions, load_workflow_results

    for index, (name, payload) in enumerate(_results_examples()):
        base = tmp_path / f"base_{index}"
        _job_with(base, "job_s14_load", payload)
        assert load_workflow_results(base, "job_s14_load") == payload, name
        completed, failed = list_sessions(base)
        listed = completed + failed
        assert [job["job_id"] for job in listed] == ["job_s14_load"], (name, listed)
        protein = ((payload.get("results") or {}).get("get_input_files") or {}).get("protein_path")
        if protein:
            assert listed[0]["protein_id"] == Path(protein).stem, (name, listed[0])
        if isinstance(payload.get("job_name"), str):
            assert listed[0]["job_name"] == payload["job_name"], (name, listed[0])
        assert (listed[0] in completed) == (payload.get("status") == "completed"), (name, payload.get("status"))


def test_the_save_gate_reads_each_example(tmp_path):
    """EC3, the save gate: `save_block` decides from the example's `status`, and a saved bundle
    records the preparation the example holds."""
    from services.llm_orchestrator.interactive_session import InteractiveSession, save_block, save_results_bundle
    from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager

    for index, (name, payload) in enumerate(_results_examples()):
        job_id = f"job_s14_save_{index}"
        state_manager = WorkflowStateManager(tmp_path / job_id)
        state_manager.save_parameters_checkpoint({"protein_id": "1HSG", "ligand_ids": ["MK1"], **BOX}, source="initial_parse")
        run = state_manager.begin_run(list(STEPS))
        state_manager.end_run(run, "completed", list(STEPS), {"receptor": 2, "ligand": 2})
        (tmp_path / job_id / "workflow_results.json").write_text(json.dumps(payload), encoding="utf-8")
        session = InteractiveSession()
        session.activate(job_id, state_manager)

        block = save_block(session)
        if payload.get("status") == "completed":
            assert block is None, (name, block)
        else:
            assert block is not None and block.status == payload.get("status"), (name, block)

        saved = save_results_bundle(tmp_path / job_id, "s14", "all", 1, dict(BOX))
        assert saved["success"], (name, saved)
        metadata = json.loads((Path(saved["bundle_path"]) / "metadata.json").read_text(encoding="utf-8"))
        receptor = ((payload.get("results") or {}).get("prepare_protein") or {}).get("preparation_version")
        assert metadata["preparation_version"] == receptor, (name, metadata["preparation_version"])


# ---------------------------------------------------------------------------
# run_record.json, the live-run pointer and the progress snapshot
# ---------------------------------------------------------------------------

def test_the_state_manager_reads_each_run_record_example(tmp_path):
    """EC3 for `run_record.json`: `WorkflowStateManager.list_runs` gives the example's runs."""
    from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager

    found = examples_of("job-folder", "run_record")
    assert found
    for index, path in enumerate(found):
        job = tmp_path / f"job_s14_runs_{index}"
        job.mkdir()
        (job / "run_record.json").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        state_manager = WorkflowStateManager(job)
        assert state_manager.list_runs() == load(path)["runs"], path.name
        assert not state_manager.run_record_damaged(), path.name


def test_the_progress_reader_follows_the_pointer_example_to_the_progress_example(tmp_path):
    """EC3 for the live-run protocol (R2-20): the Results view's progress reader finds the
    snapshot the `current_docking_run` example points at and reads it as the example holds it."""
    from ui.core.results_view import currently_docking, read_docking_progress

    pointers = examples_of("job-folder", "current_docking_run")
    progress = examples_of("job-folder", "docking_progress")
    assert pointers and progress
    run_id = load(pointers[0])["run_id"]
    for index, path in enumerate(progress):
        docking = tmp_path / f"job_s14_progress_{index}" / "docking_results"
        docking.mkdir(parents=True)
        (docking / "current_docking_run.json").write_text(pointers[0].read_text(encoding="utf-8"), encoding="utf-8")
        (docking / f"docking_progress_{run_id}.json").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")

        snapshot = read_docking_progress(tmp_path, f"job_s14_progress_{index}")
        assert snapshot == load(path), path.name
        currently_docking(snapshot, datetime.now(timezone.utc))
