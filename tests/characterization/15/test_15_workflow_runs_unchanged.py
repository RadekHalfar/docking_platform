"""Characterisation for Stage 15 (EC1): what one `execute_workflow` call does, pinned before the
step table replaces its body.

Pinned from the code before Stage 15 (2026-12-16, `orchestrator.py` of `48bb39a`) by running each
scenario through `FakeToolServices` (`harness.fake_tools`) with the replies of
`char15_support.World`, shaped like the v1 contract examples. Each scenario pins the
`workflow_results.json` content (`services_executed`, the `results` keys and which Tool call --
so which run -- each came from, `status`, `errors`), the checkpoints written, the run record's
`services_executed`, the messages sent to `on_message` and the Tool calls made, in order.

Odd behaviour pinned on purpose (a structural stage keeps it; changing it is its own work item):
- a run whose receptor preparation names no receptor keeps that Step's result in `results` but
  not in `services_executed`;
- a stopped dock keeps its partial result in `results` but not in `services_executed`, and writes
  no checkpoint for it;
- a Stop that lands before the dock Step still mints a docking run and points
  `current_docking_run.json` at it;
- a Rerun that stops or fails part-way drops the earlier run's result of every Step it was asked
  to run and did not record a result for.

    python3 -m pytest tests/characterization/15 -p no:cacheprovider
"""

from __future__ import annotations

import json
import threading

import pytest
from char15_support import (
    BOX,
    JOB,
    NOT_FOUND,
    PARAMETERS,
    STEPS,
    TOOL_OF_STEP,
    World,
    checkpoint_state_keys,
    checkpoints,
    relative,
    run,
    runs,
    summary,
)

from tests import harness

pytestmark = pytest.mark.acceptance

SERVICE_OF_STEP = {
    "get_input_files": "rcsb_downloader",
    "prepare_ligands": "ligand_preparer",
    "prepare_protein": "protein_preparer",
    "dock": "moldina_runner",
    "visualize": "ligand_preparer",
}
CALLS = [(SERVICE_OF_STEP[step], TOOL_OF_STEP[step]) for step in STEPS]

HEADER = {
    "get_input_files": "\n\U0001f4e5 STEP 1: Getting input files...",
    "prepare_ligands": "\n\U0001f9ea STEP 2: Preparing ligands...",
    "prepare_protein": "\n\U0001f9ec STEP 3: Preparing protein...",
    "dock": "\n⛛️  STEP 4: Running molecular docking...",
    "visualize": "\n\U0001f3a8 STEP 5: Generating visualization...",
}
DONE = {
    "get_input_files": "   ✅ Got protein (RCSB download) and 2 ligand(s) (RCSB download)",
    "prepare_ligands": "   ✅ Prepared 2 ligand(s)",
    "prepare_protein": "   ✅ Protein prepared",
    "dock": "   ✅ Docking completed: 2 successful",
    "visualize": "   ✅ Visualization prepared: 2 ligand(s)",
}
COMPLETED = "\n✅ WORKFLOW COMPLETED SUCCESSFULLY\n"
WITH_WARNINGS = "\n⚠️ WORKFLOW COMPLETED WITH WARNINGS\n"
CANCELLED = "\n⏹ WORKFLOW CANCELLED (stopped before the next step)\n"
CANCEL_ERROR = "Workflow cancelled by user request"

ORIGIN = {
    "get_input_files": "download_structures#1",
    "prepare_ligands": "prepare_ligands#1",
    "prepare_protein": "prepare_proteins#1",
    "dock": "run_docking#1",
    "visualize": "convert_docked_poses#1",
}
#: The run state each Step's checkpoint holds (keys), after a run of every Step.
STATE_KEYS = {
    "get_input_files": ["ligand_files", "protein_file"],
    "prepare_ligands": ["ligand_files", "prepared_ligands", "protein_file"],
    "prepare_protein": ["ligand_files", "prepared_ligands", "prepared_protein", "prepared_protein_pdb", "protein_file"],
    "dock": ["docking_results", "ligand_files", "prepared_ligands", "prepared_protein", "prepared_protein_pdb",
             "protein_file"],
    "visualize": ["docking_results", "ligand_files", "prepared_ligands", "prepared_protein", "prepared_protein_pdb",
                  "protein_file"],
}
FIRST_RUN_CHECKPOINTS = [(1, "parameters_update", None)] + [
    (n, "state_update", step) for n, step in enumerate(STEPS, 2)]
NEW_CENTER = [4.0, 5.0, 6.0]


def _pointer(root):
    return root / JOB / "docking_results" / "current_docking_run.json"


def _assert_file_is_the_returned_results(outcome):
    assert outcome.on_disk == json.loads(json.dumps(outcome.returned))


# ---------------------------------------------------------------------------
# A full run
# ---------------------------------------------------------------------------

def test_a_full_run_executes_the_five_steps_once_each_and_records_them(tmp_path):
    outcome = run(tmp_path, World())

    _assert_file_is_the_returned_results(outcome)
    assert summary(outcome.on_disk) == {
        "status": "completed", "services_executed": STEPS, "origins": ORIGIN, "errors": []}
    assert outcome.on_disk["job_id"] == JOB and outcome.on_disk["job_name"] == ""
    assert outcome.calls == CALLS
    assert outcome.messages == [line for step in STEPS for line in (HEADER[step], DONE[step])] + [COMPLETED]
    assert checkpoints(outcome.state_manager) == FIRST_RUN_CHECKPOINTS
    assert checkpoint_state_keys(outcome.state_manager) == STATE_KEYS
    assert runs(outcome.state_manager) == [("completed", STEPS, STEPS)]


def test_a_full_run_sends_each_step_the_previous_steps_outputs(tmp_path):
    outcome = run(tmp_path, World())

    sent = {call.tool: relative(tmp_path, dict(call.arguments)) for call in outcome.tools.calls}
    job = f"<root>/{JOB}"
    assert sent["prepare_ligands"]["ligand_paths"] == [f"{job}/downloads/MK1.sdf", f"{job}/downloads/ATP.sdf"]
    assert sent["prepare_proteins"]["protein_paths"] == [f"{job}/downloads/1HSG.pdb"]
    assert sent["run_docking"]["receptor_path"] == f"{job}/prepared/receptor/1HSG.pdbqt"
    assert sent["run_docking"]["ligand_paths"] == [f"{job}/prepared/MK1.pdbqt", f"{job}/prepared/ATP.pdbqt"]
    assert [p["ligand_id"] for p in sent["convert_docked_poses"]["pose_results"]] == ["MK1", "ATP"]
    assert relative(tmp_path, outcome.on_disk["results"]["visualize"]["receptor_pdb"]) == \
        f"{job}/prepared/receptor/1HSG_prepared.pdb"


# ---------------------------------------------------------------------------
# A Stop before each of the five Steps
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("stopped_before", range(len(STEPS)), ids=[f"before_{s}" for s in STEPS])
def test_a_stop_before_a_step_ends_the_run_cancelled_after_the_steps_before_it(tmp_path, stopped_before):
    """The Stop is requested while the previous Step's Tool call is in flight (before the first
    Step: before the run starts); that Step finishes, and no later Step starts."""
    stop, world = threading.Event(), World()
    if stopped_before == 0:
        stop.set()
    else:
        world.before[TOOL_OF_STEP[STEPS[stopped_before - 1]]] = stop.set
    ran = STEPS[:stopped_before]

    outcome = run(tmp_path, world, cancel_event=stop)

    _assert_file_is_the_returned_results(outcome)
    assert summary(outcome.on_disk) == {
        "status": "cancelled", "services_executed": ran, "origins": {s: ORIGIN[s] for s in ran},
        "errors": [CANCEL_ERROR]}
    assert outcome.calls == CALLS[:stopped_before]
    assert outcome.messages == [line for step in ran for line in (HEADER[step], DONE[step])] + [CANCELLED]
    assert checkpoints(outcome.state_manager) == FIRST_RUN_CHECKPOINTS[:1 + stopped_before]
    assert checkpoint_state_keys(outcome.state_manager) == {s: STATE_KEYS[s] for s in ran}
    assert runs(outcome.state_manager) == [("cancelled", STEPS, ran)]


@pytest.mark.parametrize("stopped_before", range(len(STEPS)), ids=[f"before_{s}" for s in STEPS])
def test_a_stop_from_the_prepare_protein_step_on_still_points_the_docking_folder_at_a_new_run(
        tmp_path, stopped_before):
    """Odd, pinned: the docking run is minted and `current_docking_run.json` written before the
    dock Step's own Stop check, so a Stop that lands during protein preparation leaves a pointer
    to a docking run that never started."""
    stop, world = threading.Event(), World()
    if stopped_before == 0:
        stop.set()
    else:
        world.before[TOOL_OF_STEP[STEPS[stopped_before - 1]]] = stop.set

    run(tmp_path, world, cancel_event=stop)

    assert _pointer(tmp_path).is_file() is (stopped_before >= STEPS.index("dock"))


# ---------------------------------------------------------------------------
# A stopped dock
# ---------------------------------------------------------------------------

def test_a_stopped_dock_keeps_its_partial_result_but_not_as_executed_and_skips_visualize(tmp_path):
    outcome = run(tmp_path, World(stop_dock=True))

    _assert_file_is_the_returned_results(outcome)
    assert summary(outcome.on_disk) == {
        "status": "cancelled", "services_executed": STEPS[:3],
        "origins": {s: ORIGIN[s] for s in STEPS[:4]}, "errors": [CANCEL_ERROR]}
    assert outcome.on_disk["results"]["dock"]["stopped"] is True
    assert outcome.calls == CALLS[:4]
    assert outcome.messages == [line for step in STEPS[:3] for line in (HEADER[step], DONE[step])] + [
        HEADER["dock"], "   ⏹ Docking stopped: 1 docked, 1 not docked", CANCELLED]
    assert checkpoints(outcome.state_manager) == FIRST_RUN_CHECKPOINTS[:4]
    assert runs(outcome.state_manager) == [("cancelled", STEPS, STEPS[:3])]


# ---------------------------------------------------------------------------
# A missing receptor
# ---------------------------------------------------------------------------

def test_a_receptor_preparation_that_names_no_receptor_fails_the_run_with_its_reason(tmp_path):
    """Odd, pinned: the protein Step's result is kept in `results` but the Step is not executed."""
    outcome = run(tmp_path, World(no_receptor=True))

    _assert_file_is_the_returned_results(outcome)
    assert summary(outcome.on_disk) == {
        "status": "failed", "services_executed": STEPS[:2],
        "origins": {s: ORIGIN[s] for s in STEPS[:3]},
        "errors": ["Protein preparation returned no prepared receptor: "
                   "pdb2pqr failed: no protein residues left after cleaning"]}
    assert outcome.calls == CALLS[:3]
    assert outcome.messages == [line for step in STEPS[:2] for line in (HEADER[step], DONE[step])] + [
        HEADER["prepare_protein"]]
    assert checkpoints(outcome.state_manager) == FIRST_RUN_CHECKPOINTS[:3]
    assert runs(outcome.state_manager) == [("failed", STEPS, STEPS[:2])]


def test_a_download_that_returns_no_protein_fails_the_run_before_any_step_is_executed(tmp_path):
    outcome = run(tmp_path, World(no_protein=True))

    _assert_file_is_the_returned_results(outcome)
    assert summary(outcome.on_disk) == {
        "status": "failed", "services_executed": [], "origins": {},
        "errors": ["The download returned no protein for protein_id '1HSG'; "
                   "check the PDB ID or give protein_file instead"]}
    assert outcome.calls == CALLS[:1]
    assert outcome.messages == [HEADER["get_input_files"]]
    assert checkpoints(outcome.state_manager) == FIRST_RUN_CHECKPOINTS[:1]
    assert runs(outcome.state_manager) == [("failed", STEPS, [])]


# ---------------------------------------------------------------------------
# Mixed local and RCSB inputs, with Skipped ligands
# ---------------------------------------------------------------------------

def _mixed_inputs(root):
    folder = root / "inputs"
    folder.mkdir()
    (folder / "MK1.sdf").write_text("local MK1\n", encoding="utf-8")
    (folder / "lig7.sdf").write_text("local lig7\n", encoding="utf-8")
    return {"protein_id": "1HSG", "ligand_ids": ["MK1", "00Z"],
            "ligand_files": [(folder / "MK1.sdf").as_posix(), (folder / "lig7.sdf").as_posix()], **BOX}


def test_mixed_local_and_rcsb_inputs_with_a_skipped_ligand_complete_with_warnings(tmp_path):
    outcome = run(tmp_path, World(skipped=["00Z"]), parameters=_mixed_inputs(tmp_path))

    _assert_file_is_the_returned_results(outcome)
    assert summary(outcome.on_disk) == {
        "status": "completed", "services_executed": STEPS, "origins": ORIGIN, "errors": []}
    assert outcome.calls == CALLS
    assert outcome.messages == [
        HEADER["get_input_files"],
        "   ⚠️ Got protein (RCSB download) and 3 ligand(s) (local files + RCSB download) (partial):",
        f"      - 00Z: {NOT_FOUND.format(id='00Z')} -- not docked",
        "      - <root>/inputs/MK1.sdf is docked as MK1__2: another input already uses the name MK1",
        HEADER["prepare_ligands"], "   ✅ Prepared 3 ligand(s)",
        HEADER["prepare_protein"], DONE["prepare_protein"],
        HEADER["dock"], "   ✅ Docking completed: 3 successful",
        HEADER["visualize"], "   ✅ Visualization prepared: 3 ligand(s)",
        WITH_WARNINGS,
    ]
    assert checkpoints(outcome.state_manager) == FIRST_RUN_CHECKPOINTS
    assert runs(outcome.state_manager) == [("completed", STEPS, STEPS)]


def test_mixed_inputs_record_the_download_the_local_copies_and_the_renames(tmp_path):
    outcome = run(tmp_path, World(skipped=["00Z"]), parameters=_mixed_inputs(tmp_path))

    step = relative(tmp_path, outcome.on_disk["results"]["get_input_files"])
    job = f"<root>/{JOB}"
    assert step["status"] == "partial"
    assert step["protein_path"] == f"{job}/downloads/1HSG.pdb"
    assert step["ligand_paths"] == [f"{job}/downloads/MK1.sdf", f"{job}/local/ligands/MK1__2.sdf",
                                    f"{job}/local/ligands/lig7.sdf"]
    assert step["input_renames"] == [{"source": "<root>/inputs/MK1.sdf", "ligand_id": "MK1__2", "renamed_from": "MK1"}]
    assert step["failed_ligands"] == [{"ligand_id": "00Z", "error": NOT_FOUND.format(id="00Z")}]
    (download,) = [dict(c.arguments) for c in outcome.tools.calls if c.tool == "download_structures"]
    assert download["ligand_ids"] == ["MK1", "00Z"]
    assert (tmp_path / JOB / "local" / "ligands" / "MK1__2.sdf").read_text(encoding="utf-8") == "local MK1\n"
    assert (tmp_path / JOB / "local" / "ligands" / "lig7.sdf").read_text(encoding="utf-8") == "local lig7\n"


def test_a_run_whose_every_rcsb_ligand_is_skipped_fails_naming_each_one(tmp_path):
    """The RCSB-skip message (EC5: built from `interpret_step` after the stage, reading the same)."""
    outcome = run(tmp_path, World(skipped=["00Z", "11Y"]),
                  parameters={"protein_id": "1HSG", "ligand_ids": ["00Z", "11Y"], **BOX})

    _assert_file_is_the_returned_results(outcome)
    assert summary(outcome.on_disk) == {
        "status": "failed", "services_executed": [], "origins": {},
        "errors": ["No ligand could be downloaded from RCSB: "
                   f"00Z: {NOT_FOUND.format(id='00Z')}; 11Y: {NOT_FOUND.format(id='11Y')}"]}
    assert outcome.calls == CALLS[:1]
    assert outcome.messages == [HEADER["get_input_files"]]
    assert runs(outcome.state_manager) == [("failed", STEPS, [])]


# ---------------------------------------------------------------------------
# A Redock merged into the first run's results
# ---------------------------------------------------------------------------

def _first_run_then_new_center(root, world):
    first = run(root, world)
    assert first.returned["status"] == "completed", first.returned["errors"]
    first.state_manager.save_parameters_checkpoint({**PARAMETERS, "center": NEW_CENTER}, source="rerun")
    return first.state_manager


def test_a_redock_is_merged_into_the_first_runs_results(tmp_path):
    world = World()
    state_manager = _first_run_then_new_center(tmp_path, world)

    outcome = run(tmp_path, world, services=["dock", "visualize"], state_manager=state_manager)

    _assert_file_is_the_returned_results(outcome)
    assert summary(outcome.on_disk) == {
        "status": "completed", "services_executed": STEPS,
        "origins": {**ORIGIN, "dock": "run_docking#2", "visualize": "convert_docked_poses#2"}, "errors": []}
    assert outcome.calls == CALLS[3:]
    assert outcome.messages == [HEADER["dock"], DONE["dock"], HEADER["visualize"], DONE["visualize"], COMPLETED]
    assert checkpoints(state_manager) == FIRST_RUN_CHECKPOINTS + [
        (7, "parameters_update", None), (8, "state_update", "dock"), (9, "state_update", "visualize")]
    assert runs(state_manager) == [("completed", STEPS, STEPS), ("completed", ["dock", "visualize"], ["dock", "visualize"])]
    assert state_manager.list_runs()[1]["parameters_revisions"] == [7]


def test_a_redock_docks_with_the_reloaded_parameters_and_the_first_runs_prepared_files(tmp_path):
    """The Step reloads the Parameters and the run state from the Job before it runs: the Redock
    is handed the first run's Parameters, but docks in the new box with the first run's files."""
    world = World()
    state_manager = _first_run_then_new_center(tmp_path, world)

    outcome = run(tmp_path, world, services=["dock", "visualize"], state_manager=state_manager)

    (dock,) = [relative(tmp_path, dict(c.arguments)) for c in outcome.tools.calls if c.tool == "run_docking"]
    job = f"<root>/{JOB}"
    assert dock["center"] == NEW_CENTER
    assert dock["receptor_path"] == f"{job}/prepared/receptor/1HSG.pdbqt"
    assert dock["ligand_paths"] == [f"{job}/prepared/MK1.pdbqt", f"{job}/prepared/ATP.pdbqt"]


def test_a_stopped_redock_keeps_its_partial_dock_and_drops_the_first_runs_dock_and_visualize(tmp_path):
    """Odd, pinned: the Steps the Redock was asked to run and did not finish are no longer
    executed; the stopped dock's own result replaces the first run's, and the first run's
    visualize is dropped."""
    world = World()
    state_manager = _first_run_then_new_center(tmp_path, world)
    world.stop_dock = True

    outcome = run(tmp_path, world, services=["dock", "visualize"], state_manager=state_manager)

    _assert_file_is_the_returned_results(outcome)
    assert summary(outcome.on_disk) == {
        "status": "cancelled", "services_executed": STEPS[:3],
        "origins": {**{s: ORIGIN[s] for s in STEPS[:3]}, "dock": "run_docking#2"}, "errors": [CANCEL_ERROR]}
    assert outcome.calls == CALLS[3:4]
    assert outcome.messages == [HEADER["dock"], "   ⏹ Docking stopped: 1 docked, 1 not docked", CANCELLED]
    assert checkpoints(state_manager) == FIRST_RUN_CHECKPOINTS + [(7, "parameters_update", None)]
    assert runs(state_manager) == [("completed", STEPS, STEPS), ("cancelled", ["dock", "visualize"], [])]


def test_a_failed_redock_drops_the_first_runs_dock_and_visualize(tmp_path):
    """Odd, pinned: a dock call that fails leaves no result of its own, so the merge keeps neither
    the first run's dock nor its visualize."""
    world = World()
    state_manager = _first_run_then_new_center(tmp_path, world)

    def refuse():
        raise harness.ToolRefusedError(service="moldina_runner", tool="run_docking", code=-32000,
                                       message="Tool execution failed: boom", http_status=200)

    world.before["run_docking"] = refuse

    outcome = run(tmp_path, world, services=["dock", "visualize"], state_manager=state_manager)

    _assert_file_is_the_returned_results(outcome)
    assert outcome.on_disk["status"] == "failed"
    assert outcome.on_disk["services_executed"] == STEPS[:3]
    assert sorted(outcome.on_disk["results"]) == sorted(STEPS[:3])
    assert len(outcome.on_disk["errors"]) == 1 and "boom" in outcome.on_disk["errors"][0]
    assert outcome.calls == CALLS[3:4]
    assert outcome.messages == [HEADER["dock"]]
    assert runs(state_manager) == [("completed", STEPS, STEPS), ("failed", ["dock", "visualize"], [])]


def test_a_run_without_a_state_manager_writes_results_but_no_checkpoint_or_record(tmp_path):
    """The box picker's preparation run: two Steps, no Revision history."""
    outcome = run(tmp_path, World(), services=["get_input_files", "prepare_protein"], state_manager=None)

    _assert_file_is_the_returned_results(outcome)
    assert summary(outcome.on_disk) == {
        "status": "completed", "services_executed": ["get_input_files", "prepare_protein"],
        "origins": {"get_input_files": ORIGIN["get_input_files"], "prepare_protein": ORIGIN["prepare_protein"]},
        "errors": []}
    assert outcome.calls == [CALLS[0], CALLS[2]]
    assert outcome.messages == [HEADER["get_input_files"], DONE["get_input_files"],
                                HEADER["prepare_protein"], DONE["prepare_protein"], COMPLETED]
    assert not (tmp_path / JOB / "run_record.json").exists()
    assert not (tmp_path / JOB / "checkpoints").exists()
