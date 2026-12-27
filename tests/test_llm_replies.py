"""What ``workflow_llm_parser`` makes of an LLM's reply: untrusted data, checked before it is used."""

import json

import pytest

from services.llm_orchestrator import (
    LLMReplyError,
    WorkflowParser,
    classify_session_intent,
    extract_updates_from_command_with_llm,
    llm_split_command_sequence,
    parse_followup_with_llm,
    parse_workflow_with_llm,
    read_change,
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



def test_an_object_inside_an_unclosed_one_is_not_the_reply():
    """R9-21 (.scratch/stage12-findings/issues/03): a reply cut off before its outer object closed
    has no reply object; its inner object is not one."""
    from services.llm_orchestrator.workflow_llm_parser import extract_json_object

    truncated = '{"services": ["dock"], "parameters": {"ph": 6}'

    assert extract_json_object(truncated, "services") is None
    assert extract_json_object("Here: {oops} " + '{"a": 1}', "services") == {"a": 1}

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


# --- Every reader ----------------------------------------------------------------------

READERS = {
    "request": ({"services": ["dock"]}, lambda c, t: parse_workflow_with_llm(c, t)["services"] == ["dock"]),
    "follow-up, parameters": (
        {"parameters": {"ph": 6}}, lambda c, t: parse_followup_with_llm(c, t, {}, [])["parameters"] == {"ph": 6}),
    "follow-up, services_add": (
        {"services_add": ["dock"]}, lambda c, t: parse_followup_with_llm(c, t, {}, [])["services_add"] == ["dock"]),
    "command": ({"parameter_updates": {"ph": 6}}, lambda c, t: extract_updates_from_command_with_llm(c, t) == {"ph": 6}),
    "intent": ({"intent": "show_state"}, lambda c, t: classify_session_intent(c, t)["intent"] == "show_state"),
    "split": (
        {"segments": ["frobnicate", "state"]},
        lambda c, t: llm_split_command_sequence(c, f"{t} then state") == ["frobnicate", "state"]),
}


@pytest.mark.parametrize("reader", READERS)
def test_every_reader_asks_for_the_users_text_and_finds_its_own_object(reader):
    payload, reads = READERS[reader]
    client = FakeLLMClient([f'{{"thought": 1}} {json.dumps(payload)}', '{"intent": "help"}'])

    assert reads(client, "frobnicate")

    prompt, system, temperature = client.calls[0]
    assert "frobnicate" in prompt and "JSON" in system and temperature == 0.1


@pytest.mark.parametrize("scope", ["docking", "visualization", "all"])
def test_a_known_scope_is_kept(scope):
    reply = {"intent": "save_results", "scope": scope}
    assert classify_session_intent(_client(reply), "frobnicate") == {"intent": "save_results", "name": None, "scope": scope}


def test_the_follow_up_prompt_holds_the_current_ligands():
    client = _client({})
    parse_followup_with_llm(client, "that", {"ligand_ids": ["XYZ"]}, [])
    assert "Current ligand_ids: ['XYZ']" in client.calls[0][0]


@pytest.mark.parametrize("key,value", [
    ("exhaustiveness", "high"), ("max_workers", "many"), ("ph", "acidic"), ("parallel", "false"),
    ("add_hydrogens", "yes"), ("formats", "x"),
])
def test_a_value_of_the_wrong_kind_is_dropped_as_if_not_given(key, value):
    """R9-5: a word where a number or a yes/no belongs used to pass and fail the run at the dock
    (`int("many")`), or read as true (`bool("false")`)."""
    reply = {"parameter_updates": {key: value, "num_modes": 9}}

    assert extract_updates_from_command_with_llm(_client(reply), "set it") == {"num_modes": 9}


def test_a_number_written_as_text_is_still_kept():
    reply = {"parameter_updates": {"exhaustiveness": "16", "ph": "6.5", "max_workers": 4, "parallel": True}}

    assert extract_updates_from_command_with_llm(_client(reply), "set it") == {
        "exhaustiveness": "16", "ph": "6.5", "max_workers": 4, "parallel": True}


TEXT_NUMBERS = {"exhaustiveness": "16", "ph": " 6.5 ", "population": "100", "num_modes": "9", "energy_range": "3.0"}
READ_NUMBERS = {"exhaustiveness": 16, "ph": 6.5, "population": 100, "num_modes": 9, "energy_range": 3.0}


def _bounded(parameters):
    return {name: parameters[name] for name in READ_NUMBERS}


def test_a_request_and_an_answer_take_a_bounded_number_written_as_text_as_that_number():
    asked = WorkflowParser()
    asked.validate_workflow(_parse({"services": ["dock"], "parameters": TEXT_NUMBERS}))
    answered = WorkflowParser()
    answered.validate_workflow({"services": ["dock"], "parameters": {}})
    answered.update_parameters(dict(TEXT_NUMBERS))

    for parser in (asked, answered):
        kept = _bounded(parser.parsed_workflow["parameters"])
        assert kept == READ_NUMBERS
        # 16 == 16.0, so the kind is compared too: a count stays whole.
        assert [type(value) for value in kept.values()] == [type(value) for value in READ_NUMBERS.values()]
        assert not set(READ_NUMBERS) & set(parser.parsed_workflow["missing_required"])


def test_a_session_change_takes_a_bounded_number_written_as_text_as_that_number():
    """The CLI saves a change as it is read, without WorkflowParser."""
    change = read_change("set them", llm=_client({"parameter_updates": TEXT_NUMBERS}), current={})

    assert change.updates == READ_NUMBERS


@pytest.mark.parametrize("name, text", [("exhaustiveness", "65"), ("ph", "nan"), ("ph", "1e999"), ("ph", "9" * 5000)])
def test_a_number_written_as_text_that_the_dock_would_not_use_is_asked_for(name, text):
    parser = WorkflowParser()
    parser.validate_workflow(_parse({"services": ["dock"], "parameters": {name: text}}))

    assert name in parser.parsed_workflow["missing_required"]


def test_a_reply_without_json_is_logged_by_its_length_not_its_text(caplog):
    """The reply is untrusted text (it may echo the user's message or a secret it was shown):
    the log says how long it was, not what it said."""
    reply = "I cannot help with that. secret-token-123"

    with caplog.at_level("ERROR"), pytest.raises(LLMReplyError):
        _parse(reply)
    with caplog.at_level("ERROR"), pytest.raises(LLMReplyError):
        parse_followup_with_llm(_client(reply), "that", {}, [])

    assert "secret-token-123" not in caplog.text
    assert caplog.text.count(f"({len(reply)} characters)") == 2


# --- The one change reader -----------------------------------------------------

def test_the_change_reader_raises_what_the_provider_failed_with():
    from services.llm_orchestrator import LLMError, read_change
    from services.llm_orchestrator.llm_base import LLMTransportError

    with pytest.raises(LLMError, match="down"):
        read_change("set pH to 6", llm=FakeLLMClient([LLMTransportError("down")]), current={})


def test_the_change_reader_normalises_the_algorithm_and_refuses_an_unknown_one():
    from services.llm_orchestrator import read_change

    known = read_change("use autodock vina", llm=_client({"parameter_updates": {"docking_algorithm": "AutoDock Vina"}}),
                        current={})
    unknown = read_change("use gnina at ph 6", llm=_client({"parameter_updates": {"docking_algorithm": "gnina", "ph": 6}}),
                          current={})

    assert (known.updates, known.refused) == ({"docking_algorithm": "vina"}, {})
    assert (unknown.updates, unknown.refused) == ({"ph": 6}, {"docking_algorithm": "gnina"})


def test_the_change_reader_shows_the_llm_the_current_table_parameters():
    from services.llm_orchestrator import read_change

    client = _client({"parameter_updates": {"ligand_ids": ["ATP", "ATP"]}})
    read_change("one more ATP", llm=client, current={"ligand_ids": ["ATP"], "not_a_parameter": 1, "center": None})

    prompt = client.calls[-1][0]
    assert '"ligand_ids": ["ATP"]' in prompt and "not_a_parameter" not in prompt and "center" not in prompt.split("reference:")[1]


def test_a_number_with_hundreds_of_digits_is_asked_for_again():
    """The LLM's reply holds it as a JSON number, not as text."""
    huge = 10 ** 400
    parser = WorkflowParser()
    parser.validate_workflow(_parse({"services": ["dock"], "parameters": {"exhaustiveness": huge, "ph": huge}}))

    assert {"exhaustiveness", "ph"} <= set(parser.parsed_workflow["missing_required"])
