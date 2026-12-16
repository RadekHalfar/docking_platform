"""Stage 15's real-data example, as a check: a real 6LU7 Workflow with eight ligands in a
throwaway stack: a full run, then a Redock after a Docking box change, and the Job folder still
validates against `job-folder`'s schemas (Stage 14's validator) with both runs' results present.

Docking is stochastic, so affinities are not compared; the merge semantics are compared exactly
offline (`tests/characterization/15`). The run uses Vina with exhaustiveness 1 to keep it short.

Opt-in: a throwaway stack (never the owner's), and the download reaches RCSB, so these checks
carry both the `docker` and the `integration` marker:

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/15/test_stage15_real_data.py -m "docker or integration" -p no:cacheprovider
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "acceptance" / "14"))
from stage14_support import def_for_job_file, json_files, load, problems  # noqa: E402

from tests import harness  # noqa: E402

pytestmark = [pytest.mark.docker, pytest.mark.integration, pytest.mark.acceptance]

STEPS = ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"]
REDOCK = ["dock", "visualize"]
LIGANDS = ["ATP", "ADP", "AMP", "GTP", "SAH", "NAD", "MK1", "BEN"]
#: The 6LU7 main-protease pocket around the N3 inhibitor (approximate; the check does not judge poses).
CENTER = [-10.7, 12.4, 68.8]
PARAMETERS = {"protein_id": "6LU7", "ligand_ids": LIGANDS, "center": CENTER, "box_size": [22.0, 22.0, 22.0],
              "docking_algorithm": "vina", "exhaustiveness": 1, "parallel": True, "max_workers": 4}
#: The Redock: the box moved by about 1 Å, so `compute_rerun_steps({"center"})` plans dock + visualize.
MOVED = {**PARAMETERS, "center": [-10.0, 12.0, 68.0]}


@pytest.fixture(scope="module")
def real_job(throwaway_stack, tmp_path_factory):
    root = tmp_path_factory.mktemp("s15_real")
    job = harness.real_workflow_runs(throwaway_stack, root, [
        {"services": STEPS, "parameters": PARAMETERS},
        {"services": REDOCK, "parameters": MOVED},
    ])
    returned = json.loads((root / "real_workflow_runs.json").read_text(encoding="utf-8"))
    return job, returned


def test_the_redock_plan_is_what_the_planner_gives_for_a_box_change():
    from services.llm_orchestrator.rerun_planner import compute_rerun_steps

    assert compute_rerun_steps({"center"}, original_services=STEPS) == REDOCK


def test_both_runs_completed_and_the_redock_is_merged_into_the_first(real_job):
    job, (first, redock) = real_job

    assert first["status"] == "completed", first.get("errors")
    assert redock["status"] == "completed", redock.get("errors")
    assert len(first["results"]["get_input_files"]["ligand_paths"]) == len(LIGANDS)
    on_disk = load(job / "workflow_results.json")
    assert on_disk["status"] == "completed"
    assert on_disk["services_executed"] == STEPS
    assert set(on_disk["results"]) == set(STEPS)


def test_each_step_result_on_disk_comes_from_the_run_that_last_ran_it(real_job):
    """"with both runs' results present": the inputs and preparations of the first run, the dock
    and the Poses of the Redock."""
    job, (first, redock) = real_job
    on_disk = load(job / "workflow_results.json")

    for step in ("get_input_files", "prepare_ligands", "prepare_protein"):
        assert on_disk["results"][step] == first["results"][step], step
    assert on_disk["results"]["dock"]["run_id"] == redock["results"]["dock"]["run_id"]
    assert on_disk["results"]["dock"]["run_id"] != first["results"]["dock"]["run_id"]
    assert on_disk["results"]["visualize"] == redock["results"]["visualize"]
    pointer = load(job / "docking_results" / "current_docking_run.json")
    assert pointer["run_id"] == redock["results"]["dock"]["run_id"]
    for result in (first, redock):
        assert (job / "docking_results" / f"center_{result['results']['dock']['run_id']}.txt").is_file()


def test_the_run_record_holds_both_runs_with_their_own_steps(real_job):
    job, _ = real_job
    record = load(job / "run_record.json")

    assert [(r["status"], r["services"], r["services_executed"]) for r in record["runs"]] == [
        ("completed", STEPS, STEPS), ("completed", REDOCK, REDOCK)]


def test_every_json_file_of_the_job_folder_still_validates_against_the_job_folder_contract(real_job):
    """Real-data example: "the job folder still validates against `job-folder.md` (Stage 14's
    validator)"."""
    job, _ = real_job
    files = list(json_files(job))
    names = {relative for relative, _ in files}

    assert {"workflow_manifest.json", "workflow_results.json", "run_record.json",
            "docking_results/current_docking_run.json"} <= names, sorted(names)
    unnamed = [relative for relative in names if def_for_job_file(relative) is None]
    assert not unnamed, f"JSON files no job-folder definition describes: {unnamed}"
    for relative, path in files:
        found = problems("job-folder", def_for_job_file(relative), load(path))
        assert not found, (relative, found)
