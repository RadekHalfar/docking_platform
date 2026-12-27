"""The range each bounded docking parameter is accepted in, from one checked-in config.

``common/docking_bounds.json`` is the one home of the numbers. The docking runner clamps a
request to them and reports what it applied; the GUI form and the CLI refuse a value outside
them and name the bounds, so a user never saves a run under a number the dock did not use.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Union

from common.utils import is_finite_number

Number = Union[int, float]

#: The search numbers a dock reports as applied, in the order a result's ``applied`` lists them.
APPLIED_PARAMS = ("exhaustiveness", "population", "num_modes", "energy_range")

CONFIG_PATH = Path(__file__).with_name("docking_bounds.json")


@dataclass(frozen=True)
class Bound:
    """One parameter's range; ``whole`` marks a parameter that takes whole numbers only."""

    low: Number
    high: Number
    whole: bool


@dataclass(frozen=True)
class DockingBounds:
    """The bounded parameters, read from the config."""

    bounds: Mapping[str, Bound]

    def names(self) -> Iterable[str]:
        """Every bounded parameter, in the config's order."""
        return tuple(self.bounds)

    def low(self, name: str) -> Number:
        return self.bounds[name].low

    def high(self, name: str) -> Number:
        return self.bounds[name].high

    def is_whole(self, name: str) -> bool:
        return self.bounds[name].whole

    def issue(self, name: str, value: Any) -> Optional[str]:
        """None when *value* is inside *name*'s bounds, else a message naming both bounds.
        A parameter the config does not bound has no issue."""
        bound = self.bounds.get(name)
        if bound is None:
            return None
        if not is_finite_number(value):
            return f"{name} must be a number between {bound.low} and {bound.high}"
        if not bound.low <= value <= bound.high:
            return f"{name} must be between {bound.low} and {bound.high} (got {value})"
        return None

    def clamp(self, name: str, value: Number) -> Number:
        """*value* brought into *name*'s bounds; a whole-number parameter stays whole. A
        parameter the config does not bound is returned unchanged."""
        bound = self.bounds.get(name)
        if bound is None:
            return value
        if bound.whole:
            return max(int(bound.low), min(int(value), int(bound.high)))
        # A whole number is compared before it becomes a float, which cannot hold the largest ones.
        number = value if isinstance(value, int) else float(value)
        return float(max(bound.low, min(number, bound.high)))


def load_bounds(path: Path = CONFIG_PATH) -> DockingBounds:
    """The bounds as *path* states them."""
    document: Dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return DockingBounds({
        name: Bound(low=entry["low"], high=entry["high"], whole=bool(entry["whole"]))
        for name, entry in document["bounds"].items()
    })


def _number_from_text(text: str) -> Union[Number, str]:
    """The number *text* writes out, whole when it is written whole, else *text* itself. Text
    with no finite value ("nan") is no number here: JSON has none."""
    try:
        number = float(text)
    except ValueError:
        return text
    if not math.isfinite(number):
        return text
    try:
        return int(text)
    except ValueError:
        return number


def read_text_numbers(parameters: Dict[str, Any]) -> None:
    """Replace each bounded parameter in *parameters* that is written as text, as an LLM may
    write it ("16"), with its number: ``DockingBounds.issue`` takes numbers only. Text that is
    no finite number stays, for ``issue`` to report."""
    for name in load_bounds().names():
        value = parameters.get(name)
        if isinstance(value, str):
            parameters[name] = _number_from_text(value)
