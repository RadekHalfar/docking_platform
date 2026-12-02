"""Batch-status aggregation for the ligand tools.

Pure: no RDKit, no Meeko, no filesystem, so the rule that decides what a batch reports is
testable on the host. The receptor side has the same seam in `protein_preparer/naming.py`.

The rule exists because `"ok" if prepared else "failed"` called a batch of ten successful
when nine of them had failed (R0-76), and because a batch that fell back to Open Babel did
not deliver the Meeko-prepared ligand it was asked for.
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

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
    if total <= 0 or not prepared:
        return "failed"
    degraded = [
        entry for entry in prepared
        if entry.get("conversion_method") not in UNDEGRADED_METHODS
    ]
    if errors or degraded:
        return "partial"
    return "ok"


def empty_request_error() -> List[Dict[str, Any]]:
    """The reason an empty batch reports, so `failed` never arrives without one."""
    return [{"ligand": None, "error": "no ligand paths were given", "tool": "request"}]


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
    if not converted:
        return "failed"
    return "partial" if errors else "ok"


def skipped_pose_error(ligand_id: Any, pose_path: Any) -> Dict[str, Any]:
    """The error entry for a pose file `convert_docked_poses` cannot read (R0-76).

    Both shapes used to be a bare `continue`, so a job whose docked poses never reached
    the viewer reported `ok` with an empty `errors` list.
    """
    if not pose_path:
        reason = "the docking result carries no output_path, so there is no pose file to convert"
    else:
        reason = f"the pose file {pose_path} does not exist"
    return {"ligand_id": ligand_id, "error": reason}
