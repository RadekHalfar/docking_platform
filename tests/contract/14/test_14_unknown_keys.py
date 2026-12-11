"""Stage 14, EC6: unknown keys are tolerated, per file — each JSON file of the Job folder with an
unknown top-level key added is read by every reader named for it exactly as without the key.

"Exactly as without": every typed answer is equal; a reader that hands back the file's object
itself (`load_workflow_results`, `read_docking_progress`, `WorkflowResults.raw`) gives the same
object plus the unknown key, and nothing else changes. A reader that rewrites the file
(`rename_job`) keeps the key.

The Job folders are written by the product itself where it can (`WorkflowStateManager`,
`common.docking_stop`), so the files are today's real shapes, not the examples.

Host tier, files only.

    python3 -m pytest tests/contract/14 -p no:cacheprovider
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "acceptance" / "14"))
from stage14_support import STEPS, UNKNOWN_KEY, UNKNOWN_VALUE, with_unknown_key  # noqa: E402

pytestmark = pytest.mark.acceptance

PARAMETERS = {"protein_id": "1HSG", "ligand_ids": ["MK1"], "center": [13.0, 22.5, 5.6], "box_size": [22.0, 22.0, 22.0]}
RESULTS = {
    "job_id": "job_s14_keys", "job_name": "unknown keys", "status": "completed",
    "services_executed": list(STEPS),
    "results": {
        "get_input_files": {"protein_path": "/app/orchestrator_output/job_s14_keys/downloads/1HSG.pdb",
                            "ligand_paths": ["/app/orchestrator_output/job_s14_keys/downloads/MK1.sdf"], "status": "ok"},
        "prepare_ligands": {"status": "ok", "preparation_version": 2, "errors": [], "prepared_ligands": [
            {"id": "MK1", "pdbqt_path": "/app/orchestrator_output/job_s14_keys/prepared/MK1.pdbqt",
             "conversion_method": "meeko", "charges": "gasteiger", "ph_applied": True,
             "ph_method": "dimorphite-dl", "preparation_version": 2, "preparation_params": {"ph": 7.4}}]},
        "prepare_protein": {"status": "ok", "preparation_version": 2, "errors": [], "prepared_proteins": [
            {"id": "1HSG", "pdbqt_path": "/app/orchestrator_output/job_s14_keys/prepared/1HSG.pdbqt",
             "conversion_method": "meeko_polymer", "charges": "amber", "ph_applied": True,
             "ph_method": "propka", "preparation_version": 2, "preparation_params": {"ph": 7.4}}]},
        "dock": {"status": "ok", "docking_algorithm": "moldina", "errors": [], "failed_ligands": [], "results": [
            {"ligand_id": "MK1", "best_affinity": -9.1,
             "output_path": "/app/orchestrator_output/job_s14_keys/docking_results/MK1_out.pdbqt",
             "modes": [{"mode": 1, "affinity": -9.1}]}]},
        "visualize": {"status": "ok", "errors": [], "converted": [
            {"ligand_id": "MK1", "sdf_path": "/app/orchestrator_output/job_s14_keys/visualization/MK1_poses.sdf"}]},
    },
    "errors": [],
}


def _without(value):
    if isinstance(value, dict) and UNKNOWN_KEY in value:
        assert value[UNKNOWN_KEY] == UNKNOWN_VALUE
        return {k: v for k, v in value.items() if k != UNKNOWN_KEY}
    return value


def _snapshot(folder: Path) -> dict:
    return {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def _restore(folder: Path, snapshot: dict) -> None:
    for path in list(folder.rglob("*")):
        if path.is_file() and path not in snapshot:
            path.unlink()
    for path, data in snapshot.items():
        path.write_bytes(data)


# ---------------------------------------------------------------------------
# workflow_results.json
# ---------------------------------------------------------------------------

def _results_answers(base: Path, job: Path, monkeypatch) -> dict:
    """What every reader of `workflow_results.json` answers for this Job folder."""
    import benchmark_docking
    from services.llm_orchestrator.interactive_session import InteractiveSession, save_block, save_results_bundle
    from services.llm_orchestrator.job_comparator import compare_jobs, load_job_affinities, preparation_of_job
    from services.llm_orchestrator.workflow_results import read_results
    from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager
    from ui.core.sessions import list_sessions, load_workflow_results

    typed = read_results(job, strict=True)
    session = InteractiveSession()
    session.activate(job.name, WorkflowStateManager(job))
    monkeypatch.setattr(benchmark_docking, "OUTPUT_BASE_HOST", base)
    saved = save_results_bundle(job, "keys", "all", 1, dict(PARAMETERS), overwrite=True)
    metadata = json.loads((Path(saved["bundle_path"]) / "metadata.json").read_text(encoding="utf-8"))
    bundle = sorted(p.relative_to(saved["bundle_path"]).as_posix() for p in Path(saved["bundle_path"]).rglob("*") if p.is_file())
    compared = compare_jobs([str(job)])
    completed, failed = list_sessions(base)
    return {
        "read_results": (typed.job_id, typed.status, typed.services_executed,
                         [typed.step_result(step) for step in STEPS], _without(dict(typed.raw))),
        "load_workflow_results": _without(load_workflow_results(base, job.name)),
        "load_job_affinities": load_job_affinities(str(job)),
        "preparation_of_job": preparation_of_job(job),
        "compare_jobs": {k: compared[k] for k in ("ligands", "jobs", "algorithms", "preparation", "affinities", "warnings")},
        "list_sessions": ([{k: v for k, v in j.items() if k != "job_dir"} for j in completed], failed),
        "save_block": save_block(session),
        "save_results_bundle": (bundle, {k: v for k, v in metadata.items() if k != "timestamp"}),
        "benchmark_load_job_files": benchmark_docking.load_job_files(job.name, None),
    }


def test_every_reader_of_workflow_results_ignores_an_unknown_key(tmp_path, monkeypatch):
    """EC6 for `workflow_results.json`: read_results, Load, the Sessions listing, the
    comparator, the save gate, the saved-bundle writer and the benchmark's reader."""
    from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager

    base = tmp_path / "base"
    job = base / "job_s14_keys"
    state_manager = WorkflowStateManager(job)
    state_manager.save_parameters_checkpoint(dict(PARAMETERS), source="initial_parse")
    state_manager.end_run(state_manager.begin_run(list(STEPS)), "completed", list(STEPS), {"receptor": 2, "ligand": 2})
    for folder, names in (("docking_results", ("MK1_out.pdbqt", "MK1_moldina_output.log")),
                          ("visualization", ("MK1_poses.sdf",))):
        (job / folder).mkdir()
        for name in names:
            (job / folder / name).write_text("x\n", encoding="utf-8")
    results_file = job / "workflow_results.json"

    results_file.write_text(json.dumps(RESULTS), encoding="utf-8")
    plain = _results_answers(base, job, monkeypatch)
    results_file.write_text(json.dumps(with_unknown_key(RESULTS)), encoding="utf-8")
    extended = _results_answers(base, job, monkeypatch)

    for reader in plain:
        assert extended[reader] == plain[reader], reader
    assert plain["save_block"] is None and plain["load_job_affinities"] == {"MK1": -9.1}


def test_renaming_a_session_keeps_an_unknown_key(tmp_path):
    """EC6 for the one reader that writes the file back: `rename_job` keeps the unknown key."""
    from ui.job_history import rename_job

    job = tmp_path / "job_s14_keys"
    job.mkdir()
    (job / "workflow_results.json").write_text(json.dumps(with_unknown_key(RESULTS)), encoding="utf-8")
    rename_job(str(job), "renamed")

    written = json.loads((job / "workflow_results.json").read_text(encoding="utf-8"))
    assert written[UNKNOWN_KEY] == UNKNOWN_VALUE
    assert written["job_name"] == "renamed"
    assert _without(written) == {**RESULTS, "job_name": "renamed"}


# ---------------------------------------------------------------------------
# What WorkflowStateManager writes: manifest, checkpoints, parameters, run record
# ---------------------------------------------------------------------------

def _state_answers(job: Path) -> tuple:
    from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager

    state_manager = WorkflowStateManager(job)
    return (state_manager.get_current_revision(), state_manager.get_parameters_revision(),
            state_manager.load_latest_parameters(), state_manager.list_runs(), state_manager.unended_run(),
            state_manager.run_record_damaged(), state_manager.parameters_ran(),
            sorted(state_manager.pending_parameters()), state_manager.steps_to_redo())


def test_every_file_the_state_manager_writes_is_read_the_same_with_an_unknown_key(tmp_path):
    """EC6 for `workflow_manifest.json`, `checkpoints/rev_*_{parameters,state}.json`,
    `workflow_parameters.json` and `run_record.json`: the state manager's answers (Revisions,
    latest Parameters, runs, pending Parameters, Steps to redo) are unchanged, file by file."""
    from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager

    job = tmp_path / "job_s14_state"
    state_manager = WorkflowStateManager(job)
    state_manager.save_parameters_checkpoint(dict(PARAMETERS), source="initial_parse")
    run = state_manager.begin_run(list(STEPS))
    state_manager.save_execution_state_checkpoint({"get_input_files_output": "/x"}, step="get_input_files")
    state_manager.end_run(run, "completed", ["get_input_files"], {"receptor": None, "ligand": None})
    state_manager.save_parameters_checkpoint({**PARAMETERS, "ligand_ids": ["MK1", "ATP"]}, source="user_update")

    files = sorted(p for p in job.rglob("*.json") if not p.name.startswith("."))
    names = {p.relative_to(job).as_posix() for p in files}
    assert {"workflow_manifest.json", "run_record.json"} <= names, names
    assert any(n.startswith("checkpoints/rev_") and n.endswith("_parameters.json") for n in names), names
    assert any(n.startswith("checkpoints/rev_") and n.endswith("_state.json") for n in names), names

    snapshot = _snapshot(job)
    plain = _state_answers(job)
    _restore(job, snapshot)
    for path in files:
        document = json.loads(snapshot[path].decode("utf-8"))
        if not isinstance(document, dict):
            continue
        path.write_text(json.dumps(with_unknown_key(document)), encoding="utf-8")
        assert _state_answers(job) == plain, path.relative_to(job).as_posix()
        _restore(job, snapshot)


# ---------------------------------------------------------------------------
# The live-run pointer, the progress snapshot, docking_box.json
# ---------------------------------------------------------------------------

def test_the_pointer_and_the_progress_snapshot_are_read_the_same_with_an_unknown_key(tmp_path):
    """EC6 for `docking_results/current_docking_run.json` (its readers in `common.docking_stop`)
    and `docking_results/docking_progress_<run_id>.json` (the Results view's progress reader)."""
    from common.docking_stop import current_run_file, read_current_run, write_current_run
    from ui.core.results_view import currently_docking, read_docking_progress

    docking = tmp_path / "job_s14_live" / "docking_results"
    docking.mkdir(parents=True)
    write_current_run(docking, "s14run")
    now = datetime.now(timezone.utc)
    progress = {"total": 2, "completed": 1, "failed": 0, "status": "running",
                "in_progress": [{"ligand": "MK1", "started_at": now.isoformat()}]}
    (docking / "docking_progress_s14run.json").write_text(json.dumps(progress), encoding="utf-8")

    def answers():
        snapshot = read_docking_progress(tmp_path, "job_s14_live")
        return (read_current_run(docking), current_run_file(docking, "progress"), current_run_file(docking, "center"),
                _without(snapshot), currently_docking(snapshot, now))

    plain = answers()
    pointer = json.loads((docking / "current_docking_run.json").read_text(encoding="utf-8"))
    (docking / "current_docking_run.json").write_text(json.dumps(with_unknown_key(pointer)), encoding="utf-8")
    assert answers() == plain
    (docking / "docking_progress_s14run.json").write_text(json.dumps(with_unknown_key(progress)), encoding="utf-8")
    assert answers() == plain
    assert plain[0] == "s14run" and plain[3] == progress


def test_an_older_jobs_docking_box_is_read_the_same_with_an_unknown_key(tmp_path):
    """EC6 for `docking_box.json` (Jobs from before Stage 10): the saved-bundle writer keeps its
    `source` tag when the box matches the Parameters, with or without an unknown key."""
    from services.llm_orchestrator.interactive_session import save_results_bundle

    job = tmp_path / "job_s14_box"
    job.mkdir()
    box = {"job_id": job.name, "center": PARAMETERS["center"], "box_size": PARAMETERS["box_size"], "source": "ligand_center"}

    def bundle_box(document, name):
        (job / "docking_box.json").write_text(json.dumps(document), encoding="utf-8")
        saved = save_results_bundle(job, name, "all", 1, dict(PARAMETERS))
        written = json.loads((Path(saved["bundle_path"]) / "docking_box.json").read_text(encoding="utf-8"))
        return {k: v for k, v in written.items() if k != "job_id"}

    plain = bundle_box(box, "plain")
    assert plain["source"] == "ligand_center"
    assert bundle_box(with_unknown_key(box), "extended") == plain
