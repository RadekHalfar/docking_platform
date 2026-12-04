"""Tests for the Docking box rule shared by the parser and moldina-runner."""

from __future__ import annotations

import math
from unittest.mock import patch

import pytest

from common.docking_box import box_size_issue, center_issue, require_docking_box
from services.llm_orchestrator.workflow_parser import WorkflowParser


@pytest.mark.parametrize("value", [
    [math.nan, 0, 0], [0, math.inf, 0], [False, 0, 0], ["1", 0, 0], [1, 2], [1, 2, 3, 4], "1,2,3", None,
])
def test_a_center_must_be_three_finite_numbers(value):
    assert center_issue(value) is not None
    assert WorkflowParser().validate_coordinates(value) is False


def test_a_negative_or_zero_center_is_a_place_not_a_size():
    assert center_issue([-5, 0, 1]) is None
    assert box_size_issue([-5, 0, 1]) is not None
    assert WorkflowParser().validate_box_size([-5, 0, 1]) is False
    assert WorkflowParser().validate_box_size([25, 30, 35]) is True


def test_require_docking_box_names_the_bad_field():
    with pytest.raises(ValueError, match="^box_size"):
        require_docking_box([1, 2, 3], [20, 0, 20])
    assert require_docking_box((1, 2, 3), [20, 20, 20]) == ((1.0, 2.0, 3.0), (20.0, 20.0, 20.0))


def test_the_runner_refuses_a_bad_box_before_creating_output_dir(tmp_path):
    from services.moldina_runner import MoldinaRunner

    with patch("services.moldina_runner.platform.system", return_value="Linux"):
        runner = MoldinaRunner(cache_dir=str(tmp_path / "cache"), moldina_path=str(tmp_path / "moldina"))
    out = tmp_path / "out"

    with pytest.raises(ValueError, match="center"):
        runner.run_moldina_docking(str(tmp_path / "r.pdbqt"), [str(tmp_path / "l.pdbqt")], str(out),
                                   center=[1, 2], box_size=[20, 20, 20])
    assert not out.exists()


@pytest.mark.parametrize("value", [[math.nan, 1, 1], [True, 1, 1], [1, 2], None])
def test_a_box_size_must_be_three_finite_numbers_too(value):
    assert box_size_issue(value) is not None
    assert WorkflowParser().validate_box_size(value) is False


def test_a_box_size_below_one_angstrom_is_still_a_size():
    assert box_size_issue([0.5, 0.5, 0.5]) is None


def test_the_reasons_name_the_problem():
    assert center_issue("1,2,3") == "expected a list of 3 numbers, got str"
    with pytest.raises(ValueError, match=r"^center: expected 3 numbers, got 2$"):
        require_docking_box([1, 2], [20, 20, 20])
