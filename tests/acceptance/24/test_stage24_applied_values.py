"""Stage 24, EC5 (R10-13): the dock reports the values it ran with, the bounds live in one
checked-in config file that the runner, the GUI form and the CLI all read, and a saved bundle
records the applied values rather than the requested ones.

Host tier: the real runner around the stand-in binary, `common/docking_bounds.py`, and the two
front ends' parameter validation through the harness.

    python3 -m pytest tests/acceptance/24/test_stage24_applied_values.py -p no:cacheprovider
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from stage24_support import REPO, ligand_file, numbers_named

from tests import harness

pytestmark = pytest.mark.acceptance

#: EC5's four applied values.
APPLIED_FIELDS = ("exhaustiveness", "population", "num_modes", "energy_range")
#: The five bounded parameters (the four plus pH).
BOUNDED = APPLIED_FIELDS + ("ph",)

MODE_TABLE = (
    "mode |   affinity | dist from best mode\n"
    "     | (kcal/mol) | rmsd l.b.| rmsd u.b.\n"
    "-----+------------+----------+----------\n"
    "   1       -9.100          0          0\n"
)


@pytest.fixture
def bounds():
    """The checked-in bounds as `{name: (low, high)}`."""
    return harness.docking_bounds()


def _dock(tmp_path, **parameters):
    root = tmp_path / "runner"
    runner = harness.moldina_runner_printing(root, MODE_TABLE, poses=1)
    receptor = harness.receptor_with_atoms_at(root / "prepared" / "receptor.pdbqt", [(1.0, 2.0, 3.0)])
    return runner.run_moldina_docking(
        receptor_path=receptor.pdbqt,
        ligand_paths=[str(ligand_file(root / "prepared"))],
        output_dir=str(root / "docking_results"),
        center=(1.0, 2.0, 3.0), box_size=(20.0, 20.0, 20.0),
        **parameters,
    )


# ---------------------------------------------------------------------------
# EC5: the result carries the values the dock ran with
# ---------------------------------------------------------------------------

def test_the_result_carries_the_four_values_after_clamping(tmp_path, bounds):
    """EC5: "`run_docking`'s result carries the values the dock ran with, after clamping:
    `exhaustiveness`, `population`, `num_modes` and `energy_range`" (today they are only
    logged and written to `parameters_<run_id>.txt`)."""
    far_above = {name: bounds[name][1] * 10 for name in APPLIED_FIELDS}

    result = _dock(tmp_path, **far_above)

    applied = result["applied"]
    assert set(applied) == set(APPLIED_FIELDS), applied
    assert applied == {name: bounds[name][1] for name in APPLIED_FIELDS}, applied


def test_a_request_inside_the_bounds_is_reported_as_it_was_asked_for(tmp_path, bounds):
    """EC5: the field reports what ran, so an untouched request reads back unchanged."""
    asked = {"exhaustiveness": 8, "population": 500, "num_modes": 15, "energy_range": 100.0}

    result = _dock(tmp_path, **asked)

    assert result["applied"] == asked, result["applied"]
    assert all(bounds[name][0] <= value <= bounds[name][1] for name, value in asked.items())


def test_a_request_below_the_lower_bound_is_reported_at_the_bound(tmp_path, bounds):
    """EC5: clamping happens at both ends, and both ends are reported."""
    result = _dock(tmp_path, exhaustiveness=0, population=1, num_modes=0, energy_range=0.0)

    assert result["applied"] == {name: bounds[name][0] for name in APPLIED_FIELDS}, result["applied"]


def test_the_applied_values_are_the_ones_written_into_the_runs_parameters_file(tmp_path, bounds):
    """Q1: the reported values and the ones the run really used (its `parameters_<run_id>.txt`)
    are the same numbers, so the new field cannot drift from the command."""
    result = _dock(tmp_path, exhaustiveness=bounds["exhaustiveness"][1] * 10)

    text = Path(result["parameters_file"]).read_text(encoding="utf-8")

    assert str(result["applied"]["exhaustiveness"]) in text, text
    assert result["applied"]["exhaustiveness"] == bounds["exhaustiveness"][1]


# ---------------------------------------------------------------------------
# EC5: one checked-in config file, read by all three
# ---------------------------------------------------------------------------

def test_the_bounds_live_in_one_checked_in_config_file_under_common(bounds):
    """EC5: "The bounds (those four and pH) are read from one checked-in config file under
    `common/`"."""
    path = REPO / "common" / "docking_bounds.json"

    assert path.is_file(), f"{path} is not checked in"
    text = path.read_text(encoding="utf-8")
    json.loads(text)

    assert [name for name in BOUNDED if name not in text] == [], text
    assert set(bounds) == set(BOUNDED), sorted(bounds)
    assert all(low < high for low, high in bounds.values()), bounds


def test_the_runner_keeps_no_copy_of_the_numbers(bounds):
    """EC5: "no copy of the numbers is left in code" — the runner's own bound constants are
    gone, and its clamp follows the config file (the two checks above)."""
    import services.moldina_runner as runner_module

    leftovers = [name for name in ("_POPULATION_BOUNDS", "_EXHAUSTIVENESS_BOUNDS",
                                  "_NUM_MODES_BOUNDS", "_ENERGY_RANGE_BOUNDS")
                 if hasattr(runner_module, name)]

    assert leftovers == []


@pytest.mark.parametrize("name", BOUNDED)
def test_a_value_inside_the_bounds_is_no_issue_and_one_outside_names_the_bounds(name, bounds):
    """EC5's public interface: `DockingBounds.issue(name, value)` is None inside the bounds and
    a message naming them outside."""
    from common.docking_bounds import load_bounds

    low, high = bounds[name]
    rule = load_bounds()

    assert rule.issue(name, low) is None
    assert rule.issue(name, high) is None
    for outside in (low - 1, high + 1):
        message = rule.issue(name, outside)
        assert message, (name, outside)
        assert str(low) in message and str(high) in message, message


# ---------------------------------------------------------------------------
# EC5: the GUI form and the CLI
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("field, key, label", [
    ("ph", "param_ph", "pH"),
    ("exhaustiveness", "param_exhaustiveness", "Exhaustiveness"),
])
def test_the_form_refuses_an_out_of_range_value_and_names_the_bounds(bounds, field, key, label):
    """EC5: "The GUI form ... refuse[s] an out-of-range pH or exhaustiveness and name[s] the
    bounds." Today the form takes any finite number and the runner clamps it silently."""
    from ui.core.form import FormError

    low, high = bounds[field]

    with pytest.raises(FormError) as raised:
        harness.form_params(**{key: str(high + 1)})

    assert raised.value.field == label, raised.value.field
    assert str(low) in str(raised.value) and str(high) in str(raised.value), str(raised.value)


@pytest.mark.parametrize("field, key", [("ph", "param_ph"), ("exhaustiveness", "param_exhaustiveness")])
def test_the_form_takes_a_value_at_the_bound(bounds, field, key):
    """EC5: the bounds are inclusive, so the form must not refuse the limit itself."""
    low, high = bounds[field]

    params = harness.form_params(**{key: str(high)})

    assert float(params[field]) == float(high), params[field]
    assert low <= float(params[field]) <= high


@pytest.mark.parametrize("field", ["ph", "exhaustiveness"])
def test_the_cli_refuses_an_out_of_range_value_and_names_the_bounds(bounds, field):
    """EC5: "and the CLI" — the CLI's parameter validation reads the same config and names the
    same bounds."""
    low, high = bounds[field]

    refused, prompt = harness.cli_parameter_issues({field: high + 1})

    assert field in refused, refused
    assert str(low) in prompt and str(high) in prompt, prompt


@pytest.mark.parametrize("field", ["ph", "exhaustiveness"])
def test_the_cli_accepts_a_value_inside_the_bounds(bounds, field):
    """EC5: the refusal is about the bounds and not about the parameter."""
    low, high = bounds[field]

    refused, _prompt = harness.cli_parameter_issues({field: (low + high) / 2})

    assert field not in refused, refused


# ---------------------------------------------------------------------------
# EC5: the saved bundle
# ---------------------------------------------------------------------------

def test_the_saved_bundle_records_the_applied_values(tmp_path, bounds):
    """EC5: "The saved bundle's metadata records the applied values from the result:
    `exhaustiveness: 1000` cannot be saved as 1000 for a dock that ran at 64.\""""
    high = bounds["exhaustiveness"][1]
    asked = 1000

    metadata = harness.saved_bundle_metadata(
        tmp_path,
        parameters={"exhaustiveness": asked, "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]},
        applied={"exhaustiveness": high, "population": 500, "num_modes": 15, "energy_range": 100.0},
    )

    recorded = numbers_named(metadata, "exhaustiveness")
    assert recorded, metadata
    assert high in recorded, recorded
    assert asked not in recorded, recorded


def test_a_bundle_of_a_dock_inside_the_bounds_records_the_same_number(tmp_path):
    """EC5: nothing changes for a run that was never clamped."""
    metadata = harness.saved_bundle_metadata(
        tmp_path,
        parameters={"exhaustiveness": 8, "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]},
        applied={"exhaustiveness": 8, "population": 500, "num_modes": 15, "energy_range": 100.0},
    )

    assert set(numbers_named(metadata, "exhaustiveness")) == {8}, metadata
