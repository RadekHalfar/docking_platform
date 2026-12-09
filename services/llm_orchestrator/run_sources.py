"""The one rule for what a run docks: the source Parameters that may be set
together, for the parser, the Session, Step 1 and both front ends.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

# The Parameters that say what is docked.
SOURCE_KEYS = ("protein_id", "protein_file", "ligand_ids", "ligand_files", "ligand_folder")

# Each source and the sources that cannot be set beside it.
CONTRADICTS: Mapping[str, Tuple[str, ...]] = {
    "protein_id": ("protein_file",),
    "protein_file": ("protein_id",),
    "ligand_ids": ("ligand_folder",),
    "ligand_files": ("ligand_folder",),
    "ligand_folder": ("ligand_files", "ligand_ids"),
}

_LIST_KEYS = ("ligand_ids", "ligand_files")
_LABELS = {
    "protein_id": "a Protein ID",
    "protein_file": "a protein file",
    "ligand_ids": "ligand IDs",
    "ligand_files": "ligand files",
    "ligand_folder": "a ligand folder",
}


class SourceError(ValueError):
    """Source Parameters that cannot be docked together: *field* ("Protein"
    or "Ligands") starts the message, *keys* are the Parameters involved."""

    def __init__(self, field: str, problem: str, keys: Tuple[str, ...]) -> None:
        super().__init__(f"{field}: {problem}")
        self.field = field
        self.problem = problem
        self.keys = keys


@dataclass(frozen=True)
class RunSources:
    """What a run docks; a source that is not set is None or an empty list."""

    protein_id: Optional[str] = None
    protein_file: Optional[str] = None
    ligand_folder: Optional[str] = None
    ligand_ids: List[str] = field(default_factory=list)
    ligand_files: List[str] = field(default_factory=list)


def _value(params: Mapping[str, Any], key: str) -> Any:
    """*key*'s value, or None when it is not set (absent, blank or empty)."""
    value = params.get(key)
    if key in _LIST_KEYS:
        entries = value if isinstance(value, (list, tuple)) else [value]
        return [e for e in entries if e is not None and str(e).strip()] or None
    return value if value is not None and str(value).strip() else None


def _named(key: str, value: Any) -> str:
    text = ", ".join(map(str, value)) if key in _LIST_KEYS else str(value)
    return f"{_LABELS[key]} ({' '.join(text.split())})"


def _repeated(ligand_ids: List[str]) -> List[str]:
    """The ligands given more than once, as first written, in order of their repeats."""
    first: Dict[str, str] = {}
    repeated: List[str] = []
    for ligand in ligand_ids:
        name = " ".join(str(ligand).split())
        key = name.casefold()
        if key in first and first[key] not in repeated:
            repeated.append(first[key])
        first.setdefault(key, name)
    return repeated


def resolve_sources(params: Mapping[str, Any]) -> RunSources:
    """The sources set in *params*. Raises SourceError when they contradict
    each other, when a ligand folder is to be co-docked, or when one ligand is
    named twice without ``co_dock`` (a co-dock call docks each repeat as one
    more copy). Whether a source is there and valid is WorkflowParser's
    concern."""
    given = {key: value for key in SOURCE_KEYS if (value := _value(params, key)) is not None}

    for kind, key in (("Protein", "protein_id"), ("Ligands", "ligand_folder")):
        others = tuple(other for other in CONTRADICTS[key] if other in given)
        if key in given and others:
            keys = (key, *others)
            raise SourceError(kind, f"both {' and '.join(_named(k, given[k]) for k in keys)} are given; use one.", keys)

    co_dock = params.get("co_dock") is True
    if co_dock and "ligand_folder" in given:
        raise SourceError(
            "Ligands",
            "a ligand folder cannot be co-docked; co-dock ligand IDs or files, or switch co-dock off.",
            ("ligand_folder", "co_dock"),
        )

    repeated = [] if co_dock else _repeated(given.get("ligand_ids", []))
    if repeated:
        each = (
            "is given more than once; switch co-dock on to dock copies together, or give it once."
            if len(repeated) == 1 else
            "are given more than once; switch co-dock on to dock copies together, or give each once."
        )
        raise SourceError("Ligands", f"{', '.join(repeated)} {each}", ("ligand_ids",))

    return RunSources(**given)


def replace_sources(current: Mapping[str, Any], updates: Mapping[str, Any]) -> Dict[str, Any]:
    """*updates* merged onto *current*, without the sources of *current* that
    a source set in *updates* contradicts."""
    replaced = {
        other for key in SOURCE_KEYS if _value(updates, key) is not None for other in CONTRADICTS[key]
    }
    return {**{k: v for k, v in current.items() if k not in replaced}, **updates}
