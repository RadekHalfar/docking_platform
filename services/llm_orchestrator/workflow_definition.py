"""Centralized workflow metadata and helpers.

This module is the source of truth for:
- the workflow Step names (the Steps as they run, with their order and
  upstream Steps, are the rows of ``step_table.DEFAULT_STEPS``)
- required parameters per step
- default workflow parameters
- parameter invalidation rules for partial reruns

The MCP service endpoints live in ``common.config``.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Tuple

from common.docking_algorithm import DEFAULT_DOCKING_ALGORITHM


WORKFLOW_STEPS: List[str] = [
    "get_input_files",
    "prepare_ligands",
    "prepare_protein",
    "dock",
    "visualize",
]


# The Docking box size both front ends offer when the request gives none
# (Angstroms): the CLI's legacy clarification and the GUI's box picker. There
# is no default centre: one that ignores the protein docks into empty space.
DEFAULT_BOX_SIZE: List[float] = [25.0, 30.0, 35.0]


class Shape(StrEnum):
    """What a Parameter's value looks like, as an LLM reply must give it."""

    TEXT = "text"
    TEXT_LIST = "text_list"
    TRIPLE = "triple"
    NUMBER = "number"
    BOOL = "bool"
    MAPPING = "mapping"


_NO_DEFAULT: Any = object()

_DOWNSTREAM = frozenset({"dock", "visualize"})
_PROTEIN = frozenset({"get_input_files", "prepare_protein"}) | _DOWNSTREAM
_LIGANDS = frozenset({"get_input_files", "prepare_ligands"}) | _DOWNSTREAM


@dataclass(frozen=True)
class ParameterSpec:
    """One Parameter: its value's ``shape``, its ``default`` (none for the
    required ones), the Steps a change of it makes stale (``steps``), whether
    an LLM update reader may set it (``llm_settable``) and the text the
    request prompt describes it with (``prompt``)."""

    name: str
    shape: Shape
    steps: FrozenSet[str]
    llm_settable: bool = False
    prompt: str = ""
    default: Any = _NO_DEFAULT

    @property
    def has_default(self) -> bool:
        return self.default is not _NO_DEFAULT


def _spec(name: str, shape: Shape, steps: FrozenSet[str], prompt: str = "", default: Any = _NO_DEFAULT) -> ParameterSpec:
    """A spec; one with prompt text is LLM-settable, and ``{default}`` in the
    text is its default."""
    return ParameterSpec(name=name, shape=shape, steps=steps, llm_settable=bool(prompt),
                         prompt=prompt.format(default=default) if default is not _NO_DEFAULT else prompt,
                         default=default)


_ALGORITHM_PROMPT = (
    'docking_algorithm ("moldina" = Moldina PSO, the default, or "vina" = AutoDock Vina Monte Carlo).\n'
    "     ONLY set this when the user names an algorithm (vina, autodock vina, monte carlo, moldina, PSO);\n"
    "     otherwise omit it."
)

#: Every Parameter, in the order the request prompt lists them: the one home of
#: the defaults, the invalidation rules, the LLM-settable fields and their prompt
#: text. Everything below is derived from it.
PARAMETERS: Mapping[str, ParameterSpec] = {spec.name: spec for spec in (
    _spec("protein_id", Shape.TEXT, _PROTEIN, "protein_id (4-character PDB ID)"),
    _spec("ligand_ids", Shape.TEXT_LIST, _LIGANDS,
          "ligand_ids (list of ligand identifiers or ligand names - CRITICAL: If user specifies multiple "
          "copies of the same ligand, you MUST duplicate the ligand ID in the array!)"),
    _spec("center", Shape.TRIPLE, _DOWNSTREAM, "center (docking box center [x, y, z])"),
    _spec("box_size", Shape.TRIPLE, _DOWNSTREAM, "box_size (docking box dimensions [x, y, z])"),
    _spec("ph", Shape.NUMBER, frozenset({"prepare_ligands", "prepare_protein"}) | _DOWNSTREAM,
          "ph (pH value, default {default})", 7.4),
    _spec("exhaustiveness", Shape.NUMBER, _DOWNSTREAM,
          'exhaustiveness (docking thoroughness, default {default}; only affects the "vina" algorithm)', 8),
    _spec("cpu", Shape.NUMBER, _DOWNSTREAM,
          'cpu (number of CPUs, default {default}; only affects the "vina" algorithm)', 1),
    _spec("population", Shape.NUMBER, _DOWNSTREAM,
          'population (PSO population, default {default}; only affects the "moldina" algorithm)', 500),
    _spec("num_modes", Shape.NUMBER, _DOWNSTREAM,
          "num_modes (number of binding poses kept per ligand, default {default})", 15),
    _spec("energy_range", Shape.NUMBER, _DOWNSTREAM,
          "energy_range (largest affinity gap from the best pose kept, kcal/mol, default {default})", 100.0),
    _spec("docking_algorithm", Shape.TEXT, _DOWNSTREAM, _ALGORITHM_PROMPT, DEFAULT_DOCKING_ALGORITHM),
    # One assembly instead of one result per ligand: a new dock and new poses.
    _spec("co_dock", Shape.BOOL, _DOWNSTREAM,
          "co_dock (true or false): whether every ligand is docked together in one box at once.", False),
    _spec("parallel", Shape.BOOL, _DOWNSTREAM, default=False),
    _spec("max_workers", Shape.NUMBER, _DOWNSTREAM, default=1),
    # Read by both preparers.
    _spec("add_hydrogens", Shape.BOOL, frozenset({"prepare_ligands", "prepare_protein"}) | _DOWNSTREAM,
          default=True),
    _spec("remove_waters", Shape.BOOL, frozenset({"prepare_protein"}) | _DOWNSTREAM, default=True),
    _spec("generate_3d", Shape.BOOL, frozenset({"prepare_ligands"}) | _DOWNSTREAM, default=True),
    _spec("optimize", Shape.BOOL, frozenset({"prepare_ligands"}) | _DOWNSTREAM, default=True),
    # Read by the download, so it changes every input file.
    _spec("formats", Shape.MAPPING, frozenset(WORKFLOW_STEPS), default={"protein": "pdb", "ligand": "sdf"}),
    # File-based inputs invalidate exactly what their ID counterparts do: a
    # swapped ligand file is fetched and prepared again before the dock.
    _spec("protein_file", Shape.TEXT, _PROTEIN, default=None),
    _spec("ligand_files", Shape.TEXT_LIST, _LIGANDS, default=None),
    _spec("ligand_folder", Shape.TEXT, _LIGANDS, default=None),
)}


DEFAULT_PARAMETERS: Dict[str, object] = {
    name: spec.default for name, spec in PARAMETERS.items() if spec.has_default
}

#: The Parameters a dock cannot run without: those with no default.
CORE_PARAMS: FrozenSet[str] = frozenset(name for name, spec in PARAMETERS.items() if not spec.has_default)

#: What an LLM update reader may set, in the table's order.
LLM_SETTABLE: Tuple[str, ...] = tuple(name for name, spec in PARAMETERS.items() if spec.llm_settable)


def llm_settable_text() -> str:
    """The LLM-settable Parameters as a prompt lists them: comma-separated."""
    return ", ".join(LLM_SETTABLE)


def scalar_settable_text() -> str:
    """The LLM-settable Parameters that hold one value (no list, no flag), comma-separated."""
    return ", ".join(name for name in LLM_SETTABLE
                     if PARAMETERS[name].shape in (Shape.TEXT, Shape.TRIPLE, Shape.NUMBER))


def request_prompt_parameters() -> str:
    """The request prompt's parameter lines: one per LLM-settable Parameter,
    then the rule for the numbers with a default, which only a value the user
    states may set."""
    lines = [f"   - {spec.prompt}" for spec in PARAMETERS.values() if spec.llm_settable]
    stated = [name for name, spec in PARAMETERS.items()
              if spec.llm_settable and spec.shape is Shape.NUMBER and spec.has_default]
    lines.append(f"   - Include {', '.join(stated)} ONLY when the user states a value for them;\n"
                 "     otherwise omit them (their defaults are filled in later).")
    return "\n".join(lines)


REQUIRED_PARAMETERS_BY_STEP: Dict[str, List[str]] = {
    "get_input_files": ["protein_id"],
    "prepare_ligands": ["ligand_ids"],
    "prepare_protein": ["protein_id"],
    "dock": ["protein_id", "ligand_ids", "center", "box_size"],
    "visualize": ["protein_id", "ligand_ids"],
}


# Local-file inputs that stand in for a required ID parameter (GUI "Local
# Files" / "Batch Processing" modes, CLI local paths) -- mirrors what
# WorkflowParser.get_parameter_issue() already accepts, so a rerun check
# doesn't report protein_id/ligand_ids "missing" for a file-based session.
REQUIRED_PARAMETER_ALTERNATIVES: Dict[str, Tuple[str, ...]] = {
    "protein_id": ("protein_file",),
    "ligand_ids": ("ligand_files", "ligand_folder"),
}


#: The Steps each Parameter's change makes stale (the table's ``steps``).
PARAM_INVALIDATION_MAP: Dict[str, FrozenSet[str]] = {name: spec.steps for name, spec in PARAMETERS.items()}

# Parameters that change no Step's output. A new parameter goes either into
# PARAM_INVALIDATION_MAP or here, deliberately: a test over DEFAULT_PARAMETERS
# and CORE_PARAMS fails while one is in neither.
PARAM_INVALIDATION_EXEMPT: FrozenSet[str] = frozenset()


STEP_LABELS: Dict[str, str] = {
    "get_input_files": "Get input files",
    "prepare_ligands": "Prepare ligands",
    "prepare_protein": "Prepare protein",
    "dock": "Run docking",
    "visualize": "Generate visualization",
}


def get_default_parameters() -> Dict[str, object]:
    """Return a deep-copied defaults dictionary safe for mutation."""
    return copy.deepcopy(DEFAULT_PARAMETERS)


def with_default_parameters(parameters: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """*parameters* the way they run: every default filled in under them.

    The one place defaults are filled for storing and diffing parameters
    (WorkflowStateManager's save/load, compute_changed_params, the Steps). A set saved
    by a version without some parameter lacks its key (e.g.
    docking_algorithm), and what it lacks is what ran -- the default.
    Filling only one side of a diff would make a missing key read as a
    change, i.e. a bogus redock plan; keeping the fill here means no call
    site can forget it.
    """
    return {**get_default_parameters(), **(parameters or {})}


def get_protein_display_name(parameters: Dict[str, Any]) -> Optional[str]:
    """Return a human-readable protein label: the local file's stem, or the PDB ID.

    A run has only one of the two (run_sources); a saved Job that holds both
    shows the file.
    """
    protein_file = parameters.get("protein_file")
    if protein_file:
        return f"{Path(protein_file).stem} (local file)"
    protein_id = parameters.get("protein_id")
    if protein_id:
        return str(protein_id)
    return None


def get_ligand_display_names(parameters: Dict[str, Any]) -> List[str]:
    """Return human-readable ligand labels: local file stems plus PDB ligand IDs.

    Unlike protein_file/protein_id, ligand_files and ligand_ids are combined (not
    mutually exclusive) at execution time (see WorkflowOrchestrator.execute_workflow),
    so the display must list both sources. ligand_folder stands alone (run_sources).
    """
    ligand_folder = parameters.get("ligand_folder")
    if ligand_folder:
        return [f"all files in {ligand_folder} (folder)"]

    names: List[str] = []
    ligand_files = parameters.get("ligand_files")
    if ligand_files:
        names.extend(f"{Path(f).stem} (local file)" for f in ligand_files)
    ligand_ids = parameters.get("ligand_ids")
    if ligand_ids:
        names.extend(str(lid) for lid in ligand_ids)
    return names
