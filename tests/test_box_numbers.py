"""The box-number rule: a box the LLM read is kept only when the user typed its numbers."""

import pytest

from services.llm_orchestrator.box_numbers import (
    WORDS_PATH,
    keep_typed_boxes,
    load_parameter_words,
    names_parameter,
    typed_numbers,
)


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


# ---------------------------------------------------------------------------
# names_parameter: whether a text asks for one Parameter
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text, name", [
    ("CENTRE 13 22.5 5.5", "center"),
    ("Box Size 20 20 20", "box_size"),
    ("set box_size to 20 20 20", "box_size"),
    ("set box size to 20 20 20", "box_size"),
    ("use ph 6.5", "ph"),
    ("remove_waters false", "remove_waters"),
    ("remove waters false", "remove_waters"),
])
def test_a_parameter_is_named_by_its_table_name_or_an_everyday_word_of_its_own(text, name):
    assert names_parameter(text, name) is True


@pytest.mark.parametrize("text, name", [
    ("", "center"),
    ("20 20 20", "box_size"),
    ("recentering the protein", "center"),      # inside a longer word
    ("oversized", "box_size"),
    ("box size 20 20 20", "ph"),                # a key with no everyday word of its own
    ("the centre is 13 22.5 5.5", "ph"),
])
def test_a_text_that_does_not_ask_for_the_parameter_does_not_name_it(text, name):
    assert names_parameter(text, name) is False


@pytest.mark.parametrize("text", [
    "box center 13 22.5 5.5",
    "docking box center 13 22.5 5.5",
    "the centre of the box",
    "box centre 13 22.5 5.5",
    "box  center 13 22.5 5.5",
    "box\ncenter 13 22.5 5.5",
])
def test_a_box_word_that_only_qualifies_the_centre_names_the_centre_alone(text):
    """The deterministic centre question is itself worded "docking box center", so an answer
    that echoes it must not set the box size."""
    assert names_parameter(text, "center") is True
    assert names_parameter(text, "box_size") is False


def test_a_box_named_beside_a_qualified_centre_is_still_named():
    assert names_parameter("the center of the box is 13 22.5 5.5, box size 20 20 20", "box_size") is True


def test_a_parameter_the_table_does_not_hold_is_never_named():
    assert names_parameter("seed 42", "seed") is False


def test_the_words_live_in_the_checked_in_config():
    """The per-key vocabulary is config, not a constant beside the function
    (`services/llm_orchestrator/parameter_words.json` is its one home)."""
    words = load_parameter_words()

    assert WORDS_PATH.name == "parameter_words.json" and WORDS_PATH.exists()
    assert "centre" in words.words["center"] and "box" in words.words["box_size"]
    assert any("box" in phrase for phrase in words.qualifiers["box_size"])
