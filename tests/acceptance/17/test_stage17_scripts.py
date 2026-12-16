"""Stage 17, EC9 (the scripts still run): `benchmark_docking.py` writes its runs inside the source
Job's folder, and the two example scripts write under one work folder in `/app/demo_output` —
so every Tool call they make passes EC1's rule.

Host tier, in process: each script's HTTP calls go through Stage 13's scripted wire
(`tests/contract/13/tool_wire.py`) to probe servers (`harness.probe_server`) that answer like the
services, building their result paths from the folders the call names; the paths the scripts send
are then checked against EC1 as text (they are container paths, `/app/...`, whatever the host).
The working directory is a temp folder, so a script that writes locally writes there.

    python3 -m pytest tests/acceptance/17/test_stage17_scripts.py -p no:cacheprovider

Stage 5's redocking validation (`tools/redocking_run.py`, the third client) is run at close:
`docs/stages/17/acceptance.md`.
"""

from __future__ import annotations

import json
import posixpath
import runpy
import sys
from pathlib import PurePosixPath

import pytest
from stage17_support import PATH_TOOLS, REPO

from tests import harness

sys.path.insert(0, str(REPO / "tests" / "contract" / "13"))

from tool_wire import Wire  # noqa: E402

pytestmark = pytest.mark.acceptance

#: Every argument any of the services' Tools takes (a probe refuses names it does not declare).
ARGUMENTS = {
    "download_structures": ("protein_id", "ligand_ids", "enable_name_resolution", "formats", "save_dir"),
    "search_ligands": ("name", "max_results"),
    "prepare_ligands": ("ligand_paths", "output_dir", "ph", "add_hydrogens", "generate_3d", "optimize"),
    "convert_docked_poses": ("pose_results", "output_dir", "formats"),
    "prepare_proteins": ("protein_paths", "output_dir", "ph", "add_hydrogens", "remove_waters",
                         "remove_heteroatoms", "keep_residues"),
    "run_docking": ("receptor_path", "ligand_paths", "output_dir", "center", "box_size", "cpu", "population",
                    "exhaustiveness", "num_modes", "energy_range", "parallel", "max_workers",
                    "docking_algorithm", "co_dock", "run_id"),
}
SERVICE_TOOLS = {
    "rcsb_downloader": ("download_structures", "search_ligands"),
    "ligand_preparer": ("prepare_ligands", "convert_docked_poses"),
    "protein_preparer": ("prepare_proteins",),
    "moldina_runner": ("run_docking",),
}
PORTS = {"rcsb_downloader": 8001, "ligand_preparer": 8002, "protein_preparer": 8003, "moldina_runner": 8004}


def _stem(path: str) -> str:
    return PurePosixPath(path).stem


def _replies():
    """What each Tool answers, built from the folders its call names (v1 result shapes)."""
    def download(a):
        save = a["save_dir"]
        protein = posixpath.join(save, f"{a['protein_id'].upper()}.pdb") if a.get("protein_id") else None
        ligands = [posixpath.join(save, f"{lid}.sdf") for lid in a.get("ligand_ids") or []]
        return {"status": "ok", "protein_path": protein, "ligand_paths": ligands,
                "sources": {"protein": None, "ligands": []}, "checksums": {"protein": None, "ligands": []},
                "failed_ligands": [], "name_resolutions": []}

    def prepared(paths, out, key):
        entries = [{"id": _stem(p), "input_path": p, "pdbqt_path": posixpath.join(out, f"{_stem(p)}.pdbqt"),
                    "pdb_path": posixpath.join(out, f"{_stem(p)}_prepared.pdb"), "conversion_method": "meeko",
                    "rotatable_bonds": 0, "initial_atoms": 10, "final_atoms": 9, "atoms_removed": 1,
                    "preparation_version": 2, "warnings": []} for p in paths]
        return {"status": "ok", key: entries, "errors": [], "successful": len(entries), "failed": 0,
                "total": len(entries), "preparation_version": 2}

    def dock(a):
        out = a["output_dir"]
        results = [{"ligand_id": _stem(p), "ligand_path": p, "output_path": posixpath.join(out, f"{_stem(p)}_out.pdbqt"),
                    "log_path": posixpath.join(out, f"{_stem(p)}.log"), "best_affinity": -7.0, "num_modes_found": 1,
                    "modes": [{"mode": 1, "affinity": -7.0, "rmsd_lb": 0.0, "rmsd_ub": 0.0}]} for p in a["ligand_paths"]]
        return {"status": "ok", "stopped": False, "results": results, "errors": [], "failed_ligands": [],
                "total": len(results), "successful": len(results), "failed": 0, "skipped": 0,
                "workers": a.get("max_workers") or 1, "output_dir": out}

    def convert(a):
        out = a["output_dir"]
        return {"status": "ok", "errors": [], "converted": [
            {"ligand_id": r["ligand_id"], "sdf_path": posixpath.join(out, f"{r['ligand_id']}_poses.sdf")}
            for r in a["pose_results"]]}

    return {
        "download_structures": download,
        "search_ligands": lambda a: {"query": a["name"], "candidates": []},
        "prepare_ligands": lambda a: prepared(a["ligand_paths"], a["output_dir"], "prepared_ligands"),
        "prepare_proteins": lambda a: prepared(a["protein_paths"], a["output_dir"], "prepared_proteins"),
        "run_docking": dock,
        "convert_docked_poses": convert,
    }


@pytest.fixture
def services(monkeypatch, tmp_path):
    """The four services on the wire, at `localhost` and at the compose names; returns the calls
    made, as ``(tool, arguments)``."""
    from common.mcp_base import MCPTool
    from common.schemas import MCPToolParameter

    calls = []
    replies = _replies()

    def handler(tool):
        def run(**arguments):
            calls.append((tool, arguments))
            return replies[tool](arguments)
        return run

    wire = Wire(monkeypatch)
    for service, tools in SERVICE_TOOLS.items():
        probe = harness.probe_server([
            MCPTool(tool, tool, [MCPToolParameter(name=n, type="any", description=n, required=False)
                                 for n in ARGUMENTS[tool]], handler(tool)) for tool in tools])
        for host in ("localhost", "127.0.0.1", service.replace("_", "-")):
            wire.app(f"http://{host}:{PORTS[service]}", probe.app)
    monkeypatch.setenv("MCP_SHARED_SECRET", harness.TEST_SECRET)
    monkeypatch.chdir(tmp_path)
    return calls


def _paths(tool: str, arguments: dict) -> list:
    """The values of *tool*'s path arguments in one call."""
    found = []
    for argument in PATH_TOOLS.get(tool, ("", ()))[1]:
        if argument == "pose_results[].output_path":
            found += [entry.get("output_path") for entry in arguments.get("pose_results") or []]
            continue
        value = arguments.get(argument)
        if value is None:
            continue
        found += value if isinstance(value, list) else [value]
    return found


def _work_folders(calls, root: str) -> set:
    """The work folders the calls' paths lie in, after checking each against EC1 as text: absolute,
    no `..`, a first-level folder of *root* or a path below one."""
    root_parts = PurePosixPath(root).parts
    folders = set()
    paths = [(tool, p) for tool, arguments in calls for p in _paths(tool, arguments)]
    assert paths, f"no path argument was sent: {calls}"
    for tool, path in paths:
        assert isinstance(path, str), (tool, path)
        posix = PurePosixPath(path)
        assert posix.is_absolute(), (tool, path)
        assert ".." not in posix.parts, (tool, path)
        assert posix.parts[:len(root_parts)] == root_parts, (tool, path)
        assert len(posix.parts) >= len(root_parts) + 1, f"{tool}: {path} is a path root, not a work folder"
        folders.add(posix.parts[len(root_parts)])
    return folders


def test_example_complete_workflow_writes_under_one_work_folder_in_demo_output(services):
    """EC9: "the two example scripts write under one work folder in `/app/demo_output`"."""
    import example_complete_workflow

    try:
        example_complete_workflow.main()
    except SystemExit:
        pass

    assert {tool for tool, _ in services} >= {"download_structures", "prepare_proteins", "prepare_ligands",
                                             "run_docking"}, services
    assert len(_work_folders(services, "/app/demo_output")) == 1, services


def test_example_prepare_ligand_writes_under_one_work_folder_in_demo_output(services):
    """EC9, the second example script (run as `python example_prepare_ligand.py` runs it)."""
    try:
        runpy.run_path(str(REPO / "example_prepare_ligand.py"), run_name="__main__")
    except SystemExit:
        pass

    assert "prepare_ligands" in {tool for tool, _ in services}, services
    assert len(_work_folders(services, "/app/demo_output")) == 1, services


JOB = "job_20261216_000003_s17ccc"
VOLUME = f"/app/orchestrator_output/{JOB}"


def test_the_benchmark_writes_its_runs_inside_the_source_jobs_folder(services, tmp_path, monkeypatch):
    """EC9: "`benchmark_docking.py` writes its runs inside the source Job's folder" — every
    configuration's `run_docking` names only paths in that Job, so EC1 lets it through."""
    import benchmark_docking

    job_dir = tmp_path / "orchestrator_output" / JOB
    job_dir.mkdir(parents=True)
    (job_dir / "workflow_results.json").write_text(json.dumps({
        "job_id": JOB, "status": "completed",
        "results": {
            "prepare_protein": {"prepared_proteins": [{"id": "1HSG", "pdbqt_path": f"{VOLUME}/prepared/receptor/1HSG.pdbqt"}]},
            "prepare_ligands": {"prepared_ligands": [{"id": "MK1", "pdbqt_path": f"{VOLUME}/prepared/MK1.pdbqt"},
                                                     {"id": "ATP", "pdbqt_path": f"{VOLUME}/prepared/ATP.pdbqt"}]},
        }}), encoding="utf-8")
    # Where the script reads Jobs on the host (as Stage 14's characterisation points it).
    monkeypatch.setattr(benchmark_docking, "OUTPUT_BASE_HOST", tmp_path / "orchestrator_output")
    monkeypatch.setattr(sys, "argv", ["benchmark_docking.py", "--job-id", JOB, "--center", "1", "2", "3",
                                      "--box", "20", "20", "20", "--worker-counts", "2", "--num-ligands", "2",
                                      "--skip-cpu-diagnostics", "--url", "http://localhost:8004"])

    benchmark_docking.main()

    docked = [arguments for tool, arguments in services if tool == "run_docking"]
    assert len(docked) == 2, services
    assert _work_folders(services, "/app/orchestrator_output") == {JOB}
    for arguments in docked:
        assert PurePosixPath(arguments["output_dir"]).parts[:4] == ("/", "app", "orchestrator_output", JOB)
