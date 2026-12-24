"""Shared stand-ins for the Stage 6b acceptance checks (not a test module).

The seam is the one the stage design names ("Test seams"): `WorkflowOrchestrator.execute_workflow`
with its Tool calls answered by a fake that records their arguments and plays the tool services.
The orchestrator is built by `harness.orchestrator` on the fake's tool-call port shape
(`FakeServices.tools`: `call(service, tool, arguments, *, timeout=300)` and `healthy()`), so the
checks construct and patch nothing of the orchestrator themselves.
The fake services behave like the real ones where the checks depend on it, and only there:

- the downloader writes `<id>.sdf` / `<protein_id>.pdb` into the `save_dir` it is given;
- each preparer writes `<output_dir>/<input stem>.pdbqt` (the real services' naming), embedding
  the input's own bytes, so an overwrite or a mixed-up file is visible in what the dock receives;
- the dock reads every file it is handed, so the checks see what really reached it.

Step messages are captured through `on_message` at `VERBOSITY_LOW` (every Step message goes there)
and split per Step by *when* they were emitted relative to the tool calls, so the checks do not
depend on the Step header wording.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, List, Optional

from tests import harness

#: Which Tool each Step calls, as the fake services answer it (the fake's own knowledge of the
#: Tool behind a Step; the Step names are the step table's, read through `workflow_steps`).
TOOL_OF_STEP = {
    "get_input_files": "download_structures",
    "prepare_ligands": "prepare_ligands",
    "prepare_protein": "prepare_proteins",
    "dock": "run_docking",
    "visualize": "convert_docked_poses",
}
BOX = {"center": [10.0, 20.0, 30.0], "box_size": [25.0, 25.0, 25.0]}

#: The refused-salt error, verbatim from `contracts/ligand-preparer/examples/prepare_ligands.partial.json`.
SALT_ERROR = (
    "the ligand is 2 fragments. Must have 1: a salt or counter-ion pair has no single-molecule "
    "PDBQT; split it or give the ion-free molecule"
)
#: The receptor fallback reason, verbatim from `contracts/protein-preparer/examples/prepare_proteins.fallback.json`.
FALLBACK_REASON = "pdb2pqr exited 1: RuntimeError"


# ---------------------------------------------------------------------------
# The Step facts the checks read (amended 2026-12-24): each fact is read where the product keeps
# it, so a check pins the fact and not the place. The step table `execute_workflow` runs
# (`step_table.DEFAULT_STEPS`) is the one table; where a fact is not in it yet, the reader falls
# back to today's name in `workflow_definition` and asks for nothing new.
# ---------------------------------------------------------------------------

def workflow_steps() -> List[str]:
    """The Workflow's Step names, in the order a run takes them.

    From the step table `execute_workflow` runs (`step_table.DEFAULT_STEPS`), the same table A22's
    closure check reads.
    """
    from services.llm_orchestrator.step_table import DEFAULT_STEPS

    return [step.name for step in DEFAULT_STEPS]


def step_label(step: str) -> str:
    """The Step's label: what `outcome_notes` puts before each of that Step's notes.

    From the step table's row for *step* where the row carries a label, otherwise from
    `workflow_definition.STEP_LABELS`. The fact is one label per Step, wherever it is written.
    """
    from services.llm_orchestrator.step_table import DEFAULT_STEPS

    for row in DEFAULT_STEPS:
        if row.name == step:
            label = getattr(row, "label", None)
            if isinstance(label, str) and label:
                return label
            break
    from services.llm_orchestrator.workflow_definition import STEP_LABELS

    return STEP_LABELS[step]


def parameter_steps() -> Dict[str, FrozenSet[str]]:
    """Which Steps each Parameter affects: one entry per Parameter the product accounts for.

    From the parameter table where it holds the fact (`workflow_definition.PARAMETERS`, each
    spec's `steps`), otherwise from `PARAM_INVALIDATION_MAP` together with
    `PARAM_INVALIDATION_EXEMPT`, whose keys affect no Step on purpose. A Parameter with no entry
    here is one no table accounts for; an entry with no Step is a deliberate "changes no Step's
    output".
    """
    from services.llm_orchestrator import workflow_definition

    table = getattr(workflow_definition, "PARAMETERS", None)
    if table:
        return {name: frozenset(spec.steps) for name, spec in table.items()}
    affected = {name: frozenset(steps) for name, steps in workflow_definition.PARAM_INVALIDATION_MAP.items()}
    affected.update({name: frozenset() for name in workflow_definition.PARAM_INVALIDATION_EXEMPT})
    return affected


def same_path(a: Any, b: Any) -> bool:
    try:
        return os.path.normcase(os.path.abspath(os.fspath(a))) == os.path.normcase(os.path.abspath(os.fspath(b)))
    except TypeError:
        return False


def read(path: Any) -> str:
    return Path(os.fspath(path)).read_text(encoding="utf-8")


class _ToolPort:
    """The tool-call port's shape over a :class:`FakeServices`: what the orchestrator calls."""

    def __init__(self, fake: "FakeServices"):
        self._fake = fake

    def call(self, service: str, tool: str, arguments: Dict[str, Any], *, timeout: float = 300) -> Dict[str, Any]:
        return self._fake.answer(service, tool, arguments)

    def healthy(self) -> Dict[str, bool]:
        return {name: True for name in harness.SERVICE_NAMES}


class FakeServices:
    """The four tool services, played in memory; ``tools`` is what the orchestrator is built on.
    ``overrides[tool]`` may post-process the default result (``lambda arguments, result: new_result``)."""

    def __init__(self, messages: List[str], overrides: Optional[Dict[str, Callable]] = None,
                 protein_path_missing: bool = False):
        self.messages = messages
        self.overrides = dict(overrides or {})
        self.protein_path_missing = protein_path_missing
        self.calls: List[Dict[str, Any]] = []  # {"service", "tool", "arguments", "message_index", "inputs"}
        self.tools = _ToolPort(self)

    # -- the call ------------------------------------------------------------------------------
    def answer(self, service: str, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        record = {"service": service, "tool": tool_name, "arguments": dict(arguments),
                  "message_index": len(self.messages)}
        self.calls.append(record)
        handler = getattr(self, "_" + tool_name)
        result = handler(arguments, record)
        if tool_name in self.overrides:
            result = self.overrides[tool_name](arguments, result)
        return result

    def tools_called(self) -> List[str]:
        return [c["tool"] for c in self.calls]

    def call(self, tool: str) -> Dict[str, Any]:
        found = [c for c in self.calls if c["tool"] == tool]
        assert found, f"{tool} was never called; calls: {self.tools_called()}"
        return found[-1]

    # -- the services --------------------------------------------------------------------------
    def _download_structures(self, arguments, record):
        save_dir = Path(arguments["save_dir"])
        save_dir.mkdir(parents=True, exist_ok=True)
        protein_path = None
        if arguments.get("protein_id") and not self.protein_path_missing:
            protein = save_dir / f"{arguments['protein_id']}.pdb"
            protein.write_text(f"DOWNLOADED PROTEIN {arguments['protein_id']}\n", encoding="utf-8")
            protein_path = protein.as_posix()
        ligand_paths = []
        for ligand_id in arguments.get("ligand_ids") or []:
            ligand = save_dir / f"{ligand_id}.sdf"
            ligand.write_text(f"DOWNLOADED LIGAND {ligand_id}\n", encoding="utf-8")
            ligand_paths.append(ligand.as_posix())
        return {
            "protein_path": protein_path,
            "ligand_paths": ligand_paths,
            "failed_ligands": [],
            "name_resolutions": [],
            "status": "ok",
        }

    def _prepare_ligands(self, arguments, record):
        out = Path(arguments["output_dir"])
        out.mkdir(parents=True, exist_ok=True)
        record["inputs"] = {p: read(p) for p in arguments["ligand_paths"]}
        prepared = []
        for path in arguments["ligand_paths"]:
            stem = Path(path).stem
            pdbqt = out / f"{stem}.pdbqt"
            pdbqt.write_text(f"LIGAND {stem} FROM {record['inputs'][path].strip()}\n", encoding="utf-8")
            prepared.append({"id": stem, "input_path": path, "pdbqt_path": pdbqt.as_posix(),
                             "conversion_method": "meeko"})
        return {"prepared_ligands": prepared, "errors": [], "total": len(prepared),
                "successful": len(prepared), "failed": 0, "status": "ok"}

    def _prepare_proteins(self, arguments, record):
        out = Path(arguments["output_dir"])
        out.mkdir(parents=True, exist_ok=True)
        record["inputs"] = {p: read(p) for p in arguments["protein_paths"]}
        prepared = []
        for path in arguments["protein_paths"]:
            stem = Path(path).stem
            pdbqt = out / f"{stem}.pdbqt"
            pdbqt.write_text(f"RECEPTOR {stem} FROM {record['inputs'][path].strip()}\n", encoding="utf-8")
            pdb = out / f"{stem}_prepared.pdb"
            pdb.write_text("RECEPTOR PDB\n", encoding="utf-8")
            prepared.append({"id": stem, "input_path": path, "pdbqt_path": pdbqt.as_posix(),
                             "pdb_path": pdb.as_posix(), "conversion_method": "meeko_polymer"})
        return {"prepared_proteins": prepared, "errors": [], "total": len(prepared),
                "successful": len(prepared), "failed": 0, "status": "ok"}

    def _run_docking(self, arguments, record):
        record["inputs"] = {p: read(p) for p in arguments["ligand_paths"]}
        record["receptor"] = read(arguments["receptor_path"])
        out = Path(arguments["output_dir"])
        out.mkdir(parents=True, exist_ok=True)
        results = []
        for path in arguments["ligand_paths"]:
            stem = Path(path).stem
            pose = out / f"{stem}_out.pdbqt"
            pose.write_text("MODEL 1\n", encoding="utf-8")
            results.append({"ligand_id": stem, "ligand_path": path, "output_path": pose.as_posix(),
                            "best_affinity": -7.0, "modes": [{"mode": 1, "affinity": -7.0}]})
        return {"status": "ok", "stopped": False, "results": results, "errors": [], "failed_ligands": [],
                "total": len(results), "successful": len(results), "failed": 0, "skipped": 0,
                "docking_algorithm": arguments.get("docking_algorithm")}

    def _convert_docked_poses(self, arguments, record):
        converted = [{"ligand_id": r.get("ligand_id"), "sdf_path": "/x/" + str(r.get("ligand_id")) + ".sdf",
                      "conversion_method": "meeko"} for r in arguments["pose_results"]]
        return {"converted": converted, "errors": [], "status": "ok"}


class SpyStateManager:
    """The `state_manager` the orchestrator checkpoints through, recording each Step checkpoint."""

    def __init__(self):
        self.checkpointed_steps: List[str] = []

    def load_latest_parameters(self):
        return None

    def load_latest_state(self):
        return None

    def save_execution_state_checkpoint(self, state, step=None, **kwargs):
        self.checkpointed_steps.append(step)

    # The run record (`WorkflowStateManager.begin_run` / `note_run_parameters` / `end_run`):
    # the orchestrator records every run it is given a state manager for; this spy keeps none.
    def begin_run(self, services: List[str]) -> int:
        return 1

    def note_run_parameters(self, run: int) -> None:
        return None

    def end_run(self, run: int, status: str, services_executed: List[str],
                preparation_version: Dict[str, Optional[int]]) -> None:
        return None


def run_workflow(tmp_path: Path, parameters: Dict[str, Any], services: Optional[List[str]] = None,
                 overrides: Optional[Dict[str, Callable]] = None, protein_path_missing: bool = False,
                 job_id: str = "job_6b", orchestrator_kwargs: Optional[Dict[str, Any]] = None):
    """Run `execute_workflow` against the fake services (orchestrator from `harness.orchestrator`,
    output base ``<tmp_path>/out``; *orchestrator_kwargs*, e.g. ``ligand_folder_roots``, pass
    through to it).

    Returns ``(results, fake, messages, state_manager)``."""
    from services.llm_orchestrator.orchestrator import VERBOSITY_LOW

    messages: List[str] = []
    fake = FakeServices(messages, overrides, protein_path_missing=protein_path_missing)
    output_base = tmp_path / "out"
    output_base.mkdir(parents=True, exist_ok=True)
    orchestrator = harness.orchestrator(output_base, fake.tools, verbosity=VERBOSITY_LOW,
                                        on_message=messages.append, **dict(orchestrator_kwargs or {}))
    state_manager = SpyStateManager()
    workflow = {"services": list(services or workflow_steps()), "parameters": dict(parameters)}
    results = orchestrator.execute_workflow(workflow, job_id=job_id, state_manager=state_manager)
    return results, fake, messages, state_manager


def step_messages(fake: FakeServices, messages: List[str], step: str) -> List[str]:
    """The messages a Step emitted: from its tool call to the next tool call (the next Step's
    header is printed just before that call and never carries a ✅ or ⚠️). The run's closing
    "WORKFLOW …" lines are left out."""
    tool = TOOL_OF_STEP[step]
    indexes = [i for i, c in enumerate(fake.calls) if c["tool"] == tool]
    assert indexes, f"{tool} was never called; calls: {fake.tools_called()}"
    i = indexes[-1]
    start = fake.calls[i]["message_index"]
    end = fake.calls[i + 1]["message_index"] if i + 1 < len(fake.calls) else len(messages)
    return [m for m in messages[start:end] if "workflow" not in m.lower()]


def job_dir(tmp_path: Path, job_id: str = "job_6b") -> Path:
    return tmp_path / "out" / job_id


def uploads(tmp_path: Path) -> Path:
    """Where the checks put local input files: the upload folder under the output base
    (``<output base>/uploads``, where the GUI saves uploads), inside the allowed roots of every
    orchestrator `run_workflow` builds."""
    return tmp_path / "out" / "uploads"
