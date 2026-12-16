"""Shared pieces of Stage 15's spec tests (not a test module).

`World` scripts the five Workflow Tools for `harness.fake_tools`: each reply has the shape of the
Tool's v1 contract example (`contracts/<service>/examples/<tool>.ok.json`, `.partial.json`,
`.failed.json`), with the paths the call's arguments name, and carries one extra key, `reply`
(`"<tool>#<n>"`, the n-th call of that Tool in this World), so a check can tell which run each
Step result in `workflow_results.json` came from. The handlers write no files: the orchestrator
reads none of the Tools' outputs.

`run(...)` drives `WorkflowOrchestrator.execute_workflow` the way the front ends do (a
`WorkflowStateManager` holding the Parameters as a Revision, messages at `VERBOSITY_LOW` to
`on_message`) and returns what EC1 pins: the returned results, `workflow_results.json`, the
checkpoints, the run record, the messages and the Tool calls. Paths under the output root read
`<root>`.
"""

from __future__ import annotations

import json
import threading
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from tests import harness

STEPS = ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"]
#: The Tool each Step calls, in Workflow order.
TOOL_OF_STEP = {
    "get_input_files": "download_structures",
    "prepare_ligands": "prepare_ligands",
    "prepare_protein": "prepare_proteins",
    "dock": "run_docking",
    "visualize": "convert_docked_poses",
}
JOB = "job_char15"
BOX = {"center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}
PARAMETERS: Dict[str, Any] = {"protein_id": "1HSG", "ligand_ids": ["MK1", "ATP"], **BOX}
NOT_FOUND = "Ligand {id} not found on RCSB; name resolution is off (enable_name_resolution or search_ligands)"
NO_RECEPTOR = "pdb2pqr failed: no protein residues left after cleaning"


def _stem(path: str) -> str:
    return PurePosixPath(str(path).replace("\\", "/")).stem


def _join(folder: str, name: str) -> str:
    return f"{str(folder).rstrip('/')}/{name}"


@dataclass
class World:
    """The five Workflow Tools, answering as their contract examples do.

    - *skipped*: ligand ids the download reports in `failed_ligands` (not found on RCSB);
    - *no_protein*: the download returns no protein (`protein_path: null`);
    - *no_receptor*: protein preparation prepares nothing and names why (status `failed`);
    - *stop_dock*: `run_docking` answers `stopped` after docking the first ligand only;
    - *before*: `{tool: callable}` run when that Tool is called, before it answers (a Stop).
    """

    skipped: Sequence[str] = ()
    no_protein: bool = False
    no_receptor: bool = False
    stop_dock: bool = False
    before: Dict[str, Callable[[], None]] = field(default_factory=dict)
    count: Counter = field(default_factory=Counter)
    events: List[str] = field(default_factory=list)

    def _stamp(self, tool: str, reply: Dict[str, Any]) -> Dict[str, Any]:
        self.events.append(tool)
        hook = self.before.get(tool)
        if hook is not None:
            hook()
        self.count[tool] += 1
        return {**reply, "reply": f"{tool}#{self.count[tool]}"}

    def download_structures(self, a: dict) -> dict:
        protein = None if self.no_protein or not a.get("protein_id") else _join(a["save_dir"], f"{a['protein_id']}.pdb")
        wanted = list(a.get("ligand_ids") or [])
        got = [i for i in wanted if i not in self.skipped]
        failed = [{"ligand_id": i, "error": NOT_FOUND.format(id=i)} for i in wanted if i in self.skipped]
        anything = bool(got) or protein is not None
        status = "ok" if not failed and anything else ("partial" if anything else "failed")
        return self._stamp("download_structures", {
            "protein_path": protein,
            "ligand_paths": [_join(a["save_dir"], f"{i}.sdf") for i in got],
            "sources": {"protein": protein and f"https://files.rcsb.org/download/{a['protein_id']}.pdb",
                        "ligands": [f"https://files.rcsb.org/ligands/view/{i}_ideal.sdf" for i in got]},
            "checksums": {"protein": protein and "1f2b6c7d0e3a4b5c6d7e8f9a0b1c2d3e",
                          "ligands": ["9a8b7c6d5e4f30211a2b3c4d5e6f7a8b" for _ in got]},
            "failed_ligands": failed,
            "name_resolutions": [],
            "status": status,
        })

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
        return self._stamp("prepare_ligands", {
            "prepared_ligands": prepared, "total": len(prepared), "total_ligands": len(prepared),
            "successful": len(prepared), "failed": 0, "errors": [], "status": "ok", "preparation_version": 2,
        })

    def prepare_proteins(self, a: dict) -> dict:
        out = a["output_dir"]
        (path,) = a["protein_paths"]
        if self.no_receptor:
            return self._stamp("prepare_proteins", {
                "status": "failed", "prepared_proteins": [],
                "errors": [{"id": _stem(path), "input_path": path, "error": NO_RECEPTOR}],
                "successful": 0, "failed": 1, "total": 1, "preparation_version": 2,
            })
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
        return self._stamp("prepare_proteins", {
            "status": "ok", "prepared_proteins": [entry], "errors": [], "successful": 1, "failed": 0, "total": 1,
            "preparation_version": 2,
        })

    def run_docking(self, a: dict) -> dict:
        out = a["output_dir"]
        ligands = list(a["ligand_paths"])
        docked = ligands[:1] if self.stop_dock else ligands
        results = [{
            "ligand_id": _stem(p), "ligand_path": p, "co_dock": False, "affinity_scope": "ligand",
            "output_path": _join(out, f"{_stem(p)}_out.pdbqt"), "log_path": None, "best_affinity": -10.4,
            "modes": [{"mode": 1, "affinity": -10.4, "rmsd_lb": 0.0, "rmsd_ub": 0.0},
                      {"mode": 2, "affinity": -9.8, "rmsd_lb": 1.734, "rmsd_ub": 2.519}],
            "num_modes_found": 2, "checksum": "b1a2c3d4e5f60718293a4b5c6d7e8f90",
        } for p in docked]
        run_id = a["run_id"]
        return self._stamp("run_docking", {
            "status": "stopped" if self.stop_dock else "ok", "stopped": self.stop_dock, "run_id": run_id,
            "docking_algorithm": a["docking_algorithm"], "co_dock": a["co_dock"], "workers": 1,
            "skipped": len(ligands) - len(docked), "receptor": a["receptor_path"], "total": len(ligands),
            "successful": len(docked), "failed": 0, "errors": [], "failed_ligands": [], "results": results,
            "config_file": _join(out, f"center_{run_id}.txt"),
            "parameters_file": _join(out, f"parameters_{run_id}.txt"),
            "progress_file": _join(out, f"docking_progress_{run_id}.json"),
            "output_dir": out,
        })

    def convert_docked_poses(self, a: dict) -> dict:
        out = a["output_dir"]
        converted = [{
            "ligand_id": r["ligand_id"], "num_poses": len(r.get("modes") or []), "conversion_method": "meeko",
            "sdf_path": _join(out, f"{r['ligand_id']}_poses.sdf"), "pdb_path": _join(out, f"{r['ligand_id']}_poses.pdb"),
            "mol2_path": _join(out, f"{r['ligand_id']}_poses.mol2"),
        } for r in a["pose_results"]]
        return self._stamp("convert_docked_poses", {"converted": converted, "errors": [], "status": "ok"})

    def handlers(self) -> Dict[str, Callable[[dict], dict]]:
        return {tool: getattr(self, tool) for tool in TOOL_OF_STEP.values()}


@dataclass
class Outcome:
    """What one `execute_workflow` call returned and left behind."""

    returned: Dict[str, Any]
    on_disk: Optional[Dict[str, Any]]
    messages: List[str]
    calls: List[Tuple[str, str]]
    tools: Any
    state_manager: Any


def new_state_manager(root: Path, parameters: Dict[str, Any], job: str = JOB) -> Any:
    """A Job's Revision history as a front end starts it: the Parameters saved as Revision 1."""
    from services.llm_orchestrator import WorkflowStateManager

    state_manager = WorkflowStateManager(Path(root) / job)
    state_manager.save_parameters_checkpoint(dict(parameters), source="initial_parse")
    return state_manager


def run(root: Path, world: World, *, services: Sequence[str] = tuple(STEPS),
        parameters: Optional[Dict[str, Any]] = None, state_manager: Any = "new",
        cancel_event: Optional[threading.Event] = None, job: str = JOB, steps: Any = None) -> Outcome:
    """One `execute_workflow` call on *root*/*job* through `harness.fake_tools(world.handlers())`.

    *state_manager* "new" starts the Job's history with *parameters*; None runs without one (the
    box picker's way); anything else is used as it is. *steps* (a step table) is passed to the
    orchestrator only when given."""
    from services.llm_orchestrator.orchestrator import VERBOSITY_LOW

    parameters = dict(PARAMETERS if parameters is None else parameters)
    if state_manager == "new":
        state_manager = new_state_manager(root, parameters, job)
    tools = harness.fake_tools(world.handlers())
    messages: List[str] = []
    extra = {} if steps is None else {"steps": steps}
    orchestrator = harness.orchestrator(root, tools, verbosity=VERBOSITY_LOW, on_message=messages.append, **extra)
    returned = orchestrator.execute_workflow({"services": list(services), "parameters": parameters},
                                             job_id=job, state_manager=state_manager, cancel_event=cancel_event)
    results_file = Path(root) / job / "workflow_results.json"
    on_disk = json.loads(results_file.read_text(encoding="utf-8")) if results_file.is_file() else None
    prefix = Path(root).resolve().as_posix()
    return Outcome(
        returned=returned,
        on_disk=on_disk,
        messages=[m.replace(prefix, "<root>") for m in messages],
        calls=[(c.service, c.tool) for c in tools.calls],
        tools=tools,
        state_manager=state_manager,
    )


def origins(results: Dict[str, Any]) -> Dict[str, Optional[str]]:
    """Each Step result's `reply` stamp: which Tool call (and so which run) it came from."""
    return {step: (value or {}).get("reply") for step, value in (results.get("results") or {}).items()}


def summary(results: Dict[str, Any]) -> Dict[str, Any]:
    """What EC1 pins of a `workflow_results` dict."""
    return {
        "status": results.get("status"),
        "services_executed": results.get("services_executed"),
        "origins": origins(results),
        "errors": results.get("errors"),
    }


def checkpoints(state_manager: Any) -> List[Tuple[int, str, Optional[str]]]:
    """(Revision, event type, Step) of each Revision the Job holds."""
    return [(r["revision"], r["event_type"], r["details"].get("step")) for r in state_manager.list_revisions()]


def checkpoint_state_keys(state_manager: Any) -> Dict[str, List[str]]:
    """For each state checkpoint, by its Step: the keys of the run state it saved."""
    keys = {}
    for revision in state_manager.list_revisions():
        if revision["event_type"] == "state_update":
            state = state_manager.load_checkpoint(revision["revision"])["runtime_state"] or {}
            keys[revision["details"].get("step")] = sorted(state)
    return keys


def runs(state_manager: Any) -> List[Tuple[str, List[str], List[str]]]:
    """(status, services, services_executed) of each recorded run."""
    return [(r["status"], r["services"], r["services_executed"]) for r in state_manager.list_runs()]


def relative(root: Path, value: Any) -> Any:
    """*value* with the output root's path written `<root>` (via JSON)."""
    return json.loads(json.dumps(value).replace(Path(root).resolve().as_posix(), "<root>"))
