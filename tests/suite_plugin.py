"""The suite's own pytest hooks, imported by ``tests/conftest.py``.

Opt-in tiers: a test marked ``integration``, ``validation``, ``docker`` or ``image`` is
deselected unless that marker's name occurs in the ``-m`` expression, so a plain run, and any
``-m`` that does not name a tier, selects only the hermetic host tier.
"""

from __future__ import annotations

import re

import pytest

OPT_IN_TIERS = ("integration", "validation", "docker", "image")


def named_tiers(markexpr: str) -> set[str]:
    """The opt-in tiers whose names occur as identifiers in a ``-m`` expression."""
    return set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", markexpr or "")) & set(OPT_IN_TIERS)


def selected_tiers(config: pytest.Config) -> set[str]:
    return named_tiers(config.getoption("markexpr", ""))


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    named = selected_tiers(config)
    keep, drop = [], []
    for item in items:
        tiers = {m.name for m in item.iter_markers()} & set(OPT_IN_TIERS)
        (drop if tiers and not tiers & named else keep).append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep
