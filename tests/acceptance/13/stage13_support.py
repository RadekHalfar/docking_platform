"""Shared pieces of Stage 13's acceptance checks (not a test module).

`world_handlers(root)` plays the five Tools a Workflow calls, for `FakeToolServices`: each writes
the files its service would write under the Job folder and answers as the service does. The
scripted wire is the port contract suite's (`tests/contract/13/tool_wire.py`).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "contract" / "13"))

from tool_wire import Answer, Sent, Wire, answer, read_timeout, rpc_error, rpc_result  # noqa: E402,F401

SERVICE_NAMES = ("rcsb_downloader", "ligand_preparer", "protein_preparer", "moldina_runner")
URLS = {name: f"http://{name.replace('_', '-')}.test:{8001 + i}" for i, name in enumerate(SERVICE_NAMES)}

ALL_STEPS = ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"]
#: The Step each Tool serves, in Workflow order.
STEP_OF_TOOL = {
    "download_structures": "get_input_files",
    "prepare_ligands": "prepare_ligands",
    "prepare_proteins": "prepare_protein",
    "run_docking": "dock",
    "convert_docked_poses": "visualize",
}
SERVICE_OF_TOOL = {
    "download_structures": "rcsb_downloader",
    "search_ligands": "rcsb_downloader",
    "prepare_ligands": "ligand_preparer",
    "convert_docked_poses": "ligand_preparer",
    "prepare_proteins": "protein_preparer",
    "run_docking": "moldina_runner",
}
PARAMS: Dict[str, Any] = {
    "protein_id": "1HSG", "ligand_ids": ["MK1"],
    "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0],
}


def workflow(**overrides) -> dict:
    return {"services": list(ALL_STEPS), "parameters": {**PARAMS, **overrides}}


def _prepare(paths: List[str], out: str, key: str) -> dict:
    folder = Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    prepared = []
    for path in paths:
        stem = Path(path).stem
        for name in (f"{stem}.pdbqt", f"{stem}_prepared.pdb"):
            (folder / name).write_text("X\n")
        prepared.append({"id": stem, "input_path": path, "pdbqt_path": (folder / f"{stem}.pdbqt").as_posix(),
                         "pdb_path": (folder / f"{stem}_prepared.pdb").as_posix(), "preparation_version": 2})
    return {key: prepared, "errors": [], "total": len(prepared), "successful": len(prepared), "failed": 0,
            "status": "ok", "preparation_version": 2}


def _download(a: dict) -> dict:
    folder = Path(a["save_dir"])
    folder.mkdir(parents=True, exist_ok=True)
    protein = None
    if a.get("protein_id"):
        protein = folder / f"{a['protein_id']}.pdb"
        protein.write_text(f"PROTEIN {a['protein_id']}\n")
    ligands = [folder / f"{lid}.sdf" for lid in a.get("ligand_ids") or []]
    for ligand in ligands:
        ligand.write_text(f"LIGAND {ligand.stem}\n")
    return {"protein_path": protein and protein.as_posix(), "ligand_paths": [p.as_posix() for p in ligands],
            "failed_ligands": [], "name_resolutions": [], "status": "ok"}


def _dock(a: dict) -> dict:
    out = Path(a["output_dir"])
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for path in a["ligand_paths"]:
        pose = out / f"{Path(path).stem}_out.pdbqt"
        pose.write_text("MODEL 1\n")
        results.append({"ligand_id": Path(path).stem, "ligand_path": path, "output_path": pose.as_posix(),
                        "best_affinity": -7.0, "modes": [{"mode": 1, "affinity": -7.0}]})
    return {"status": "ok", "stopped": False, "results": results, "errors": [], "failed_ligands": [],
            "total": len(results), "successful": len(results), "failed": 0, "skipped": 0}


def _convert(a: dict) -> dict:
    return {"converted": [{"ligand_id": r["ligand_id"], "sdf_path": "/x.sdf"} for r in a["pose_results"]],
            "errors": [], "status": "ok"}


def world_handlers() -> Dict[str, Callable[[dict], Any]]:
    """The five Workflow Tools and `search_ligands`, answering as the services do."""
    return {
        "search_ligands": lambda _a: {"candidates": [{"component_id": "HEM", "name": "HEME", "score": 1.0}]},
        "download_structures": _download,
        "prepare_ligands": lambda a: _prepare(a["ligand_paths"], a["output_dir"], "prepared_ligands"),
        "prepare_proteins": lambda a: _prepare(a["protein_paths"], a["output_dir"], "prepared_proteins"),
        "run_docking": _dock,
        "convert_docked_poses": _convert,
    }


def files_text(root: Path) -> str:
    """Every file under *root*, read as text (undecodable bytes replaced)."""
    return "\n".join(p.read_bytes().decode("utf-8", "replace") for p in sorted(root.rglob("*")) if p.is_file())


#: EC1's count: the ways a test patches or replaces the tool call.
PATCH_PATTERN = re.compile(r"""call_mcp_tool"|call_mcp_tool'|\.call_mcp_tool =|setattr\([^)\n]*call_mcp_tool""")
SPEC_FOLDERS = ("acceptance", "characterization", "contract")


def tool_call_patches() -> Dict[str, int]:
    """Occurrences of `PATCH_PATTERN` per file under `tests/`, outside the spec folders."""
    counts: Dict[str, int] = {}
    tests = REPO / "tests"
    for path in sorted(tests.rglob("*.py")):
        relative = path.relative_to(tests)
        if relative.parts[0] in SPEC_FOLDERS:
            continue
        found = len(PATCH_PATTERN.findall(path.read_text(encoding="utf-8", errors="replace")))
        if found:
            counts[relative.as_posix()] = found
    return counts
