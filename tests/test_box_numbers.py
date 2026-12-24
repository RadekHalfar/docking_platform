"""The box-number rule: a box the LLM read is kept only when the user typed its numbers."""

import pytest

from services.llm_orchestrator.box_numbers import keep_typed_boxes, typed_numbers


@pytest.mark.parametrize("text, numbers", [
    ("centre -10.7, 12.4 and 68", [-10.7, 12.4, 68.0]),
    ("dock MK1 into 1HSG at -12, 5, 3", [-12.0, 5.0, 3.0]),
    ("6lu7 with ATP", []),
    ("box 20x22x24 Å", [20.0, 22.0, 24.0]),
    ("box 20×22×24", [20.0, 22.0, 24.0]),
    ("a 20Å cube", [20.0]),
    ("1x2HSG", [1.0]),
    ("version 1.2.3", []),
    ("(10,20,30)", [10.0, 20.0, 30.0]),
])
def test_a_number_counts_only_standing_alone_with_its_sign(text, numbers):
    assert typed_numbers(text) == numbers


def test_a_box_of_typed_numbers_is_kept_in_any_order_and_notation():
    parameters = {"center": [3, -12.0, 5], "box_size": [20.0, 20, 20], "ph": 7}

    assert keep_typed_boxes("at -12, 5, 3 and box 20 20 20", parameters) == parameters


@pytest.mark.parametrize("box", [[12, 5, 3], [-12, 5, 4], [7], 3.5])
def test_a_box_with_a_number_not_typed_is_dropped_and_the_rest_kept(box):
    kept = keep_typed_boxes("at -12, 5, 3", {"center": box, "box_size": [-12, 5, 3], "ph": 7})

    assert kept == {"box_size": [-12, 5, 3], "ph": 7}


@pytest.mark.parametrize("box", [[-12, 5], [], ["x", 5], None, True, [True, 5, 3]])
def test_a_box_of_another_shape_is_left_to_the_parser_when_its_numbers_were_typed(box):
    assert keep_typed_boxes("at -12, 5, 3", {"center": box}) == {"center": box}


def test_the_parameters_given_are_left_as_they_were():
    parameters = {"center": [1, 2, 3]}

    keep_typed_boxes("no numbers", parameters)

    assert parameters == {"center": [1, 2, 3]}
