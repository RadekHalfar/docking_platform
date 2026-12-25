"""Batch-status aggregation for the ligand tools.

Pure: no RDKit, no Meeko, no filesystem, so the rule that decides what a batch reports is
testable on the host. The receptor's rule is `protein_preparer.batch_status`.

A batch is `ok` only when it delivered every ligand it was asked for, prepared by Meeko or
supplied already prepared: one failure, or one ligand that fell back to Open Babel, makes it
`partial`. The rule itself is `common.batch_status`; this module says which methods it trusts.
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Sequence

from common import batch_status as rule

#: Conversion methods that count as delivering what was asked for. `provided` is the
#: caller's explicit choice of an already-prepared file, labelled as such in the entry.
UNDEGRADED_METHODS = frozenset({"meeko", "provided"})


def batch_status(
    prepared: Sequence[Dict[str, Any]],
    errors: Sequence[Dict[str, Any]],
    total: int,
) -> str:
    """`"ok"`, `"partial"` or `"failed"` for one batch.

    - `"ok"`: every ligand was prepared by Meeko, or supplied already prepared.
    - `"partial"`: some ligand failed, or some ligand took a degraded converter.
    - `"failed"`: nothing was prepared, including an empty request -- zero work is not
      success.
    """
    return rule.batch_status(prepared, errors, total, trusted=_undegraded)


def _undegraded(entry: Mapping[str, Any]) -> bool:
    return entry.get("conversion_method") in UNDEGRADED_METHODS


def empty_request_error(argument: str, verb: str) -> List[Dict[str, Any]]:
    """The one reason an empty request reports, so `failed` never arrives without one
    (`common.batch_status.empty_request_entry`): *argument* is the empty input, *verb* what
    the Tool would have done with it."""
    return [rule.empty_request_entry([argument], verb)]


def unwritable_format_error(fmt: Any, supported: Sequence[str]) -> Dict[str, Any]:
    """The entry a pose format this service cannot write is reported with, so a caller that
    asked for it is never handed the formats it did not ask for instead."""
    return {
        "tool": "convert_docked_poses",
        "format": fmt,
        "error": f"pose format {fmt!r} is not written (written: {', '.join(supported)})",
    }


def pose_status(
    converted: Sequence[Dict[str, Any]],
    errors: Sequence[Dict[str, Any]],
) -> str:
    """The same three-way rule for `convert_docked_poses`.

    No `total` and no degraded-method clause, unlike `batch_status`: every skipped pose
    file now arrives as an error entry, so `errors` already counts the losses, and the
    Open Babel pose path writes a complete file (it loses the per-pose affinity metadata,
    which the entry's `conversion_method` discloses, not the bond orders).
    """
    return rule.batch_status(converted, errors)


def skipped_pose_error(ligand_id: Any, pose_path: Any) -> Dict[str, Any]:
    """The error entry for a pose file `convert_docked_poses` cannot read.

    Both shapes -- no `output_path`, and a path with no file behind it -- are named, so a
    job whose docked poses never reach the viewer does not report `ok`.
    """
    if not pose_path:
        reason = "the docking result carries no output_path, so there is no pose file to convert"
    else:
        reason = f"the pose file {pose_path} does not exist"
    return {"ligand_id": ligand_id, "error": reason}


def unusable_ligand_id_error(ligand_id: Any) -> Dict[str, Any]:
    """The error entry for a `ligand_id` that cannot name this entry's pose files.

    One entry's bad id is that entry's failure: without this the whole call raises and every
    other ligand's poses are lost with it.
    """
    return {"ligand_id": ligand_id,
            "error": f"not a usable file name: {ligand_id!r}, so its poses cannot be named"}
