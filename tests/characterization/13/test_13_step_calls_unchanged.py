"""Characterisation for Stage 13: the five Step calls' requests, and what the orchestrator's one
tool-call method records around a call (`job.log`, the MCP-demo blocks), stay as they were.

The expected values were taken from the code before Stage 13 (2026-12-11), by running
`WorkflowOrchestrator.execute_workflow` with its `call_mcp_tool` recording the URL, Tool,
arguments and timeout of each call. Stage 13 moves the call behind the `ToolServices` port, so
these checks read the same facts from `FakeToolServices.calls` (`ToolCall`: service, Tool,
arguments, timeout); the URL of each call becomes its service name. Paths are written relative to
the output root as `<root>`.

    python3 -m pytest tests/characterization/13 -p no:cacheprovider
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "acceptance" / "13"))
from stage13_support import world_handlers  # noqa: E402

from tests import harness  # noqa: E402

pytestmark = pytest.mark.acceptance

STEPS = ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"]
BOX = {"center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}


def _run(root: Path, parameters: dict, job_id: str = "job_char13"):
    from common.tool_fake import FakeToolServices

    tools = FakeToolServices(world_handlers())
    orchestrator = harness.orchestrator(root, tools)
    results = orchestrator.execute_workflow({"services": list(STEPS), "parameters": parameters}, job_id=job_id)
    assert results["status"] == "completed", results["errors"]
    prefix = root.resolve().as_posix()
    calls = [(c.service, c.tool, json.loads(json.dumps(dict(c.arguments)).replace(prefix, "<root>")), c.timeout)
             for c in tools.calls]
    return calls, results


def _without_per_run_values(calls):
    """Take the dock call's per-run values out of its arguments, asserting the shape of each.

    The orchestrator mints both a run id and a search seed per run (`common/docking_seed.new_seed`),
    so neither can be a literal in the dicts below, which pin every other argument. A seed is never
    a Parameter the user sets, and `--seed 0` is the binary's own "choose one", so a minted seed is
    a whole number of at least 1 -- asserted here rather than ignored.
    """
    for _service, tool, arguments, _timeout in calls:
        if tool == "run_docking":
            assert re.fullmatch(r"[0-9a-f]{12}", arguments.pop("run_id")), arguments
            assert "seed" in arguments, arguments
            seed = arguments.pop("seed")
            assert isinstance(seed, int) and not isinstance(seed, bool), repr(seed)
            assert seed >= 1, seed
    return calls


POSE = {"best_affinity": -7.0, "modes": [{"mode": 1, "affinity": -7.0}]}


def test_the_five_step_calls_of_a_co_dock_of_two_copies(tmp_path):
    calls, _ = _run(tmp_path, {"protein_id": "1HSG", "ligand_ids": ["MK1", "MK1"], "co_dock": True, **BOX})

    assert _without_per_run_values(calls) == [
        ("rcsb_downloader", "download_structures", {
            "protein_id": "1HSG", "ligand_ids": ["MK1"], "enable_name_resolution": False,
            "formats": {"protein": "pdb", "ligand": "sdf"}, "save_dir": "<root>/job_char13/downloads"}, 300),
        ("ligand_preparer", "prepare_ligands", {
            "ligand_paths": ["<root>/job_char13/downloads/MK1.sdf"], "output_dir": "<root>/job_char13/prepared",
            "ph": 7.4, "add_hydrogens": True, "generate_3d": True, "optimize": True}, 300),
        ("protein_preparer", "prepare_proteins", {
            "protein_paths": ["<root>/job_char13/downloads/1HSG.pdb"],
            "output_dir": "<root>/job_char13/prepared/receptor", "ph": 7.4, "add_hydrogens": True,
            "remove_waters": True}, 300),
        ("moldina_runner", "run_docking", {
            "receptor_path": "<root>/job_char13/prepared/receptor/1HSG.pdbqt",
            "ligand_paths": ["<root>/job_char13/prepared/MK1.pdbqt", "<root>/job_char13/prepared/MK1.pdbqt"],
            "output_dir": "<root>/job_char13/docking_results", **BOX, "cpu": 1, "population": 500,
            "exhaustiveness": 8, "num_modes": 15, "energy_range": 100.0, "parallel": False, "max_workers": 1,
            "docking_algorithm": "moldina", "co_dock": True}, 480),
        ("ligand_preparer", "convert_docked_poses", {
            "pose_results": [
                {"ligand_id": "MK1", "ligand_path": "<root>/job_char13/prepared/MK1.pdbqt",
                 "output_path": "<root>/job_char13/docking_results/MK1_out.pdbqt", **POSE},
                {"ligand_id": "MK1", "ligand_path": "<root>/job_char13/prepared/MK1.pdbqt",
                 "output_path": "<root>/job_char13/docking_results/MK1_out.pdbqt", **POSE}],
            "output_dir": "<root>/job_char13/visualization"}, 300),
    ]


def test_the_five_step_calls_carry_every_user_parameter(tmp_path):
    parameters = {"protein_id": "1HSG", "ligand_ids": ["MK1", "ATP"], "ph": 6.5, "add_hydrogens": False,
                  "generate_3d": False, "optimize": False, "remove_waters": False, "docking_algorithm": "vina",
                  "parallel": True, "max_workers": 3, "cpu": 4, "population": 64, "exhaustiveness": 16,
                  "num_modes": 9, "energy_range": 3.0, "formats": {"protein": "cif", "ligand": "sdf"}, **BOX}

    calls, _ = _run(tmp_path, parameters)

    assert _without_per_run_values(calls) == [
        ("rcsb_downloader", "download_structures", {
            "protein_id": "1HSG", "ligand_ids": ["MK1", "ATP"], "enable_name_resolution": False,
            "formats": {"protein": "cif", "ligand": "sdf"}, "save_dir": "<root>/job_char13/downloads"}, 300),
        ("ligand_preparer", "prepare_ligands", {
            "ligand_paths": ["<root>/job_char13/downloads/MK1.sdf", "<root>/job_char13/downloads/ATP.sdf"],
            "output_dir": "<root>/job_char13/prepared", "ph": 6.5, "add_hydrogens": False, "generate_3d": False,
            "optimize": False}, 300),
        ("protein_preparer", "prepare_proteins", {
            "protein_paths": ["<root>/job_char13/downloads/1HSG.pdb"],
            "output_dir": "<root>/job_char13/prepared/receptor", "ph": 6.5, "add_hydrogens": False,
            "remove_waters": False}, 300),
        ("moldina_runner", "run_docking", {
            "receptor_path": "<root>/job_char13/prepared/receptor/1HSG.pdbqt",
            "ligand_paths": ["<root>/job_char13/prepared/MK1.pdbqt", "<root>/job_char13/prepared/ATP.pdbqt"],
            "output_dir": "<root>/job_char13/docking_results", **BOX, "cpu": 4, "population": 64,
            "exhaustiveness": 16, "num_modes": 9, "energy_range": 3.0, "parallel": True, "max_workers": 3,
            "docking_algorithm": "vina", "co_dock": False}, 320),
        ("ligand_preparer", "convert_docked_poses", {
            "pose_results": [
                {"ligand_id": "MK1", "ligand_path": "<root>/job_char13/prepared/MK1.pdbqt",
                 "output_path": "<root>/job_char13/docking_results/MK1_out.pdbqt", **POSE},
                {"ligand_id": "ATP", "ligand_path": "<root>/job_char13/prepared/ATP.pdbqt",
                 "output_path": "<root>/job_char13/docking_results/ATP_out.pdbqt", **POSE}],
            "output_dir": "<root>/job_char13/visualization"}, 300),
    ]


def test_the_dock_call_carries_the_run_id_the_pointer_names(tmp_path):
    calls, _ = _run(tmp_path, {"protein_id": "1HSG", "ligand_ids": ["MK1"], **BOX})

    (dock,) = [arguments for _s, tool, arguments, _t in calls if tool == "run_docking"]
    pointer = json.loads((tmp_path / "job_char13" / "docking_results" / "current_docking_run.json").read_text())
    assert dock["run_id"] == pointer["run_id"]


def _log_lines(root: Path, job: str = "job_char13"):
    return (root / job / "job.log").read_text(encoding="utf-8").splitlines()


def test_each_call_leaves_one_completed_line_in_the_job_log(tmp_path):
    _run(tmp_path, {"protein_id": "1HSG", "ligand_ids": ["MK1"], **BOX})

    lines = [line for line in _log_lines(tmp_path) if "MCP call" in line]
    tools = ["download_structures", "prepare_ligands", "prepare_proteins", "run_docking", "convert_docked_poses"]
    assert len(lines) == 5, lines
    for line, tool in zip(lines, tools, strict=True):
        assert re.search(rf"\[INFO\] MCP call: {tool} @ \S+ completed in \d+\.\ds$", line), line


def test_a_failed_call_leaves_an_error_line_with_its_reason(tmp_path):
    from common.tool_fake import FakeToolServices

    handlers = world_handlers()
    handlers["run_docking"] = lambda _a: None
    orchestrator = harness.orchestrator(tmp_path, FakeToolServices(handlers))

    results = orchestrator.execute_workflow({"services": list(STEPS), "parameters": {
        "protein_id": "1HSG", "ligand_ids": ["MK1"], **BOX}}, job_id="job_char13")

    assert results["status"] == "failed"
    failed = [line for line in _log_lines(tmp_path) if "MCP call failed" in line]
    assert len(failed) == 1, failed
    assert re.search(r"\[ERROR\] MCP call failed: run_docking @ \S+ \(after \d+\.\ds\): \S", failed[0]), failed[0]


def test_a_call_outside_a_job_writes_no_job_log(tmp_path):
    from common.tool_fake import FakeToolServices

    orchestrator = harness.orchestrator(tmp_path, FakeToolServices(world_handlers()))

    orchestrator.call_tool("rcsb_downloader", "search_ligands", {"name": "heme", "max_results": 10})

    assert list(tmp_path.rglob("job.log")) == []


def _demo(tmp_path, handlers):
    from common.tool_fake import FakeToolServices
    from services.llm_orchestrator.orchestrator import VERBOSITY_MCP_DEMO

    shown: list = []
    orchestrator = harness.orchestrator(tmp_path, FakeToolServices(handlers), verbosity=VERBOSITY_MCP_DEMO,
                                        on_message=shown.append)
    return orchestrator, shown


def test_mcp_demo_shows_one_block_for_the_request_and_one_for_the_reply(tmp_path):
    orchestrator, shown = _demo(tmp_path, world_handlers())

    orchestrator.call_tool("rcsb_downloader", "search_ligands", {"name": "heme", "max_results": 10})

    assert len(shown) == 2, shown
    request, reply = shown
    assert "MCP Client → Server" in request
    assert '"search_ligands"' in request and '"name": "heme"' in request and '"max_results": 10' in request
    assert "→ Client" in reply and "MCP Server" in reply
    assert '"component_id": "HEM"' in reply


def test_mcp_demo_shows_only_the_request_when_the_call_fails(tmp_path):
    handlers = world_handlers()
    handlers["search_ligands"] = lambda _a: None
    orchestrator, shown = _demo(tmp_path, handlers)

    with pytest.raises(RuntimeError):
        orchestrator.call_tool("rcsb_downloader", "search_ligands", {"name": "heme"})

    assert len(shown) == 1 and "MCP Client → Server" in shown[0], shown


def test_low_verbosity_shows_no_demo_blocks(tmp_path):
    from common.tool_fake import FakeToolServices
    from services.llm_orchestrator.orchestrator import VERBOSITY_LOW

    shown: list = []
    orchestrator = harness.orchestrator(tmp_path, FakeToolServices(world_handlers()), verbosity=VERBOSITY_LOW,
                                        on_message=shown.append)

    orchestrator.execute_workflow({"services": list(STEPS), "parameters": {
        "protein_id": "1HSG", "ligand_ids": ["MK1"], **BOX}}, job_id="job_char13")

    assert shown, "low verbosity still shows the Step lines"
    assert not [m for m in shown if "MCP Client" in m or "JSON-RPC" in m], shown
