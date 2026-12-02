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
