"""Stage 14's real-data example, as a check: a real Workflow in a throwaway stack (1HSG with MK1,
prepared and docked) — every JSON file in its Job folder validates against `job-folder`'s
schemas unchanged, and a saved bundle from it validates against `saved-bundle`'s. (Each Tool's
real reply against its own contract is `tests/contract/14/test_14_producers_live.py`.)

Opt-in: a throwaway stack (never the owner's), and the download reaches RCSB, so these checks
carry both the `docker` and the `integration` marker:

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/14/test_stage14_real_data.py -m "docker or integration" -p no:cacheprovider
"""

from __future__ import annotations

import pytest
from stage14_support import BUNDLE_FILES, STEPS, def_for_job_file, json_files, load, problems

from tests import harness

pytestmark = [pytest.mark.docker, pytest.mark.integration, pytest.mark.acceptance]


@pytest.fixture(scope="module")
def real_job(throwaway_stack, tmp_path_factory):
    return harness.real_workflow(throwaway_stack, tmp_path_factory.mktemp("s14_real"))


def test_the_real_workflow_completed(real_job):
    results = load(real_job / "workflow_results.json")

    assert results["status"] == "completed", results.get("errors")
    assert results["services_executed"] == STEPS


def test_every_json_file_of_the_real_job_folder_validates_against_the_job_folder_contract(real_job):
    """Real-data example: "every JSON file in its job folder validates against `job-folder.md`'s
    schemas unchanged" — each file is named by a definition, and is valid against it."""
    files = list(json_files(real_job))
    names = {relative for relative, _ in files}

    assert {"workflow_manifest.json", "workflow_results.json", "run_record.json",
            "docking_results/current_docking_run.json"} <= names, sorted(names)
    unnamed = [relative for relative in names if def_for_job_file(relative) is None]
    assert not unnamed, f"JSON files no job-folder definition describes: {unnamed}"
    for relative, path in files:
        found = problems("job-folder", def_for_job_file(relative), load(path))
        assert not found, (relative, found)


def test_a_bundle_saved_from_the_real_job_validates_against_the_saved_bundle_contract(real_job):
    """Real-data example: "a saved bundle from it validates against `saved-bundle.md`'s"."""
    from services.llm_orchestrator.interactive_session import save_results_bundle
    from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager

    state_manager = WorkflowStateManager(real_job)
    saved = save_results_bundle(real_job, "s14_real", "all", state_manager.get_current_revision(),
                                state_manager.load_latest_parameters() or {})
    assert saved["success"], saved
    bundle = real_job / "saved_results" / "s14_real"

    for definition, (relative,) in BUNDLE_FILES.items():
        found = problems("saved-bundle", definition, load(bundle / relative))
        assert not found, (relative, found)
    assert list((bundle / "docking_results").glob("*_out.pdbqt")), "the bundle holds no docked pose"
    assert list((bundle / "visualization").glob("*_poses.sdf")), "the bundle holds no converted pose"
