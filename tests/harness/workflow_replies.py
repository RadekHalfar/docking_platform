"""Contract-shaped replies for the four Workflow Tools a dock needs, for `harness.dock_requests`.

Each reply has the shape of the Tool's v1 contract example
(`contracts/<service>/examples/<tool>.ok.json`), with the paths the call's arguments name, so the
real orchestrator runs its Steps on them as it runs on the services. Nothing fails here: the
failure replies live in the spec tests that need them (`tests/characterization/15`).

`WorkflowReplies.dock_arguments` keeps the `run_docking` arguments of every call, in call order,
which is what `harness.dock_requests` returns.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any, Callable, Dict, List

#: The Tool each dock Workflow Step calls, in Workflow order.
TOOL_OF_STEP = {
    "get_input_files": "download_structures",
    "prepare_ligands": "prepare_ligands",
    "prepare_protein": "prepare_proteins",
    "dock": "run_docking",
}
#: The Steps a dock Workflow runs, in order.
DOCK_STEPS = tuple(TOOL_OF_STEP)


def _stem(path: Any) -> str:
    return PurePosixPath(str(path).replace("\\", "/")).stem


def _join(folder: Any, name: str) -> str:
    return f"{str(folder).rstrip('/')}/{name}"


@dataclass
class WorkflowReplies:
    """The four Tools of a dock Workflow, answering as their contract examples do."""

    #: The arguments of every `run_docking` call, in call order.
    dock_arguments: List[Dict[str, Any]] = field(default_factory=list)

    def download_structures(self, a: dict) -> dict:
        ligands = list(a.get("ligand_ids") or [])
        protein = _join(a["save_dir"], f"{a['protein_id']}.pdb")
        return {
            "protein_path": protein,
            "ligand_paths": [_join(a["save_dir"], f"{i}.sdf") for i in ligands],
            "sources": {"protein": f"https://files.rcsb.org/download/{a['protein_id']}.pdb",
                        "ligands": [f"https://files.rcsb.org/ligands/view/{i}_ideal.sdf" for i in ligands]},
            "checksums": {"protein": "1f2b6c7d0e3a4b5c6d7e8f9a0b1c2d3e",
                          "ligands": ["9a8b7c6d5e4f30211a2b3c4d5e6f7a8b" for _ in ligands]},
            "failed_ligands": [],
            "name_resolutions": [],
            "status": "ok",
        }

    def prepare_ligands(self, a: dict) -> dict:
        out = a["output_dir"]
        prepared = [{
            "id": _stem(p), "input_path": p,
            "pdb_path": _join(out, f"{_stem(p)}_prepared.pdb"), "pdbqt_path": _join(out, f"{_stem(p)}.pdbqt"),
            "checksum": "3c2d1e0f9a8b7c6d5e4f3a2b1c0d9e8f", "rotatable_bonds": 12, "conversion_method": "meeko",
            "preparation_version": 2, "charges": "gasteiger", "ph_applied": True, "ph_method": "dimorphite-dl",
            "repairs": [], "warnings": [],
            "tool_versions": {"rdkit": "2026.09.1", "meeko": "0.8.0", "dimorphite-dl": "2.1.0"},
            "preparation_params": {"ph": a["ph"], "add_hydrogens": a["add_hydrogens"],
                                   "generate_3d": a["generate_3d"], "optimize": a["optimize"]},
        } for p in a["ligand_paths"]]
        return {"prepared_ligands": prepared, "total": len(prepared), "total_ligands": len(prepared),
                "successful": len(prepared), "failed": 0, "errors": [], "status": "ok",
                "preparation_version": 2}

    def prepare_proteins(self, a: dict) -> dict:
        out = a["output_dir"]
        (path,) = a["protein_paths"]
        entry = {
            "id": _stem(path), "input_path": path,
            "pdb_path": _join(out, f"{_stem(path)}_prepared.pdb"), "pdbqt_path": _join(out, f"{_stem(path)}.pdbqt"),
            "preparation_version": 2, "initial_atoms": 1686,
            "preparation_params": {"ph": a["ph"], "add_hydrogens": a["add_hydrogens"],
                                   "remove_waters": a["remove_waters"], "remove_heteroatoms": False,
                                   "keep_residues": []},
            "tool_versions": {"meeko": "0.8.0", "rdkit": "2026.09.1", "gemmi": "0.7.5", "pdb2pqr": "3.8.0",
                              "propka": "3.5.1"},
            "conversion_method": "meeko_polymer", "charges": "amber", "ph_applied": True, "ph_method": "propka",
            "dropped_residues": [], "final_atoms": 1844, "atoms_removed": 172,
            "checksum": "7e6d5c4b3a2918f7e6d5c4b3a2918f70", "warnings": [],
        }
        return {"status": "ok", "prepared_proteins": [entry], "errors": [], "successful": 1, "failed": 0,
                "total": 1, "preparation_version": 2}

    def run_docking(self, a: dict) -> dict:
        self.dock_arguments.append(dict(a))
        out = a["output_dir"]
        run_id = a["run_id"]
        results = [{
            "ligand_id": _stem(p), "ligand_path": p, "co_dock": False, "affinity_scope": "ligand",
            "output_path": _join(out, f"{_stem(p)}_out.pdbqt"), "log_path": None, "best_affinity": -10.4,
            "modes": [{"mode": 1, "affinity": -10.4, "rmsd_lb": 0.0, "rmsd_ub": 0.0},
                      {"mode": 2, "affinity": -9.8, "rmsd_lb": 1.734, "rmsd_ub": 2.519}],
            "num_modes_found": 2, "checksum": "b1a2c3d4e5f60718293a4b5c6d7e8f90",
        } for p in a["ligand_paths"]]
        return {
            "status": "ok", "stopped": False, "run_id": run_id,
            "seed": a.get("seed") or 1739284051,
            "docking_algorithm": a["docking_algorithm"], "co_dock": a["co_dock"], "workers": 1,
            "applied": {"exhaustiveness": a["exhaustiveness"], "population": a["population"],
                        "num_modes": a["num_modes"], "energy_range": a["energy_range"]},
            "skipped": 0, "receptor": a["receptor_path"], "total": len(results),
            "successful": len(results), "failed": 0, "errors": [], "failed_ligands": [], "results": results,
            "config_file": _join(out, f"center_{run_id}.txt"),
            "parameters_file": _join(out, f"parameters_{run_id}.txt"),
            "progress_file": _join(out, f"docking_progress_{run_id}.json"),
            "output_dir": out,
        }

    def handlers(self) -> Dict[str, Callable[[dict], dict]]:
        return {tool: getattr(self, tool) for tool in TOOL_OF_STEP.values()}
