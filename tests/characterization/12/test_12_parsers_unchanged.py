"""Characterisation for Stage 12: what `workflow_llm_parser`, `intent` and `workflow_parser` accept today
and the design keeps. Green before and after the stage.

    python3 -m pytest tests/characterization/12 -p no:cacheprovider

Amended 2026-12-24 (`/amend-acceptance 12`, for Stage 23): a reply's box number is kept only when the
user's text holds it, sign included (R9-14), so the requests below are typed with the box numbers the
replies carry (`TYPED`, `_typed`). What is pinned is unchanged: the Parameters are passed on as read.
"""

from __future__ import annotations

import json

import pytest

from services.llm_orchestrator import (
    LLMError,
    WorkflowParser,
    classify_session_intent,
    extract_updates_from_command_with_llm,
    extract_updates_with_llm,
    llm_split_command_sequence,
    parse_followup_with_llm,
    parse_workflow_with_llm,
    split_command_sequence,
)
from services.llm_orchestrator.intent import (
    detect_docking_algorithm_command,
    detect_protein_geometry_command,
    detect_run_command,
)
from services.llm_orchestrator.llm_fake import FakeLLMClient
from services.llm_orchestrator.workflow_definition import get_default_parameters

PARAMETERS = {"protein_id": "6LU7", "ligand_ids": ["ATP", "HEM"], "center": [1.0, 2.0, 3.0], "box_size": [20, 20, 20]}
STEPS = ["get_input_files", "prepare_ligands", "prepare_protein", "dock"]
#: A request that holds every number of `PARAMETERS`' box, so a reply that answers that box answers
#: the user's own numbers. It names nothing that adds a visualize Step.
TYPED = "dock it with center 1 2 3 and box 20 20 20"


def _client(reply):
    return FakeLLMClient([reply if isinstance(reply, (str, Exception)) else json.dumps(reply)])


def _parse(reply, request="dock it"):
    return parse_workflow_with_llm(_client(reply), request)


def _typed(text: str, parameters: dict) -> str:
    """*text* with the numbers of *parameters*' box typed in, so the reply's box is the user's own."""
    box = [number for key in ("center", "box_size") for number in parameters.get(key) or []]
    return f"{text} with {' '.join(str(n) for n in box)}" if box else text


def _loaded(services=("dock",), **parameters):
    parser = WorkflowParser()
    parser.validate_workflow({"services": list(services), "parameters": parameters})
    return parser


# ---------------------------------------------------------------------------
# The LLM's replies
# ---------------------------------------------------------------------------

WHOLE = {"services": STEPS, "parameters": PARAMETERS, "missing_required": []}


@pytest.mark.parametrize("text", [
    "%s", "```json\n%s\n```", "Here it is:\n%s", "%s\nI hope this helps.", "  \n%s\n  ", "<think>hm</think>%s",
])
def test_one_object_is_read_whatever_text_surrounds_it(text):
    parsed = _parse(text % json.dumps(WHOLE, indent=2), TYPED)

    assert parsed["services"] == STEPS and parsed["parameters"] == PARAMETERS


@pytest.mark.parametrize("parameters", [
    {"protein_id": "6LU7"}, {"ligand_folder": "./my ligands"}, {"ph": 6.5, "cpu": "4", "exhaustiveness": 16},
    {"docking_algorithm": "Monte Carlo"}, {"protein_id": "toolong"}, {"center": [1, 2]}, {"center": []},
    {"population": 100, "num_modes": 3, "energy_range": 2.5}, {"ligand_ids": ["ATP", "ATP"]},
    {"protein_id": "6LU7", "ligand_files": ["a.sdf"], "ligand_ids": ["ATP"]}, {"remove_waters": False}, {},
], ids=str)
def test_parameters_are_passed_on_as_read(parameters):
    """Their values are not judged here. Each reader is asked with the box numbers the reply carries
    typed in (`_typed`), so none of them is a number the user did not give."""
    assert _parse({"services": STEPS, "parameters": parameters}, _typed("dock it", parameters))["parameters"] == parameters
    assert parse_followup_with_llm(_client({"services_add": [], "parameters": parameters}),
                                   _typed("that", parameters), PARAMETERS, STEPS) == {
        "services_add": [], "parameters": parameters}
    reply = {"parameter_updates": parameters}
    assert extract_updates_with_llm(_client(reply), _loaded(), _typed("that", parameters), "protein_id") == parameters
    assert extract_updates_from_command_with_llm(_client(reply), _typed("set it", parameters)) == parameters


@pytest.mark.parametrize("reply", ["", "no", "{", "}{", "[1, 2]"])
def test_a_reply_without_an_object_is_a_value_error_or_nothing(reply):
    class Client:
        def generate(self, *_args, **_kwargs):
            return reply

    for parse in (lambda: parse_workflow_with_llm(Client(), "dock"),
                  lambda: parse_followup_with_llm(Client(), "dock", PARAMETERS, STEPS)):
        with pytest.raises(ValueError, match="^No JSON found in LLM response$"):
            parse()
    assert extract_updates_with_llm(Client(), _loaded(), "that", "center") == {}
    assert extract_updates_from_command_with_llm(Client(), "set it") == {}
    assert llm_split_command_sequence(Client(), " state then help ") == ["state then help"]
    assert classify_session_intent(Client(), "frobnicate")["intent"] == "unknown"


@pytest.mark.parametrize("reply", [{}, {"other": 1}, {"parameter_updates": None}, {"parameter_updates": ["x"]},
                                   {"parameter_updates": "x"}])
def test_updates_of_another_shape_are_none(reply):
    assert extract_updates_with_llm(_client(reply), _loaded(), "that", "center") == {}
    assert extract_updates_from_command_with_llm(_client(reply), "set it") == {}


def test_the_keyword_fallback_adds_visualize_once_and_last():
    assert _parse({"services": ["dock"], "parameters": {}}, "dock and render an image")["services"] == ["dock", "visualize"]
    assert _parse({"services": ["visualize", "dock"], "parameters": {}}, "render")["services"] == ["visualize", "dock"]
    assert parse_followup_with_llm(_client({}), "visualize it", PARAMETERS, STEPS)["services_add"] == ["visualize"]


@pytest.mark.parametrize("reply, read", [
    ({"intent": "show_state", "name": None}, {"intent": "show_state", "name": None, "scope": "all"}),
    ({"intent": "save_results", "name": "a", "scope": "docking"}, {"intent": "save_results", "name": "a", "scope": "docking"}),
    ({"intent": "save_results", "scope": "everything"}, {"intent": "save_results", "name": None, "scope": "all"}),
    ({"intent": "dance", "name": "x"}, {"intent": "unknown", "name": "x", "scope": "all"}),
])
def test_the_classifiers_answer(reply, read):
    assert classify_session_intent(_client(reply), "frobnicate") == read


def test_a_split_that_keeps_every_word_is_accepted():
    segments = ["state", "save results as a"]

    assert llm_split_command_sequence(_client({"segments": segments}), " state then save results as a ") == segments


@pytest.mark.parametrize("segments", [["state"], ["state", ""], ["state", 5], "state", None, [], ["state", "save"]], ids=repr)
def test_a_split_that_is_none_gives_the_text_back(segments):
    text = "state then save results as a"

    assert llm_split_command_sequence(_client({"segments": segments}), text) == [text]


def test_a_provider_failure_is_not_a_reply():
    failure = LLMError("gone")

    with pytest.raises(LLMError) as raised:
        _parse(failure)
    assert raised.value is failure
    assert classify_session_intent(_client(LLMError("gone")), "frobnicate") == {"intent": "unknown", "name": None}


# ---------------------------------------------------------------------------
# Commands read without the LLM
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text, segments", [
    ("change ligand to HEM and rerun docking", ["change ligand to HEM", "rerun docking"]),
    # Odd: "history then end" is no command, so the first boundary is passed over.
    ("state and then history then end", ["state and then history", "end"]),
    ("set center 5,6,7 and box 20,20,20", ["set center 5,6,7 and box 20,20,20"]),
    ("  state  ", ["state"]),
])
def test_the_split_without_the_llm(text, segments):
    assert split_command_sequence(text) == segments


@pytest.mark.parametrize("text, intent, name", [
    ("state", "show_state", None), ("history", "show_history", None), ("undo 3", "undo_revision", "3"),
    ("undo", "undo_revision", None), ("save docking as a", "save_results", "a"), ("new dock ATP", "new_workflow", None),
    ("search ligand aspirin", "search_ligand", "aspirin"), ("use vina", "set_docking_algorithm", "vina"),
    ("rerun", "rerun_steps", None), ("set protein to 6lu7", "update_parameters", None),
    ("use protein center", "set_protein_geometry", "center"), ("end", "end_session", None), ("help", "help", None),
])
def test_the_commands_that_need_no_llm(text, intent, name):
    found = classify_session_intent(None, text)

    assert (found["intent"], found["name"]) == (intent, name)


def test_the_detectors():
    assert detect_run_command("please redock it again") and not detect_run_command("dock ATP")
    assert detect_docking_algorithm_command("dock with vina") == {"algorithm": "vina", "rerun": True}
    assert detect_protein_geometry_command("look across all protein") == "box_size"


# ---------------------------------------------------------------------------
# WorkflowParser
# ---------------------------------------------------------------------------

def test_validate_workflow_fills_the_defaults_under_what_is_given():
    parser = _loaded(STEPS, **PARAMETERS, ph=6.5, cpu="4.0", docking_algorithm="PSO")

    assert parser.parsed_workflow == {
        "services": STEPS, "missing_required": [],
        "parameters": {**get_default_parameters(), **PARAMETERS, "ph": 6.5, "cpu": 4, "docking_algorithm": "moldina"}}


@pytest.mark.parametrize("parsed", [None, {}, {"parameters": {}}])
def test_a_workflow_without_services_is_refused(parsed):
    with pytest.raises(ValueError, match="^Invalid workflow: missing 'services' field$"):
        WorkflowParser().validate_workflow(parsed)


@pytest.mark.parametrize("services, parameters, missing", [
    (["get_input_files"], {}, ["protein_id"]),
    (["prepare_ligands"], {}, ["ligand_ids"]),
    (["dock"], {}, ["protein_id", "ligand_ids", "center", "box_size"]),
    (["visualize", "dock"], {"protein_id": "6LU7"}, ["ligand_ids", "center", "box_size"]),
    (["dock"], {**PARAMETERS, "protein_id": "6LU"}, ["protein_id"]),
    (["dock"], {**PARAMETERS, "ligand_ids": []}, ["ligand_ids"]),
    (["dock"], {**PARAMETERS, "box_size": [0, 1, 2]}, ["box_size"]),
    (["dock"], {**PARAMETERS, "docking_algorithm": "gnina"}, ["docking_algorithm"]),
    (["prepare_protein"], {**PARAMETERS, "docking_algorithm": "gnina"}, []),
    ([], {}, []),
])
def test_what_is_missing(services, parameters, missing):
    parser = _loaded(services, **parameters)

    assert parser.get_missing_parameters() == missing and parser.has_missing_parameters() is bool(missing)


def test_local_files_stand_in_for_ids(tmp_path):
    protein, ligand, box = tmp_path / "r.pdb", tmp_path / "a.sdf", {"center": [1, 2, 3], "box_size": [9, 9, 9]}
    protein.write_text("x")
    ligand.write_text("x")

    assert _loaded(protein_file=str(protein), ligand_files=[str(ligand)], **box).get_missing_parameters() == []
    assert _loaded(protein_file=str(protein), ligand_folder=str(tmp_path), **box).get_missing_parameters() == []
    assert _loaded(protein_file=str(protein), ligand_files=[str(ligand)] * 2, **box).get_missing_parameters() == []
    assert _loaded(protein_file="/no/such.pdb", ligand_folder="/no/such", **box).get_missing_parameters() == [
        "protein_id", "ligand_ids"]


def test_an_update_merges_normalises_and_persists():
    saved = []

    class StateManager:
        def save_parameters_checkpoint(self, parameters, source):
            saved.append((dict(parameters), source))

    parser = _loaded(**PARAMETERS)
    parser.set_state_manager(StateManager())
    updates = {"docking_algorithm": "Monte Carlo", "cpu": "all", "ph": 6.5}
    parser.update_parameters(updates, source="somewhere")

    parameters = parser.parsed_workflow["parameters"]
    assert parameters == {**get_default_parameters(), **PARAMETERS, "docking_algorithm": "vina", "ph": 6.5}
    assert saved == [(parameters, "somewhere")] and updates["cpu"] == "all"
    parser.update_parameters({"ph": 5}, persist=False)
    assert len(saved) == 1 and parser.parsed_workflow["parameters"]["ph"] == 5


def test_an_update_needs_a_workflow():
    with pytest.raises(ValueError, match="^No workflow loaded$"):
        WorkflowParser().update_parameters({"ph": 6.5})


def test_the_summary():
    assert _loaded(STEPS, **PARAMETERS).get_workflow_summary().splitlines() == [
        "Workflow Summary:", "=" * 50, "Services: get_input_files, prepare_ligands, prepare_protein, dock", "",
        "Parameters:", "  Protein: 6LU7", "  Ligands: ATP, HEM", "  Docking Center: [1.0, 2.0, 3.0]",
        "  Box Size: [20, 20, 20]", "  pH: 7.4", "  Docking Algorithm: moldina", "  Exhaustiveness: 8", "  CPUs: 1"]
