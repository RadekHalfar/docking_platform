"""Characterisation for Stage 14 (EC7): each of today's seven readers of `workflow_results.json`
keeps its answer on a valid, a missing, a corrupt and an unknown-key file when it moves onto
`read_results`.

The seven modules that spell the file today (2026-12-11), each read at its public interface:

1. `services/llm_orchestrator/orchestrator.py` — `execute_workflow` merges a run into the file;
2. `ui/core/sessions.py` — `load_workflow_results`;
3. `services/llm_orchestrator/job_comparator.py` — `load_job_affinities`, `preparation_of_job`,
   `compare_jobs`;
4. `ui/job_history.py` — `list_completed_and_failed_jobs` (the Sessions listing), `rename_job`;
5. `services/llm_orchestrator/interactive_session.py` — `save_block`, `save_session_results`
   (the save gate) and `save_results_bundle` (which ligands' files a bundle copies, and the
   preparation it records);
6. `nlp_orchestrator.py` — `process_workflow`, after a run that started and then raised: the
   Session's last results are re-read from the Job folder;
7. `benchmark_docking.py` — `load_job_files`.

The expected values were taken by running each reader on today's code with the four files below
(`tests/characterization/14` was pinned on 2026-12-11; the orchestrator's merge through its
`call_mcp_tool`, which Stage 13 replaces with the `ToolServices` port, so that check builds the
orchestrator through `harness.orchestrator` and Stage 13's `FakeToolServices`). Odd behaviour
is pinned as found and named in the test: a corrupt file is overwritten by the next run as if it
were missing; an unknown top-level key is not carried into a merged file; the Sessions listing
shows a corrupt file as a damaged failed Session; a missing or corrupt file makes a bundle copy
every ligand's files.

    python3 -m pytest tests/characterization/14 -p no:cacheprovider
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "acceptance" / "13"))
from stage13_support import world_handlers  # noqa: E402

from tests import harness  # noqa: E402

pytestmark = pytest.mark.acceptance

JOB = "job_char14"
STEPS = ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"]
PARAMETERS = {"protein_id": "1HSG", "ligand_ids": ["MK1"], "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}
VOLUME = "/app/orchestrator_output/job_char14"
VALID = {
    "job_id": JOB, "job_name": "pinned run", "status": "completed", "services_executed": list(STEPS),
    "results": {
        "get_input_files": {"protein_path": f"{VOLUME}/downloads/1HSG.pdb",
                            "ligand_paths": [f"{VOLUME}/downloads/MK1.sdf"], "status": "ok"},
        "prepare_ligands": {"status": "ok", "preparation_version": 2, "errors": [], "prepared_ligands": [
            {"id": "MK1", "pdbqt_path": f"{VOLUME}/prepared/MK1.pdbqt", "conversion_method": "meeko",
             "charges": "gasteiger", "ph_applied": True, "ph_method": "dimorphite-dl", "preparation_version": 2,
             "preparation_params": {"ph": 7.4}}]},
        "prepare_protein": {"status": "ok", "preparation_version": 2, "errors": [], "prepared_proteins": [
            {"id": "1HSG", "pdbqt_path": f"{VOLUME}/prepared/1HSG.pdbqt", "pdb_path": f"{VOLUME}/prepared/1HSG_prepared.pdb",
             "conversion_method": "meeko_polymer", "charges": "amber", "ph_applied": True, "ph_method": "propka",
             "preparation_version": 2, "preparation_params": {"ph": 7.4}}]},
        "dock": {"status": "ok", "docking_algorithm": "moldina", "errors": [], "failed_ligands": [], "results": [
            {"ligand_id": "MK1", "best_affinity": -9.1, "output_path": f"{VOLUME}/docking_results/MK1_out.pdbqt",
             "modes": [{"mode": 1, "affinity": -9.1}]},
            {"ligand_id": "XK2", "best_affinity": -7.5, "output_path": f"{VOLUME}/docking_results/XK2_out.pdbqt",
             "modes": [{"mode": 1, "affinity": -7.5}]}]},
        "visualize": {"status": "ok", "errors": [], "converted": [
            {"ligand_id": "MK1", "sdf_path": f"{VOLUME}/visualization/MK1_poses.sdf"}]},
    },
    "errors": [],
}
UNKNOWN = {**copy.deepcopy(VALID), "zz_future_field": {"added": "later"}}
CORRUPT = '{"job_id": "job_char14", "status": "compl'
VARIANTS = ("valid", "missing", "corrupt", "unknown")
READABLE = ("valid", "unknown")
PREPARATION = {"version": 2, "method": "meeko_polymer", "charges": "amber", "ph": 7.4,
               "ligand": {"version": 2, "method": "meeko", "charges": "gasteiger", "ph_method": "dimorphite-dl", "ph": 7.4}}
CONTENT = {"valid": VALID, "unknown": UNKNOWN}


def write(job_dir: Path, variant: str) -> Path:
    job_dir.mkdir(parents=True, exist_ok=True)
    target = job_dir / "workflow_results.json"
    if variant in CONTENT:
        target.write_text(json.dumps(CONTENT[variant]), encoding="utf-8")
    elif variant == "corrupt":
        target.write_text(CORRUPT, encoding="utf-8")
    return job_dir


# ---------------------------------------------------------------------------
# 1. The orchestrator's merge
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("variant", VARIANTS)
def test_orchestrator_a_new_run_merges_into_a_readable_file_and_overwrites_a_missing_or_corrupt_one(tmp_path, variant):
    from common.tool_fake import FakeToolServices

    write(tmp_path / JOB, variant)
    orchestrator = harness.orchestrator(tmp_path, FakeToolServices(world_handlers()), on_message=lambda _m: None)
    results = orchestrator.execute_workflow({"services": ["get_input_files"], "parameters": dict(PARAMETERS)}, job_id=JOB)
    on_disk = json.loads((tmp_path / JOB / "workflow_results.json").read_text(encoding="utf-8"))

    assert results["status"] == "completed"
    assert on_disk == json.loads(json.dumps(results))
    assert sorted(on_disk) == ["errors", "job_id", "job_name", "results", "services_executed", "status"]
    assert on_disk["results"]["get_input_files"]["protein_path"].endswith("downloads/1HSG.pdb")
    if variant in READABLE:
        assert on_disk["services_executed"] == STEPS
        assert sorted(on_disk["results"]) == sorted(STEPS)
        assert on_disk["results"]["dock"] == VALID["results"]["dock"]
        assert on_disk["job_name"] == "pinned run"
    else:
        assert on_disk["services_executed"] == ["get_input_files"]
        assert sorted(on_disk["results"]) == ["get_input_files"]
        assert not on_disk["job_name"]


# ---------------------------------------------------------------------------
# 2. Load
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("variant", VARIANTS)
def test_sessions_load_workflow_results_is_the_file_or_none(tmp_path, variant):
    from ui.core.sessions import load_workflow_results

    write(tmp_path / JOB, variant)

    assert load_workflow_results(tmp_path, JOB) == CONTENT.get(variant)


# ---------------------------------------------------------------------------
# 3. The comparator
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("variant", VARIANTS)
def test_comparator_affinities_raise_for_a_missing_or_corrupt_file(tmp_path, variant):
    from common.file_io import CorruptJsonError, JsonFileError
    from services.llm_orchestrator.job_comparator import load_job_affinities

    job = write(tmp_path / JOB, variant)
    if variant in READABLE:
        assert load_job_affinities(str(job)) == {"MK1": -9.1, "XK2": -7.5}
    elif variant == "missing":
        with pytest.raises(FileNotFoundError, match="No results found in"):
            load_job_affinities(str(job))
    else:
        with pytest.raises(CorruptJsonError) as raised:
            load_job_affinities(str(job))
        assert isinstance(raised.value, JsonFileError) and isinstance(raised.value, ValueError)
        assert "workflow_results.json" in str(raised.value)


@pytest.mark.parametrize("variant", VARIANTS)
def test_comparator_preparation_of_job_is_none_for_a_missing_or_corrupt_file(tmp_path, variant):
    from services.llm_orchestrator.job_comparator import preparation_of_job

    job = write(tmp_path / JOB, variant)

    assert preparation_of_job(job) == (PREPARATION if variant in READABLE else None)


@pytest.mark.parametrize("variant", VARIANTS)
def test_comparator_leaves_an_unreadable_job_out_with_a_warning_and_refuses_when_none_is_readable(tmp_path, variant):
    from services.llm_orchestrator.job_comparator import compare_jobs

    job = write(tmp_path / JOB, variant)
    other = write(tmp_path / "job_other", "valid")
    together = compare_jobs([str(job), str(other)])

    if variant in READABLE:
        assert together["jobs"] == ["pinned run (job_char14)", "pinned run (job_other)"]
        assert together["affinities"] == [[-9.1, -9.1], [-7.5, -7.5]]
        assert together["warnings"] == []
        assert compare_jobs([str(job)])["affinities"] == [[-9.1], [-7.5]]
    else:
        assert together["jobs"] == ["pinned run"]
        assert together["ligands"] == ["MK1", "XK2"]
        assert together["affinities"] == [[-9.1], [-7.5]]
        assert len(together["warnings"]) == 1
        assert together["warnings"][0].startswith(f"{job}: results could not be read, left out (")
        with pytest.raises(ValueError, match="No readable results in any of"):
            compare_jobs([str(job)])


# ---------------------------------------------------------------------------
# 4. The Sessions listing and renaming
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("variant", VARIANTS)
def test_listing_shows_a_readable_file_as_completed_and_a_corrupt_one_as_a_damaged_failed_session(tmp_path, variant):
    from ui.job_history import list_completed_and_failed_jobs

    job = write(tmp_path / JOB, variant)
    completed, failed = list_completed_and_failed_jobs(str(tmp_path))

    if variant in READABLE:
        assert completed == [{"job_id": JOB, "job_dir": str(job), "job_name": "pinned run",
                              "protein_id": "1HSG", "ligand_count": 2}]
        assert failed == []
    elif variant == "missing":
        assert (completed, failed) == ([], [])
    else:
        assert completed == []
        assert len(failed) == 1
        entry = failed[0]
        assert {k: entry[k] for k in ("job_id", "job_dir", "job_name", "protein_id", "damaged")} == {
            "job_id": JOB, "job_dir": str(job), "job_name": "", "protein_id": "?", "damaged": True}
        assert entry["first_error"].startswith("Results file is damaged: is not valid JSON")


@pytest.mark.parametrize("variant", VARIANTS)
def test_rename_rewrites_a_readable_file_keeping_its_keys_and_leaves_a_corrupt_one_alone(tmp_path, variant):
    from common.file_io import CorruptJsonError
    from ui.job_history import rename_job

    job = write(tmp_path / JOB, variant)
    results_file = job / "workflow_results.json"
    if variant in READABLE:
        rename_job(str(job), "  renamed  ")
        assert json.loads(results_file.read_text(encoding="utf-8")) == {**CONTENT[variant], "job_name": "renamed"}
    elif variant == "missing":
        with pytest.raises(FileNotFoundError, match="No results file in"):
            rename_job(str(job), "renamed")
        assert not results_file.exists()
    else:
        with pytest.raises(CorruptJsonError):
            rename_job(str(job), "renamed")
        assert results_file.read_text(encoding="utf-8") == CORRUPT


# ---------------------------------------------------------------------------
# 5. The save gate and the saved-bundle writer
# ---------------------------------------------------------------------------

def _completed_run(job: Path):
    from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager

    state_manager = WorkflowStateManager(job)
    state_manager.save_parameters_checkpoint(dict(PARAMETERS), source="initial_parse")
    state_manager.end_run(state_manager.begin_run(list(STEPS)), "completed", list(STEPS), {"receptor": 2, "ligand": 2})
    return state_manager


@pytest.mark.parametrize("variant", VARIANTS + ("failed",))
def test_save_gate_lets_a_completed_file_through_and_refuses_a_missing_corrupt_or_failed_one(tmp_path, variant):
    from services.llm_orchestrator.interactive_session import (
        InteractiveSession,
        SaveBlock,
        SaveBlockCode,
        save_block,
        save_session_results,
    )

    job = tmp_path / JOB
    state_manager = _completed_run(job)
    if variant == "failed":
        (job / "workflow_results.json").write_text(json.dumps({**VALID, "status": "failed"}), encoding="utf-8")
    else:
        write(job, variant)
    session = InteractiveSession()
    session.activate(JOB, state_manager)
    saved = save_session_results(state_manager, "b1", "docking", recheck=True)

    if variant in READABLE:
        assert save_block(session) is None
        assert saved["success"] is True and saved["error"] is None
    else:
        status = "failed" if variant == "failed" else None
        assert save_block(session) == SaveBlock(SaveBlockCode.LAST_RUN_NOT_COMPLETED, status=status)
        assert saved["success"] is False
        assert saved["error"] == "the session's parameters or results changed while the save was waiting; try again."


@pytest.mark.parametrize("variant", VARIANTS)
def test_bundle_copies_only_docked_and_converted_ligands_of_a_readable_file_and_everything_otherwise(tmp_path, variant):
    from services.llm_orchestrator.interactive_session import save_results_bundle

    job = write(tmp_path / JOB, variant)
    for folder, names in (("docking_results", ("MK1_out.pdbqt", "XK2_out.pdbqt", "ZZ9_out.pdbqt",
                                               "MK1_moldina_output.log", "ZZ9_moldina_output.log")),
                          ("visualization", ("MK1_poses.sdf", "XK2_poses.sdf"))):
        (job / folder).mkdir()
        for name in names:
            (job / folder / name).write_text("x", encoding="utf-8")

    saved = save_results_bundle(job, "b1", "all", 3, {"center": [1, 2, 3], "box_size": [20, 20, 20]})
    bundle = job / "saved_results" / "b1"
    files = sorted(p.relative_to(bundle).as_posix() for p in bundle.rglob("*") if p.is_file())
    metadata = json.loads((bundle / "metadata.json").read_text(encoding="utf-8"))

    assert saved["success"] is True
    if variant in READABLE:
        assert files == ["docking_box.json", "docking_results/MK1_moldina_output.log", "docking_results/MK1_out.pdbqt",
                         "docking_results/XK2_out.pdbqt", "metadata.json", "visualization/MK1_poses.sdf"]
        assert metadata["preparation_version"] == 2 and metadata["preparation"] == PREPARATION
    else:
        assert files == ["docking_box.json", "docking_results/MK1_moldina_output.log", "docking_results/MK1_out.pdbqt",
                         "docking_results/XK2_out.pdbqt", "docking_results/ZZ9_moldina_output.log",
                         "docking_results/ZZ9_out.pdbqt", "metadata.json", "visualization/MK1_poses.sdf",
                         "visualization/XK2_poses.sdf"]
        assert metadata["preparation_version"] is None and metadata["preparation"] is None


# ---------------------------------------------------------------------------
# 6. The CLI, after a run that started and raised
# ---------------------------------------------------------------------------

class _RunThatRaises:
    """An orchestrator whose run writes the variant's results file and then raises."""

    def __init__(self, root: Path, variant: str):
        self.output_base = Path(root)
        self.variant = variant
        self.runs = 0

    def execute_workflow(self, workflow, job_id=None, state_manager=None, **_kwargs):
        self.runs += 1
        write(Path(state_manager.job_dir), self.variant)
        raise RuntimeError("stand-in run failed after writing its results")


@pytest.mark.parametrize("variant", VARIANTS)
def test_cli_rereads_the_results_after_a_failed_run_and_falls_back_to_an_empty_failed_result(tmp_path, variant, monkeypatch, capsys):
    import nlp_orchestrator
    from services.llm_orchestrator.interactive_session import InteractiveSession
    from services.llm_orchestrator.llm_fake import FakeLLMClient
    from services.llm_orchestrator.workflow_parser import WorkflowParser

    monkeypatch.setattr("builtins.input", lambda *_args: "y")
    reply = json.dumps({"services": list(STEPS), "parameters": dict(PARAMETERS)})
    session = InteractiveSession()
    orchestrator = _RunThatRaises(tmp_path, variant)

    code = nlp_orchestrator.process_workflow("dock MK1 into 1HSG at 1 2 3 with a box of 20 20 20",
                                             FakeLLMClient([reply]), orchestrator, WorkflowParser(), session=session)
    capsys.readouterr()

    assert code == 1 and orchestrator.runs == 1 and session.has_active_job()
    assert session.last_results == CONTENT.get(variant, {"status": "failed", "services_executed": [], "results": {}})


# ---------------------------------------------------------------------------
# 7. The benchmark script
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("variant", VARIANTS)
def test_benchmark_load_job_files_exits_for_a_missing_file_and_raises_a_value_error_for_a_corrupt_one(tmp_path, variant, monkeypatch):
    import benchmark_docking

    monkeypatch.setattr(benchmark_docking, "OUTPUT_BASE_HOST", tmp_path)
    write(tmp_path / JOB, variant)

    if variant in READABLE:
        assert benchmark_docking.load_job_files(JOB, None) == (f"{VOLUME}/prepared/1HSG.pdbqt", [f"{VOLUME}/prepared/MK1.pdbqt"])
    elif variant == "missing":
        with pytest.raises(SystemExit, match="No workflow_results.json found for job 'job_char14'"):
            benchmark_docking.load_job_files(JOB, None)
    else:
        with pytest.raises(ValueError):
            benchmark_docking.load_job_files(JOB, None)
