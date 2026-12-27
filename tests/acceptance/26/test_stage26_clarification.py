"""Stage 26, EC1-EC4: a clarification answer changes only the Parameter it names.

The CLI's hybrid clarification loop is driven end to end through Stage 12's scripted `main()`
(`cli`): the LLM is a `FakeLLMClient` whose reply to each answer is the leak the defect report
recorded, the answers are typed in turn, and the Parameters the Job keeps are read from its
Revisions (`saved_parameters`). Each run ends with `n` at the confirmation, so nothing docks.

EC4 calls the four LLM readers directly: the filter belongs to the loop, which is the only place
that knows which Parameter was asked for, so the readers must still hand back every table key
their reply holds.

    python3 -m pytest tests/acceptance/26/test_stage26_clarification.py -p no:cacheprovider
"""

from __future__ import annotations

import json

import pytest
from stage26_support import (
    DOWN,
    EXECUTE_PROMPT,
    SPARE,
    cli,
    saved_parameters,
    updates_reply,
    workflow_reply,
)

from services.llm_orchestrator import (
    WorkflowParser,
    extract_updates_from_command_with_llm,
    extract_updates_with_llm,
    parse_followup_with_llm,
    parse_workflow_with_llm,
)
from services.llm_orchestrator.llm_fake import FakeLLMClient

pytestmark = pytest.mark.acceptance

CENTER = [13.0, 22.5, 5.5]
BOX = [20.0, 20.0, 20.0]
#: A request with no Docking box, so the loop asks for the centre first.
NO_BOX_REQUEST = "Download 6lu7 and ATP, prepare and dock"


# ---------------------------------------------------------------------------
# EC1-EC3: what one answer changes
# ---------------------------------------------------------------------------

def test_an_answer_to_the_center_question_leaves_the_box_size_unset(monkeypatch, tmp_path):
    """EC1, the recorded defect (`.scratch/stage23-findings/issues/06`) as a regression test:
    asked for the centre and answered `13 22.5 5.5`, the loop sets `center`, leaves `box_size`
    missing and asks for it next instead of filling it with the centre's numbers."""
    out = tmp_path / "out"
    questions: list = []

    cli(monkeypatch, out, "--clarification-mode", "hybrid", NO_BOX_REQUEST,
        replies=[workflow_reply(protein_id="6LU7", ligand_ids=["ATP"]),
                 DOWN, updates_reply(center=CENTER, box_size=CENTER),
                 DOWN, updates_reply(box_size=BOX), *SPARE],
        answers=["13 22.5 5.5", "20 20 20", "n"], asked=questions)

    assert "center" in questions[0].lower(), questions
    assert "box size" in questions[1].lower(), questions
    parameters = saved_parameters(out)
    assert parameters["center"] == CENTER
    assert parameters["box_size"] == BOX


def test_an_answer_to_the_box_question_leaves_the_center_as_it_was(monkeypatch, tmp_path):
    """EC1 the other way round, and EC3's "the target key is never filtered": asked for the box
    size and answered `20 20 20`, the loop sets `box_size` and keeps the centre the request
    gave."""
    out = tmp_path / "out"
    questions: list = []

    cli(monkeypatch, out, "--clarification-mode", "hybrid", "dock ATP into 6lu7 at center 13 22.5 5.5",
        replies=[workflow_reply(protein_id="6LU7", ligand_ids=["ATP"], center=CENTER),
                 DOWN, updates_reply(box_size=BOX, center=BOX), *SPARE],
        answers=["20 20 20", "n"], asked=questions)

    assert "box size" in questions[0].lower(), questions
    parameters = saved_parameters(out)
    assert parameters["center"] == CENTER
    assert parameters["box_size"] == BOX


@pytest.mark.parametrize("answer", ["center 13 22.5 5.5, box size 20 20 20",
                                    "13 22.5 5.5 and a box of 20 20 20"])
def test_an_answer_that_names_both_keys_sets_each_to_its_own_numbers(monkeypatch, tmp_path, answer):
    """EC2: an answer that names the box as well as the centre still sets both, each to the
    numbers it gave, and the loop asks nothing more. The second answer names the box by its
    everyday word alone, which the Public interface's `names_parameter` reads too."""
    out = tmp_path / "out"
    questions: list = []

    cli(monkeypatch, out, "--clarification-mode", "hybrid", NO_BOX_REQUEST,
        replies=[workflow_reply(protein_id="6LU7", ligand_ids=["ATP"]),
                 DOWN, updates_reply(center=CENTER, box_size=BOX), *SPARE],
        answers=[answer, "n"], asked=questions)

    assert EXECUTE_PROMPT in questions[1], questions
    parameters = saved_parameters(out)
    assert (parameters["center"], parameters["box_size"]) == (CENTER, BOX)


def test_an_answer_that_echoes_the_center_question_sets_the_center_alone(monkeypatch, tmp_path):
    """EC2's second sentence: an answer whose box word only qualifies the centre
    (`box center 13 22.5 5.5`) sets the centre alone. The question the loop asks is itself worded
    "Please provide docking box center", so this is the answer a user is most likely to type."""
    out = tmp_path / "out"
    questions: list = []

    cli(monkeypatch, out, "--clarification-mode", "hybrid", NO_BOX_REQUEST,
        replies=[workflow_reply(protein_id="6LU7", ligand_ids=["ATP"]),
                 DOWN, updates_reply(center=CENTER, box_size=CENTER),
                 DOWN, updates_reply(box_size=BOX), *SPARE],
        answers=["box center 13 22.5 5.5", "20 20 20", "n"], asked=questions)

    assert "docking box center" in questions[0].lower(), questions
    assert "box size" in questions[1].lower(), questions
    parameters = saved_parameters(out)
    assert parameters["center"] == CENTER
    assert parameters["box_size"] == BOX


def test_the_key_the_loop_asked_for_is_set_by_an_answer_that_names_no_key(monkeypatch, tmp_path):
    """EC3: `6lu7` answered to the protein question sets `protein_id`, although the answer names
    no Parameter at all, and the box the request typed is untouched."""
    out = tmp_path / "out"
    questions: list = []

    cli(monkeypatch, out, "--clarification-mode", "hybrid",
        "prepare and dock ATP with center 13 22.5 5.5 and box size 20 20 20",
        replies=[workflow_reply(ligand_ids=["ATP"], center=CENTER, box_size=BOX),
                 DOWN, updates_reply(protein_id="6lu7"), *SPARE],
        answers=["6lu7", "n"], asked=questions)

    assert "protein" in questions[0].lower(), questions
    assert EXECUTE_PROMPT in questions[1], questions
    parameters = saved_parameters(out)
    assert parameters["protein_id"].lower() == "6lu7"
    assert (parameters["center"], parameters["box_size"]) == (CENTER, BOX)


# ---------------------------------------------------------------------------
# Public interface 1: names_parameter
# ---------------------------------------------------------------------------

#: *text*, the Parameter name asked about, and whether the text asks for it. The everyday words
#: are the Public interface's ("box"/"size" for box_size, "center"/"centre" for center); a key with
#: none is named by its table name only; and a box word that only qualifies the centre names the
#: centre alone.
NAMES = [
    ("center 13 22.5 5.5, box size 20 20 20", "center", True),
    ("center 13 22.5 5.5, box size 20 20 20", "box_size", True),
    ("13 22.5 5.5", "center", False),
    ("13 22.5 5.5", "box_size", False),
    ("use the centre of the protein", "center", True),
    ("Center 13 22.5 5.5", "center", True),
    ("a box of 20 20 20", "box_size", True),
    ("size 20 20 20", "box_size", True),
    ("box center 13 22.5 5.5", "center", True),
    ("box center 13 22.5 5.5", "box_size", False),
    ("center of the box", "center", True),
    ("center of the box", "box_size", False),
    ("6lu7", "protein_id", False),
    ("set protein_id to 6lu7", "protein_id", True),
]


@pytest.mark.parametrize("text, name, named", NAMES, ids=[f"{n}|{t}" for t, n, _ in NAMES])
def test_names_parameter_reads_a_keys_table_name_and_its_everyday_words(text, name, named):
    """Public interface 1: `names_parameter(text, name)` is whether *text* asks for the Parameter
    *name* — its table name or one of its everyday words."""
    from services.llm_orchestrator.box_numbers import names_parameter

    assert names_parameter(text, name) is named


# ---------------------------------------------------------------------------
# EC4: the four LLM readers are unchanged
# ---------------------------------------------------------------------------

def _parser() -> WorkflowParser:
    parser = WorkflowParser()
    parser.validate_workflow({"services": ["dock"], "parameters": {}})
    return parser


#: Each LLM reader: what it returns for *parameters* in its reply to *text* (Stage 23's four).
READERS = {
    "parse_workflow_with_llm": lambda text, p: parse_workflow_with_llm(
        FakeLLMClient([json.dumps({"services": ["dock"], "parameters": p})]), text)["parameters"],
    "parse_followup_with_llm": lambda text, p: parse_followup_with_llm(
        FakeLLMClient([json.dumps({"services_add": [], "parameters": p})]), text,
        {"protein_id": "6LU7"}, [])["parameters"],
    "extract_updates_with_llm": lambda text, p: extract_updates_with_llm(
        FakeLLMClient([json.dumps({"parameter_updates": p})]), _parser(), text, "center"),
    "extract_updates_from_command_with_llm": lambda text, p: extract_updates_from_command_with_llm(
        FakeLLMClient([json.dumps({"parameter_updates": p})]), text),
}


def test_the_update_reader_still_returns_a_key_the_answer_does_not_name():
    """EC4: the filter sits in the clarification loop, not in `extract_updates_with_llm` or
    `_read_parameters`. Asked for the centre and answered `13 22.5 5.5`, the reader hands back the
    `box_size` of the reply too: four readers share it, and frozen rows
    (`tests/acceptance/23/test_stage23_parameters.py::test_a_box_number_the_user_did_not_type_drops_that_box`,
    `tests/characterization/12/test_12_parsers_unchanged.py::test_parameters_are_passed_on_as_read`)
    need every table key the user's text supports."""
    assert READERS["extract_updates_with_llm"]("13 22.5 5.5", {"center": CENTER, "box_size": CENTER}) == {
        "center": CENTER, "box_size": CENTER}


@pytest.mark.parametrize("reader", READERS)
def test_a_reader_still_returns_a_non_target_key_the_answer_names(reader):
    """EC4: an answer that names both keys reads as both, in every reader."""
    assert READERS[reader]("center 13 22.5 5.5, box size 20 20 20",
                           {"center": CENTER, "box_size": BOX}) == {"center": CENTER, "box_size": BOX}


@pytest.mark.parametrize("reader", READERS)
def test_a_reader_still_drops_a_key_the_parameter_table_does_not_hold(reader):
    """EC4: "and still drops a key the parameter table does not hold"."""
    from services.llm_orchestrator.workflow_definition import PARAMETERS

    assert "seed" not in PARAMETERS

    assert READERS[reader]("set it", {"seed": 42, "remove_waters": True}) == {"remove_waters": True}
