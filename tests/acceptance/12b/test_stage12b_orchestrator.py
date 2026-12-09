"""Stage 12b, the Workflow: EC1's "exactly one `run_docking` call", EC5 (a copy is prepared
once) and EC9 (a co-dock call is not cut off).

    python3 -m pytest tests/acceptance/12b/test_stage12b_orchestrator.py -p no:cacheprovider

The Tool services are faked (`stage12b_support.RecordingTools`), so these checks read the
requests the orchestrator sends and the Parameters it saves.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from stage12b_support import BOX, STEPS, run_workflow

from services.llm_orchestrator.orchestrator import docking_timeout_seconds

pytestmark = pytest.mark.acceptance

PROTEIN = {"protein_id": "6LU7"}
TWO_ATP = {**PROTEIN, "ligand_ids": ["ATP", "ATP"], "co_dock": True}


def _dock_request(tools):
    return tools.only("run_docking")


# ---------------------------------------------------------------------------
# EC1. One run_docking call, co_dock in it
# ---------------------------------------------------------------------------

def test_two_copies_make_one_run_docking_call_asking_to_co_dock(tmp_path):
    """EC1: "A run whose `ligand_ids` name one ligand twice with `co_dock` set makes exactly
    one `run_docking` call"; EC5: "the dock call still receives its path once per copy"."""
    results, tools = run_workflow(tmp_path, TWO_ATP)

    assert results["status"] == "completed", results.get("errors")
    assert tools.tools().count("run_docking") == 1
    request = _dock_request(tools)
    assert request["co_dock"] is True
    assert len(request["ligand_paths"]) == 2
    assert request["ligand_paths"][0] == request["ligand_paths"][1]
    assert Path(request["ligand_paths"][0]).name == "ATP.pdbqt"


def test_the_dock_step_records_the_assembly_entry_in_the_results_file(tmp_path):
    """EC1: the one entry reaches `workflow_results.json`, which every reader keys by
    `ligand_id`."""
    results, _tools = run_workflow(tmp_path, TWO_ATP)

    [entry] = results["results"]["dock"]["results"]
    assert entry["ligand_id"] == "complex_2xATP" and entry["affinity_scope"] == "assembly"
    saved = (tmp_path / "job_x" / "workflow_results.json")
    assert saved.exists() and "complex_2xATP" in saved.read_text(encoding="utf-8")


def test_a_screening_run_sends_no_co_dock_and_one_path_per_ligand(tmp_path):
    """EC3: "a run with distinct ligands and no `co_dock` docks one invocation per ligand ...
    exactly as before" -- the request carries `co_dock` false (or not at all)."""
    results, tools = run_workflow(tmp_path, {**PROTEIN, "ligand_ids": ["ATP", "HEM"]})

    assert results["status"] == "completed", results.get("errors")
    request = _dock_request(tools)
    assert request.get("co_dock", False) is False
    assert [Path(p).name for p in request["ligand_paths"]] == ["ATP.pdbqt", "HEM.pdbqt"]


def test_co_dock_travels_with_the_other_parameters(tmp_path):
    """Design: "`co_dock` is one more scalar Parameter" -- saved with the run, like
    `parallel`. The Workflow is driven as a front end drives it, with a
    `WorkflowStateManager` for the Job folder; without one no Parameters are saved."""
    from services.llm_orchestrator import WorkflowStateManager

    results, _tools = run_workflow(tmp_path, TWO_ATP, as_front_end=True)

    assert results["status"] == "completed", results.get("errors")
    parameters = WorkflowStateManager.open_existing(tmp_path / "job_x").load_latest_parameters()
    assert parameters["co_dock"] is True and parameters["ligand_ids"] == ["ATP", "ATP"]


# ---------------------------------------------------------------------------
# EC5. A copy is prepared once
# ---------------------------------------------------------------------------

def test_a_ligand_named_twice_is_downloaded_once_and_prepared_once(tmp_path):
    """EC5: "A ligand named twice is downloaded once and prepared once -- no "would overwrite
    the prepared ligand" refusal, no second preparation of the same file"."""
    results, tools = run_workflow(tmp_path, TWO_ATP)

    download = tools.only("download_structures")
    assert download["ligand_ids"] == ["ATP"], "each distinct ligand is asked for once"
    prepare = tools.only("prepare_ligands")
    assert [Path(p).name for p in prepare["ligand_paths"]] == ["ATP.sdf"]
    assert results["results"]["prepare_ligands"]["errors"] == []
    text = (tmp_path / "job_x" / "workflow_results.json").read_text(encoding="utf-8")
    assert "would overwrite" not in text


def test_a_copy_of_a_local_file_is_prepared_once_and_docked_twice(tmp_path):
    """EC5 for ligand files: the same file named twice is one preparation and two copies in
    the dock call."""
    ligand = tmp_path / "inputs" / "benzene.sdf"
    ligand.parent.mkdir(parents=True, exist_ok=True)
    ligand.write_text("benzene\n", encoding="utf-8")

    results, tools = run_workflow(
        tmp_path,
        {**PROTEIN, "ligand_files": [str(ligand), str(ligand)], "co_dock": True},
    )

    assert results["status"] == "completed", results.get("errors")
    assert len(tools.only("prepare_ligands")["ligand_paths"]) == 1
    assert len(_dock_request(tools)["ligand_paths"]) == 2


def test_two_copies_and_a_third_ligand_are_one_assembly(tmp_path):
    """Owner decision 2: "every ligand in that call goes into the one box, copies and distinct
    ligands alike, so "two ATP and one HEM" is one assembly of three"."""
    results, tools = run_workflow(
        tmp_path, {**PROTEIN, "ligand_ids": ["ATP", "ATP", "HEM"], "co_dock": True}
    )

    assert results["status"] == "completed", results.get("errors")
    assert tools.only("download_structures")["ligand_ids"] == ["ATP", "HEM"]
    request = _dock_request(tools)
    assert [Path(p).name for p in request["ligand_paths"]] == ["ATP.pdbqt", "ATP.pdbqt", "HEM.pdbqt"]
    assert request["co_dock"] is True


def test_the_visualize_step_converts_the_one_assembly_pose_file(tmp_path):
    """EC6: the poses of a co-docked run are one entry, named for the assembly."""
    results, tools = run_workflow(tmp_path, TWO_ATP)

    poses = tools.only("convert_docked_poses")["pose_results"]
    assert [entry["ligand_id"] for entry in poses] == ["complex_2xATP"]
    assert [e["ligand_id"] for e in results["results"]["visualize"]["converted"]] == ["complex_2xATP"]


# ---------------------------------------------------------------------------
# EC9. A co-dock call is not cut off
# ---------------------------------------------------------------------------

BUDGETS = [
    # ligands, algorithm, exhaustiveness, the budget EC9 states
    (1, "moldina", 8, 300),     # the floor
    (2, "moldina", 8, 480),     # 120 x 2^2
    (3, "moldina", 8, 1080),
    (4, "moldina", 8, 1920),    # the cap's largest PSO assembly
    (16, "moldina", 8, 30720),  # the largest the cap's bounds allow
    (1, "vina", 8, 300),        # 240 x 1^3, under the floor
    (2, "vina", 8, 1920),       # 240 x 2^3
    (3, "vina", 8, 6480),       # the refused three-copy Vina co-dock
    (2, "vina", 16, 3840),      # 480 x 2^3
    (2, "vina", 1, 960),        # per_ligand never below 120
]


@pytest.mark.parametrize("ligands, algorithm, exhaustiveness, expected", BUDGETS)
def test_the_one_estimate_function_scales_as_each_search_was_measured(
    ligands, algorithm, exhaustiveness, expected
):
    """EC9: ""`max(300, per_ligand × n²)` for the PSO default and `max(300, per_ligand × n³)`
    for Vina"", from `common/docking_budget.py::co_dock_seconds`."""
    from common.docking_budget import co_dock_seconds

    assert co_dock_seconds(ligands, algorithm, exhaustiveness) == expected


@pytest.mark.parametrize("ligands, algorithm, exhaustiveness, expected", BUDGETS)
@pytest.mark.parametrize("workers", [1, 2, 10])
def test_the_dock_timeout_is_that_estimate_whatever_parallel_asks_for(
    ligands, algorithm, exhaustiveness, expected, workers
):
    """EC9: "one invocation's budget with no parallelism credit" -- `docking_timeout_seconds`
    delegates to the same function, so client and server cannot disagree."""
    assert docking_timeout_seconds(
        ligands, workers, algorithm, exhaustiveness, co_dock=True
    ) == expected


@pytest.mark.parametrize("ligands, algorithm, exhaustiveness, measured", [
    (2, "moldina", 8, 7.0),      # the design's measured two-copy PSO run
    (4, "moldina", 8, 28.0),     # four copies
    (1, "vina", 8, 33.7),        # one ATP in Vina mode
    (2, "vina", 8, 1008.0),      # two copies in Vina mode
])
def test_every_measured_co_dock_run_sits_inside_its_budget(
    ligands, algorithm, exhaustiveness, measured
):
    """EC9: "the measured two-copy Vina run (1008 s) sits inside its budget (1920 s) ... and
    four PSO copies get 1920 s against a measured 28 s"."""
    budget = docking_timeout_seconds(ligands, 1, algorithm, exhaustiveness, co_dock=True)

    assert budget > measured, f"{ligands} {algorithm} copies: {measured} s needs more than {budget} s"


def test_todays_per_ligand_rule_would_have_cut_the_two_copy_vina_run_off():
    """EC9's reason for the change: "where today's per-ligand rule would cut it off at 480 s"."""
    assert docking_timeout_seconds(2, 1, "vina", 8) == 480
    assert docking_timeout_seconds(2, 1, "vina", 8, co_dock=True) == 1920


def test_the_dock_step_asks_for_the_co_dock_timeout(tmp_path):
    """EC9 through the step: what the step passes to `call_mcp_tool` is the co-dock budget,
    not the parallel one."""
    from stage12b_support import RecordingTools

    from services.llm_orchestrator import WorkflowOrchestrator

    timeouts = []
    tools = RecordingTools()

    def record(_url, tool, arguments, **kwargs):
        timeouts.append((tool, kwargs.get("timeout")))
        return tools(_url, tool, arguments, **kwargs)

    orchestrator = WorkflowOrchestrator(output_base=str(tmp_path), on_message=lambda _m: None)
    orchestrator.call_mcp_tool = record
    orchestrator.execute_workflow(
        {"services": list(STEPS),
         "parameters": {**BOX, **PROTEIN, "ligand_ids": ["ATP", "ATP", "ATP", "ATP"],
                        "co_dock": True, "parallel": True, "max_workers": 4}},
        job_id="job_x",
    )

    dock_timeout = next(timeout for tool, timeout in timeouts if tool == "run_docking")
    assert dock_timeout == docking_timeout_seconds(4, 1, "moldina", 8, co_dock=True) == 1920


def test_the_timeouts_basis_is_recorded():
    """EC9: "The measured growth is recorded in `docking_timeout_seconds`' docstring and in
    `docs/MOLDINA_DOCKING.md`" (the document's half is EC10's check)."""
    from common.docking_budget import co_dock_seconds

    documented = (docking_timeout_seconds.__doc__ or "") + (co_dock_seconds.__doc__ or "")
    lowered = documented.lower()

    assert "co_dock" in lowered or "co-dock" in lowered
    assert "1008" in documented, "the Vina two-copy measurement is the rule's basis"


def test_screening_timeouts_are_unchanged(tmp_path):
    """EC3: the timeout of a run that does not co-dock is what it was (characterisation
    pins the numbers)."""
    assert docking_timeout_seconds(1, 1, "moldina", 8) == 300
    assert docking_timeout_seconds(10, 1, "moldina", 8) == 1200
    assert docking_timeout_seconds(10, 5, "vina", 16) == 960
