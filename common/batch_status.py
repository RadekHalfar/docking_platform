"""The one rule that turns a tool's batch into ``ok``, ``partial`` or ``failed``, and the one
refusal of a request with nothing in it.

Pure (no filesystem, no chemistry), so every tool service and every consumer can share it:
ligand preparation and pose conversion (`services/ligand_preparer/status.py`), receptor
preparation (`services/protein_preparer`), docking (`services/moldina_runner`), and the
redocking tool. Each producer says which delivered items count as trustworthy; the rule itself
is the same for all of them.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Mapping, Optional, Sequence

OK = "ok"
PARTIAL = "partial"
FAILED = "failed"

#: Statuses whose output a caller can go on with: everything, or some of it, was delivered.
USABLE_STATUSES = frozenset({OK, PARTIAL})


def batch_status(
    delivered: Sequence[Mapping[str, Any]],
    errors: Sequence[Any],
    total: Optional[int] = None,
    trusted: Optional[Callable[[Mapping[str, Any]], bool]] = None,
) -> str:
    """``ok``, ``partial`` or ``failed`` for one batch.

    - ``failed``: nothing was delivered, or nothing was asked for (*total* of 0 or less) --
      zero work is not success. A request with nothing in it is that case, and carries
      :func:`empty_request_entry` as its one reason.
    - ``ok``: nothing failed, and every delivered item passes *trusted* (every item does
      when *trusted* is None).
    - ``partial``: anything in between: an error, or an item delivered by a degraded method.

    *total* is the number of items asked for; None when the request has no size of its own
    (pose conversion, whose losses all arrive as *errors*).
    """
    if (total is not None and total <= 0) or not delivered:
        return FAILED
    if errors:
        return PARTIAL
    if trusted is not None and not all(trusted(entry) for entry in delivered):
        return PARTIAL
    return OK


def empty_request_entry(arguments: Sequence[str], verb: str) -> Dict[str, Any]:
    """The one entry a request with nothing in it is refused with: *arguments* are the inputs
    that are empty and *verb* what the Tool would have done with them. ``tool: "request"`` tells
    a caller this is the request's own failure and not one item's.

    Every Tool answers an empty request the same way: ``failed`` carrying exactly this entry.
    ``run_docking`` is the one that refuses instead (``-32000`` naming ``ligand_paths``), since
    its result has no ``failed`` status and a dock with no ligand has nothing to report on.
    """
    named = " and ".join(arguments)
    is_are = "is" if len(arguments) == 1 else "are"
    return {"tool": "request", "error": f"nothing to {verb}: {named} {is_are} empty"}


def is_usable(status: object) -> bool:
    """True when a result with *status* delivered something to go on with (``ok``/``partial``)."""
    return isinstance(status, str) and status in USABLE_STATUSES
