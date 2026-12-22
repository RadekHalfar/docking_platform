"""Unit tests for `services.llm_orchestrator.intent`: the one decision of what a chat message means,
used by the CLI and the GUI."""

from __future__ import annotations

import json

import pytest

from services.llm_orchestrator.intent import (
    asks_for_a_chain,
    deterministic_intent,
    llm_split_command_sequence,
    recognize_intent,
    split_command_sequence,
    split_commands,
)
from services.llm_orchestrator.llm_base import LLMTransportError
from services.llm_orchestrator.llm_fake import FakeLLMClient


def test_with_no_job_only_the_deterministic_tier_answers():
    client = FakeLLMClient([])

    assert recognize_intent("history", llm_client=client, job_active=False) == {"intent": "show_history", "name": None}
    assert recognize_intent("show me the parameters", llm_client=client, job_active=False) is None
    assert client.calls == []


def test_during_a_job_a_deterministic_match_costs_no_llm_call():
    client = FakeLLMClient([])

    assert recognize_intent("undo 2", llm_client=client, job_active=True) == {"intent": "undo_revision", "name": "2"}
    assert client.calls == []


def test_during_a_job_a_miss_asks_the_classifier_once():
    client = FakeLLMClient([json.dumps({"intent": "show_state", "name": None})])

    intent = recognize_intent("show me the parameters", llm_client=client, job_active=True)

    assert intent == {"intent": "show_state", "name": None, "scope": "all"}
    assert len(client.calls) == 1


def test_a_classifier_failure_is_the_unknown_intent():
    client = FakeLLMClient([LLMTransportError("gone")])

    assert recognize_intent("what now", llm_client=client, job_active=True) == {"intent": "unknown", "name": None}


@pytest.mark.parametrize("job_active", [False, True])
def test_with_no_llm_client_a_miss_is_none(job_active):
    assert recognize_intent("review", llm_client=None, job_active=job_active) is None


def test_the_cli_rule_order_puts_undo_before_geometry():
    assert recognize_intent("undo protein center", llm_client=None, job_active=False) == {
        "intent": "undo_revision", "name": None}


def test_no_split_without_a_job_or_for_a_new_request():
    client = FakeLLMClient([])

    assert split_commands("state and help", llm_client=client, job_active=False) == ["state and help"]
    assert split_commands("new dock ATP and then run", llm_client=client, job_active=True) == [
        "new dock ATP and then run"]
    assert client.calls == []


def test_a_deterministic_cut_needs_no_llm():
    client = FakeLLMClient([])

    assert split_commands("state and help", llm_client=client, job_active=True) == ["state", "help"]
    assert client.calls == []


def test_then_without_a_cut_asks_the_llm_to_split():
    client = FakeLLMClient([
        json.dumps({"segments": ["show the state", "save my results as a"]}),
        json.dumps({"intent": "show_state", "name": None}),
        json.dumps({"intent": "save_results", "name": "a"}),
    ])

    segments = split_commands("show the state then save my results as a", llm_client=client, job_active=True)

    assert segments == ["show the state", "save my results as a"]
    assert len(client.calls) == 3


def test_and_without_a_cut_costs_no_llm_call():
    client = FakeLLMClient([])

    assert split_commands("set center 5,6,7 and box 20,20,20", llm_client=client, job_active=True) == [
        "set center 5,6,7 and box 20,20,20"]
    assert client.calls == []


def test_with_no_llm_client_then_is_not_split_by_the_llm():
    assert split_commands("show the state then frobnicate", llm_client=None, job_active=True) == [
        "show the state then frobnicate"]


@pytest.mark.parametrize("text", ["start docking", "go ahead", "redock it", "please run"])
def test_a_bare_run_is_a_rerun_in_both_front_ends(text):
    assert recognize_intent(text, llm_client=None, job_active=False) == {"intent": "rerun_steps", "name": None}


# Every alias of the one-word commands, and the rules that read the text before lower-casing it.
@pytest.mark.parametrize("text, intent", [
    *[(t, "show_state") for t in ("status", "show state", "show status", "STATE")],
    *[(t, "show_history") for t in ("revisions", "list revisions", "log")],
    *[(t, "end_session") for t in ("quit", "exit", "q", "exit session", "quit session")],
    *[(t, "help") for t in ("h", "?")],
    ("New dock ATP into 1HSG", "new_workflow"),
    ("Search for aspirin", "search_ligand"),
])
def test_each_alias_is_its_rule(text, intent):
    assert deterministic_intent(text)["intent"] == intent


def test_a_save_name_after_an_upper_case_as():
    assert deterministic_intent("save results AS Trial_A")["name"] == "Trial_A"


def test_a_tail_no_rule_matches_does_not_end_the_search_for_a_cut():
    assert split_command_sequence("set center 5,6,7 and box 20,20,20 and help") == [
        "set center 5,6,7 and box 20,20,20", "help"]


def test_empty_text_is_one_empty_command():
    assert split_command_sequence("") == [""]


def test_a_new_request_is_never_split_whatever_its_case():
    assert split_commands("New dock ATP and then run", llm_client=FakeLLMClient([]), job_active=True) == [
        "New dock ATP and then run"]


def test_an_upper_case_then_asks_the_llm_to_split():
    client = FakeLLMClient([json.dumps({"segments": ["state", "help"]}), '{"intent": "show_state"}',
                            '{"intent": "help"}'])

    assert split_commands("show it THEN help me", llm_client=client, job_active=True) == ["show it THEN help me"]
    assert len(client.calls) == 1


def test_a_split_that_drops_only_punctuation_is_accepted():
    client = FakeLLMClient([json.dumps({"segments": ["state", "help"]})])

    assert llm_split_command_sequence(client, "state then help !") == ["state", "help"]


def test_the_llm_split_asks_at_a_low_temperature():
    temperatures = []

    class Recorder(FakeLLMClient):
        def generate(self, prompt, system=None, temperature=0.7):
            temperatures.append(temperature)
            return super().generate(prompt, system, temperature)

    llm_split_command_sequence(Recorder(['{"segments": []}']), "state then help")

    assert temperatures == [0.1]


def test_a_failed_llm_split_is_logged_with_the_text_and_the_error(caplog):
    llm_split_command_sequence(FakeLLMClient([LLMTransportError("gone")]), "state then help")

    assert [r.getMessage() for r in caplog.records] == ["LLM command-sequence split failed for 'state then help': gone"]


@pytest.mark.parametrize("text, job_active, expected", [
    ("set exhaustiveness to 16 then rerun", True, True),
    ("Rerun THEN save", True, True),
    ("set exhaustiveness to 16 then rerun", False, False),
    ("new dock 6lu7 then save it", True, False),
    ("set exhaustiveness to 16 and rerun", True, False),
    ("thenceforth rerun", True, False),
])
def test_asks_for_a_chain(text, job_active, expected):
    """The one rule for "this message may chain commands": a Job, not `new …`, and a "then"."""
    assert asks_for_a_chain(text, job_active=job_active) is expected
