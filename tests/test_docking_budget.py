"""Unit tests for common/docking_budget.py: the per-ligand time budget and the co-dock estimate."""

import pytest

from common.docking_budget import co_dock_seconds, per_ligand_seconds


@pytest.mark.parametrize("algorithm, exhaustiveness, expected", [
    ("moldina", 8, 120),
    ("moldina", 64, 120),   # PSO ignores exhaustiveness
    ("vina", 8, 240),
    ("vina", 2, 120),       # never below the PSO budget
    ("vina", 0, 120),       # a nonsense value still budgets one unit
])
def test_per_ligand_budget(algorithm, exhaustiveness, expected):
    assert per_ligand_seconds(algorithm, exhaustiveness) == expected


@pytest.mark.parametrize("ligands, algorithm, expected", [
    (1, "moldina", 300),    # the floor: one ligand is never a long call
    (2, "moldina", 480),
    (4, "moldina", 1920),
    (16, "moldina", 30720),
    (2, "vina", 1920),      # the cube, and vina's own per-ligand budget
    (3, "vina", 6480),
])
def test_a_co_dock_budget_is_the_measured_growth(ligands, algorithm, expected):
    """The square for PSO, the cube for vina, never under the floor."""
    assert co_dock_seconds(ligands, algorithm, 8) == expected


def test_a_co_dock_budget_grows_faster_than_the_count():
    """Each added copy costs more than the last: the measured runs grew super-linearly."""
    pso = [co_dock_seconds(n, "moldina", 8) for n in range(2, 7)]
    vina = [co_dock_seconds(n, "vina", 8) for n in range(2, 7)]
    for series in (pso, vina):
        steps = [b - a for a, b in zip(series[:-1], series[1:], strict=True)]
        assert steps == sorted(steps) and steps[0] > 0


def test_vina_grows_faster_than_pso():
    assert co_dock_seconds(3, "vina", 4) > co_dock_seconds(3, "moldina", 4)


@pytest.mark.parametrize("count", [0, -1])
def test_no_ligands_is_refused(count):
    with pytest.raises(ValueError, match="at least one ligand"):
        co_dock_seconds(count, "moldina", 8)
