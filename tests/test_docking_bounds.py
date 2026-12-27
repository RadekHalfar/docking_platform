"""The bounded docking parameters: one checked-in config read by the runner's clamp, the GUI
form and the CLI."""

from __future__ import annotations

import pytest

from common.docking_bounds import load_bounds, read_text_numbers

BOUNDED = ("ph", "exhaustiveness", "population", "num_modes", "energy_range")


def test_the_config_names_every_bounded_parameter_with_a_usable_range():
    bounds = load_bounds()

    assert tuple(bounds.names()) == BOUNDED
    assert all(bounds.low(name) < bounds.high(name) for name in BOUNDED)


@pytest.mark.parametrize("name", BOUNDED)
def test_a_value_at_either_bound_is_no_issue_and_one_outside_names_both_bounds(name):
    bounds = load_bounds()
    low, high = bounds.low(name), bounds.high(name)

    assert bounds.issue(name, low) is None
    assert bounds.issue(name, high) is None
    for outside in (low - 1, high + 1):
        message = bounds.issue(name, outside)
        assert message and str(low) in message and str(high) in message, (outside, message)


def test_a_parameter_with_no_bounds_has_no_issue():
    """Only the five bounded parameters are refused; anything else passes through."""
    assert load_bounds().issue("cpu", 10 ** 6) is None


@pytest.mark.parametrize("value", ["8", None, float("nan"), float("inf")])
def test_a_value_that_is_not_a_finite_number_is_an_issue(value):
    assert load_bounds().issue("exhaustiveness", value) is not None


@pytest.mark.parametrize("name, value, applied", [
    ("exhaustiveness", 1000, 64),
    ("exhaustiveness", 0, 1),
    ("exhaustiveness", 8, 8),
    ("exhaustiveness", 8.7, 8),
    ("population", 1, 5),
    ("energy_range", 0.0, 0.1),
    ("energy_range", 7.5, 7.5),
])
def test_clamping_brings_a_value_into_range_and_keeps_whole_numbers_whole(name, value, applied):
    clamped = load_bounds().clamp(name, value)

    assert clamped == applied
    assert isinstance(clamped, int) is load_bounds().is_whole(name)


def test_a_bounded_number_written_as_text_is_read_as_that_number():
    parameters = {"ph": "6.5", "exhaustiveness": "16", "cpu": "4", "protein_id": "1234", "num_modes": 9}

    read_text_numbers(parameters)

    assert parameters == {"ph": 6.5, "exhaustiveness": 16, "cpu": "4", "protein_id": "1234", "num_modes": 9}


@pytest.mark.parametrize("value", ["nan", "inf", "-Infinity", "1e999", "9" * 400, "9" * 5000, "all", "", None, True, [7]])
def test_a_value_with_no_finite_number_in_text_stays_as_it_is(value):
    """JSON has no such number, so none may reach a saved Revision."""
    parameters = {"ph": value}

    read_text_numbers(parameters)

    assert parameters == {"ph": value}


@pytest.mark.parametrize("name", BOUNDED)
@pytest.mark.parametrize("value", [10 ** 400, -10 ** 400, 10 ** 5000], ids=["400 digits", "negative", "5000 digits"])
def test_a_whole_number_too_large_for_a_float_is_refused_or_clamped_like_any_other(name, value):
    """Python cannot turn such a number into a float, and cannot print the longest ones."""
    bounds = load_bounds()

    message = bounds.issue(name, value)

    assert message and str(bounds.low(name)) in message and str(bounds.high(name)) in message
    assert len(message) < 200
    assert bounds.clamp(name, value) == (bounds.high(name) if value > 0 else bounds.low(name))
