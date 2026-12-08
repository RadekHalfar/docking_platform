"""What ``workflow_llm_parser`` makes of an LLM's reply: untrusted data, checked before it is used."""

import json

import pytest

from services.llm_orchestrator import (
    LLMReplyError,
    classify_session_intent,
    extract_updates_from_command_with_llm,
    parse_followup_with_llm,
    parse_workflow_with_llm,
)
from services.llm_orchestrator.llm_fake import FakeLLMClient


def _client(reply):
    return FakeLLMClient([reply if isinstance(reply, str) else json.dumps(reply)])


def _parse(reply, request="dock it"):
    return parse_workflow_with_llm(_client(reply), request)


# --- The JSON in the reply ---------------------------------------------------

def test_the_object_with_the_needed_key_is_read_past_prose_and_other_objects():
    reply = 'For {protein}: {"thought": 1} then {"parameter_updates": {"ph": 6}} and {"parameter_updates": {"ph": 1}} }'
    assert extract_updates_from_command_with_llm(_client(reply), "set it") == {"ph": 6}


def test_without_the_needed_key_the_first_object_is_read():
    with pytest.raises(LLMReplyError) as raised:
        _parse('{"services": "first"} {"parameters": {}}')
    assert "services" in str(raised.value)
    assert classify_session_intent(_client('{"a": 1} {"b": 2}'), "frobnicate")["intent"] == "unknown"


def test_a_nested_object_is_not_taken_for_the_reply():
    """``parameters`` here is a word inside another object, not the follow-up's own key."""
    reply = {"note": {"parameters": {"ph": 1}}}
    assert parse_followup_with_llm(_client(reply), "that", {}, [])["parameters"] == {}


@pytest.mark.parametrize("reply", ['{"a":' * 100_000, '{"a": ' + "9" * 5000 + "}"], ids=["deep", "long number"])
def test_json_python_cannot_decode_is_no_json(reply):
    with pytest.raises(LLMReplyError, match="^No JSON found in LLM response$"):
        _parse(reply)


# --- Its shape -----------------------------------------------------------------

@pytest.mark.parametrize("reply, field", [
    ({"parameters": {}}, "services"),
    ({"services": "dock"}, "services"),
    ({"services": ["dock", 5]}, "services"),
    ({"services": ["fold"]}, "services"),
    ({"services": ["dock"], "parameters": None}, "parameters"),
    ({"services": ["dock"], "parameters": []}, "parameters"),
])
def test_a_request_of_the_wrong_shape_is_rejected(reply, field):
    with pytest.raises(LLMReplyError, match=field) as raised:
        _parse(reply)
    assert raised.value.field == field


def test_a_request_keeps_its_known_steps_and_well_shaped_parameters():
    parsed = _parse({
        "services": ["fold", "dock"],
        "parameters": {"protein_id": 5, "ligand_ids": "ATP", "center": "1 2 3", "cpu": True, "ph": "7", "extra": None},
    })
    assert parsed["services"] == ["dock"]
    assert parsed["parameters"] == {"ph": "7"}


def test_a_follow_up_keeps_only_steps_it_knows():
    parsed = parse_followup_with_llm(_client({"services_add": ["dock", None, ["x"], "fold"]}), "that", {}, [])
    assert parsed == {"services_add": ["dock"], "parameters": {}}


# --- The intent ------------------------------------------------------------------

@pytest.mark.parametrize("name, read", [("a", "a"), (5, "5"), (True, None), (["a"], None)], ids=repr)
def test_the_name_is_text_or_none(name, read):
    assert classify_session_intent(_client({"intent": "save_results", "name": name}), "frobnicate")["name"] == read


def test_an_intent_that_is_no_text_is_unknown():
    assert classify_session_intent(_client({"intent": ["help"]}), "frobnicate")["intent"] == "unknown"


# --- The visualize Step ------------------------------------------------------------

@pytest.mark.parametrize("request_text, added", [
    ("dock and Visualise it", True), ("renders", True), ("a photo", True), ("create vis", True),
    ("view it", True), ("display the settings", False), ("display it, then the settings", False),
    ("view it and later change all my settings", True),
    ("show me the docked poses", True), ("see a b c results", True), ("see a b c d results", False),
    ("preview", False), ("surrender", False), ("show the parameters and view the pose", True),
])
def test_what_the_request_says_adds_a_visualize_step(request_text, added):
    services = _parse({"services": ["dock"]}, request_text)["services"]
    assert services == (["dock", "visualize"] if added else ["dock"])
