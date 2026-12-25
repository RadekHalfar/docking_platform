"""The one reader of a Step's result -- its status, and every problem it names -- and of how a
whole run ended.

The tool services decide a result's ``status`` (``common.batch_status``); this module never
re-decides it. It turns the fields a result carries -- ``errors``, a prepared entry's
``fallback_reason``, ``failed_ligands``, ``name_resolutions``, ``input_renames`` -- into one
plain line each, so the orchestrator's Step messages, the GUI and the CLI tell the user the
same thing from the same function.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePath
from typing import Any, List, Mapping, Optional, Tuple

from common.batch_status import FAILED, OK, PARTIAL
from services.llm_orchestrator.workflow_definition import STEP_LABELS, WORKFLOW_STEPS

#: Statuses that are fine on their own (a skipped Step had nothing to do).
_FINE = frozenset({OK, "skipped"})

#: The list of prepared entries in each Step's result, whose ``fallback_reason`` is named.
_ENTRIES_KEY = {"prepare_ligands": "prepared_ligands", "prepare_protein": "prepared_proteins"}


@dataclass(frozen=True)
class StepOutcome:
    """What one Step's result means for the user."""

    step: str
    status: str
    notes: Tuple[str, ...]

    @property
    def ok(self) -> bool:
        """True when the Step delivered everything and has nothing to report."""
        return self.status in _FINE and not self.notes


def _list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else []


def _subject(entry: Mapping[str, Any]) -> str:
    """Who an error entry is about: a ligand or protein id, or the stem of its input path."""
    for key in ("ligand_id", "id"):
        if isinstance(entry.get(key), str) and entry[key]:
            return entry[key]
    for key in ("ligand", "protein", "input_path", "ligand_path"):
        if isinstance(entry.get(key), str) and entry[key]:
            return PurePath(entry[key]).stem
    return "?"


def _error_line(entry: Any) -> str:
    if isinstance(entry, Mapping):
        return f"{_subject(entry)}: {entry.get('error') or 'unknown error'}"
    return str(entry)


def _download_notes(result: Mapping[str, Any]) -> List[str]:
    # A request with nothing to download reports its own failure in `errors`.
    notes = [_error_line(entry) for entry in _list(result.get("errors"))]
    notes += [
        f"{_subject(entry)}: {entry.get('error') or 'unknown error'} -- not docked"
        for entry in _list(result.get("failed_ligands")) if isinstance(entry, Mapping)
    ]
    notes += [
        f"'{entry.get('query')}' was resolved to the component {entry.get('component_id')}"
        for entry in _list(result.get("name_resolutions")) if isinstance(entry, Mapping)
    ]
    notes += [
        f"{entry.get('source')} is docked as {entry.get('ligand_id')}: another input already "
        f"uses the name {entry.get('renamed_from')}"
        for entry in _list(result.get("input_renames")) if isinstance(entry, Mapping)
    ]
    return notes


def _preparation_notes(step: str, result: Mapping[str, Any]) -> List[str]:
    notes = [_error_line(entry) for entry in _list(result.get("errors"))]
    for entry in _list(result.get(_ENTRIES_KEY[step])):
        if isinstance(entry, Mapping) and entry.get("fallback_reason"):
            notes.append(
                f"{_subject(entry)}: prepared by the fallback ({entry.get('conversion_method')}, "
                f"charges: {entry.get('charges')}) because {entry['fallback_reason']}"
            )
    return notes


def _dock_notes(result: Mapping[str, Any]) -> List[str]:
    failed = [entry for entry in _list(result.get("failed_ligands")) if isinstance(entry, Mapping)]
    if failed:  # each failure is also in errors as a string; name it once
        return [f"{_error_line(entry)} -- not docked" for entry in failed]
    return [str(error) for error in _list(result.get("errors"))]


def interpret_step(step: str, result: Optional[Mapping[str, Any]]) -> StepOutcome:
    """The :class:`StepOutcome` of *step*'s *result* (a tool result as the orchestrator stores it).

    A result without a ``status`` (written before statuses existed) reads as ``ok``. A result that
    is not ``ok`` but names no problem still gets one line, so the user is always told.
    """
    if not isinstance(result, Mapping):
        return StepOutcome(step=step, status=OK, notes=())
    raw_status = result.get("status")
    status = raw_status if isinstance(raw_status, str) else OK
    if step == "get_input_files":
        notes = _download_notes(result)
    elif step in _ENTRIES_KEY:
        notes = _preparation_notes(step, result)
    elif step == "dock":
        notes = _dock_notes(result)
    else:  # visualize: the pose conversion's errors
        notes = [_error_line(entry) for entry in _list(result.get("errors"))]
    if not notes and status in (PARTIAL, FAILED):
        notes = [f"the tool reported {status} without naming why"]
    return StepOutcome(step=step, status=status, notes=tuple(notes))


def outcome_notes(results: Optional[Mapping[str, Any]]) -> List[str]:
    """Every note of a ``workflow_results`` dict, as "<Step label>: <note>" lines in Workflow order.

    Empty for None, for a run without per-Step results, and for a run with nothing to report.
    """
    steps = (results or {}).get("results") if isinstance(results, Mapping) else None
    if not isinstance(steps, Mapping):
        return []
    return [
        f"{STEP_LABELS[step]}: {note}"
        for step in WORKFLOW_STEPS if step in steps
        for note in interpret_step(step, steps[step]).notes
    ]


class RunVerdict(StrEnum):
    """How a run ended."""

    COMPLETED = "completed"
    COMPLETED_WITH_WARNINGS = "completed_with_warnings"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def completed(self) -> bool:
        return self in (RunVerdict.COMPLETED, RunVerdict.COMPLETED_WITH_WARNINGS)


@dataclass(frozen=True)
class RunOutcome:
    """How a run ended, for a front end to word: ``notes`` are the run's
    :func:`outcome_notes` however it ended, ``errors`` why it did not complete
    (always at least one line for a failed run)."""

    verdict: RunVerdict
    notes: Tuple[str, ...] = ()
    errors: Tuple[str, ...] = ()


def run_outcome(results: Optional[Mapping[str, Any]], error: Optional[str] = None) -> RunOutcome:
    """The :class:`RunOutcome` of a run that returned *results* (None: nothing) and, if it
    raised, *error*. A completed run is completed, whatever *error* says."""
    notes = tuple(outcome_notes(results))
    status = None if results is None else results.get("status")
    listed = () if results is None else tuple(str(e) for e in _list(results.get("errors")))
    if status == "completed":
        return RunOutcome(RunVerdict.COMPLETED_WITH_WARNINGS if notes else RunVerdict.COMPLETED, notes)
    if error:
        return RunOutcome(RunVerdict.FAILED, notes, (error,))
    if status == "cancelled":
        return RunOutcome(RunVerdict.CANCELLED, notes, listed)
    if status == "failed":
        return RunOutcome(RunVerdict.FAILED, notes, listed or ("unknown error",))
    why = "the run ended without a result." if results is None else f"the run ended with status {status!r}."
    return RunOutcome(RunVerdict.FAILED, notes, (why,))


def copies_text(ligand_ids: Any) -> Optional[str]:
    """The ligands of a co-docked assembly in words -- each once, in first-appearance order,
    a repeated one with its count: ``"ATP ×2"``, ``"HEM, ATP ×2"``. None when *ligand_ids* is
    not a non-empty list."""
    if not isinstance(ligand_ids, list) or not ligand_ids:
        return None
    counts: dict = {}
    for ligand in ligand_ids:
        counts[str(ligand)] = counts.get(str(ligand), 0) + 1
    return ", ".join(ligand if n == 1 else f"{ligand} ×{n}" for ligand, n in counts.items())


def dock_entry_label(entry: Mapping[str, Any]) -> str:
    """How a dock result entry is named to a reader: its ``ligand_id`` for one ligand, and the
    copies it holds for a co-docked assembly (``"ATP ×2, co-docked"``), built from the entry's
    own ``ligand_ids`` -- the one place this wording lives, for the Results view, the step
    summary and the Comparison warning."""
    if entry.get("affinity_scope") == "assembly":
        copies = copies_text(entry.get("ligand_ids"))
        if copies is not None:
            return f"{copies}, co-docked"
    ligand_id = entry.get("ligand_id")
    return "" if ligand_id is None else str(ligand_id)
