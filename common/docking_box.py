"""The Docking box rule: what a valid ``center`` and ``box_size`` are.

Shared by the orchestrator's parser (which marks a bad value invalid and asks
again) and ``moldina-runner`` (which refuses it before writing anything), so
the two ends accept exactly the same boxes. A vector is a list or tuple of
exactly three finite numbers; a bool is not a number here although Python
counts it as an ``int``. A box size is also strictly positive. Upper bounds
are not checked here.
"""
from __future__ import annotations

from typing import Any, Iterable, Optional, Tuple

from common.utils import is_finite_number

Vector = Tuple[float, float, float]


def _vector_issue(value: Any) -> Optional[str]:
    if not isinstance(value, (list, tuple)):
        return f"expected a list of 3 numbers, got {type(value).__name__}"
    if len(value) != 3:
        return f"expected 3 numbers, got {len(value)}"
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return f"{item!r} is not a number"
        if not is_finite_number(item):
            # A whole number this large is hundreds of digits long, so it is not repeated.
            return "a number is too large" if isinstance(item, int) else f"{item!r} is not a finite number"
    return None


def center_issue(value: Any) -> Optional[str]:
    """None if *value* is a valid box center, else a short reason."""
    return _vector_issue(value)


def box_size_issue(value: Any) -> Optional[str]:
    """None if *value* is a valid box size, else a short reason."""
    issue = _vector_issue(value)
    if issue is None and any(item <= 0 for item in value):
        issue = f"every size must be greater than 0, got {list(value)}"
    return issue


def require_docking_box(center: Any, box_size: Any) -> Tuple[Vector, Vector]:
    """Both vectors as float triples; ValueError naming the bad field."""
    for name, issue in (("center", center_issue(center)), ("box_size", box_size_issue(box_size))):
        if issue is not None:
            raise ValueError(f"{name}: {issue}")
    cx, cy, cz = (float(v) for v in center)
    sx, sy, sz = (float(v) for v in box_size)
    return (cx, cy, cz), (sx, sy, sz)


def box_holds_any(center: Vector, box_size: Vector, coords: Iterable[Vector]) -> bool:
    """Whether the box at *center* with *box_size* holds at least one of *coords*; an atom on
    a face counts as inside."""
    low = [c - s / 2 for c, s in zip(center, box_size, strict=True)]
    high = [c + s / 2 for c, s in zip(center, box_size, strict=True)]
    return any(all(lo <= value <= hi for lo, value, hi in zip(low, point, high, strict=True))
               for point in coords)
