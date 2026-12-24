"""Stage 11, what each caller does when the LLM fails: EC3 (the fallback table) and EC4 (the follow-up
question).

    python3 -m pytest tests/acceptance/11/test_stage11_fallbacks.py -p no:cacheprovider
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys

import pytest
import requests
from stage11_support import (
    BOXED_REQUEST,
    ERRORS,
    KEY,
    LLM_ENV,
    OPENAI,
    PARSED,
    REPO,
    REQUEST,
    Answer,
    add_provider,
    error,
    fake_client,
    run_cli,
)

from services.llm_orchestrator import (
    WorkflowParser,
    classify_session_intent,
    extract_updates_from_command_with_llm,
    extract_updates_with_llm,
    generate_llm_follow_up_question,
    llm_split_command_sequence,
    parse_followup_with_llm,
    parse_workflow_with_llm,
)
from tests import harness

pytestmark = pytest.mark.acceptance

every_error = pytest.mark.parametrize("name", ERRORS)
CHAIN = "tweak the widget then polish the widget"


def _parser(**parameters):
    parser = WorkflowParser()
    parser.validate_workflow({"services": ["dock"], "parameters": parameters})
    return parser


# ---------------------------------------------------------------------------
# EC3: the two parsers let the error through
# ---------------------------------------------------------------------------

PARSES = {
    "parse_workflow_with_llm": lambda client: parse_workflow_with_llm(client, REQUEST),
    "parse_followup_with_llm": lambda client: parse_followup_with_llm(client, "and HEM", {"protein_id": "6LU7"}, []),
}


@every_error
@pytest.mark.parametrize("caller", PARSES)
def test_a_parse_lets_the_error_propagate(caller, name):
    failure = error(name)("the LLM is gone")

    with pytest.raises(error(name)) as raised:
        PARSES[caller](fake_client(failure))

    assert raised.value is failure


# ---------------------------------------------------------------------------
# EC3: five callers fall back, on an LLMError only
# ---------------------------------------------------------------------------

FALLBACKS = {
    "classify_session_intent": (
        lambda client: classify_session_intent(client, "frobnicate the widget"),
        {"intent": "unknown", "name": None}),
    "llm_split_command_sequence": (lambda client: llm_split_command_sequence(client, f" {CHAIN} "), [CHAIN]),
    "extract_updates_with_llm": (lambda client: extract_updates_with_llm(client, _parser(), "there", "center"), {}),
    "extract_updates_from_command_with_llm": (
        lambda client: extract_updates_from_command_with_llm(client, "set it"), {}),
    "generate_llm_follow_up_question": (
        lambda client: generate_llm_follow_up_question(client, _parser(), "center"),
        "Please provide docking box center as x,y,z (e.g., 10,20,30):"),
}


@every_error
@pytest.mark.parametrize("caller", FALLBACKS)
def test_a_caller_falls_back(caller, name):
    call, fallback = FALLBACKS[caller]

    assert call(fake_client(error(name)("the LLM is gone"))) == fallback


@pytest.mark.parametrize("bug", [RuntimeError("a bug"), TypeError("a bug"), requests.ConnectionError("a raw error")],
                         ids=lambda e: type(e).__name__)
@pytest.mark.parametrize("caller", FALLBACKS)
def test_any_other_exception_surfaces(caller, bug):
    """"These five catch `LLMError` only: any other exception is a programming error and surfaces"."""
    class Broken:
        def generate(self, *_args, **_kwargs):
            raise bug

    with pytest.raises(type(bug)) as raised:
        FALLBACKS[caller][0](Broken())

    assert raised.value is bug


def test_a_split_whose_segment_cannot_be_classified_is_no_split():
    """The split asks the classifier about each segment; its LLM call may fail too."""
    client = fake_client('{"segments": ["tweak the widget", "polish the widget"]}',
                         error("LLMTransportError")("the LLM is gone"))

    assert llm_split_command_sequence(client, CHAIN) == [CHAIN]


# ---------------------------------------------------------------------------
# EC4: the follow-up question
# ---------------------------------------------------------------------------

QUESTIONS = [
    ({}, "protein_id", "I am missing the protein PDB ID. Please provide it (e.g., 6lu7):"),
    ({"protein_id": "not an id"}, "protein_id",
     "The protein PDB ID looks invalid. Please provide a valid 4-character ID (e.g., 6lu7):"),
    ({}, "ligand_ids",
     "I am missing ligand IDs or names. Please provide comma-separated values (e.g., ATP,HEM,aspirin):"),
    ({}, "center", "Please provide docking box center as x,y,z (e.g., 10,20,30):"),
    ({}, "box_size", "Please provide docking box size as x,y,z (e.g., 25,30,35):"),
    ({}, "ph", "Please provide ph:"),
]


@every_error
@pytest.mark.parametrize("parameters, param, question", QUESTIONS)
def test_the_deterministic_question_on_an_llm_error(parameters, param, question, name):
    client = fake_client(error(name)("the LLM is gone"))

    assert generate_llm_follow_up_question(client, _parser(**parameters), param) == question


@pytest.mark.parametrize("value", ["", "   ", "\n\n", None, 42, [], ["Which protein?"], {"q": "Which?"}, b"Which?"],
                         ids=repr)
@pytest.mark.parametrize("parameters, param, question", QUESTIONS[:2])
def test_the_deterministic_question_on_a_blank_or_non_string_value(parameters, param, question, value):
    """EC4: "and also on a blank or non-string value from `generate`"."""
    class Client:
        def generate(self, *_args, **_kwargs):
            return value

    assert generate_llm_follow_up_question(Client(), _parser(**parameters), param) == question


def test_the_llms_own_question_is_still_used():
    client = fake_client("\n  Which protein would you like?  \nFor example 6LU7.")

    assert generate_llm_follow_up_question(client, _parser(), "protein_id") == "Which protein would you like?"


# ---------------------------------------------------------------------------
# EC3: the CLI
# ---------------------------------------------------------------------------

FAILED = "❌ Failed to process workflow: "


def _complaints(out):
    return [line for line in out.splitlines() if line.startswith("❌")]


@every_error
def test_a_one_shot_request_says_so_and_exits_1(name, monkeypatch, tmp_path, capsys):
    """EC3: "`❌ Failed to process workflow: <message>`, exit code 1"."""
    add_provider(monkeypatch, fake_client(error(name)("the LLM is gone")))

    assert run_cli(monkeypatch, tmp_path, "--llm-provider", "fake", "--llm-model", "m", REQUEST) == 1

    captured = capsys.readouterr()
    assert _complaints(captured.out) == [f"{FAILED}the LLM is gone"]
    assert "Traceback" not in captured.out + captured.err
    assert [p for p in tmp_path.iterdir() if p.name.startswith("job_")] == []


@pytest.mark.parametrize("case", [*OPENAI.failures()], ids=lambda c: c.id)
def test_the_cli_survives_whatever_a_provider_does(case, monkeypatch, tmp_path, capsys):
    """EC3 with a real adapter: "With an LLM that fails in any of those ways ..."; the real-data
    example's "one line beginning `❌ Failed to process workflow: Failed to generate response:`"."""
    OPENAI.client(monkeypatch, case.answer)

    code = run_cli(monkeypatch, tmp_path, "--llm-provider", "openai", "--llm-model", "m", "--llm-api-key", KEY, REQUEST)

    captured = capsys.readouterr()
    [complaint] = _complaints(captured.out)
    assert code == 1 and complaint.startswith(f"{FAILED}Failed to generate response: ")
    assert "Traceback" not in captured.out + captured.err


def test_a_session_goes_on_after_a_failed_new(monkeypatch, tmp_path, capsys):
    """EC3: "(a Session goes on)": the next `new` is parsed, and declined."""
    add_provider(monkeypatch, fake_client(error("LLMTransportError")("the LLM is gone"), PARSED))

    code = run_cli(monkeypatch, tmp_path, "--llm-provider", "fake", "--llm-model", "m", "--interactive",
                   answers=[f"new {BOXED_REQUEST}", f"new {BOXED_REQUEST}", "n", "end"])

    out = capsys.readouterr().out
    assert code == 0 and _complaints(out) == [f"{FAILED}the LLM is gone"]
    assert "Workflow cancelled." in out.partition(FAILED)[2]


def test_a_failed_clarification_question_is_asked_anyway(monkeypatch, tmp_path, capsys):
    """EC3 and EC4 through `main()`: the question is the deterministic one, and the answer the LLM
    cannot read is asked again."""
    asked = []
    gone = error("LLMTransportError")("the LLM is gone")
    incomplete = PARSED.replace('"protein_id": "6LU7", ', "")
    assert incomplete != PARSED
    add_provider(monkeypatch, fake_client(incomplete, gone, gone, gone, '{"parameter_updates": {"protein_id": "6lu7"}}'))

    code = run_cli(monkeypatch, tmp_path, "--llm-provider", "fake", "--llm-model", "m", BOXED_REQUEST,
                   answers=["6lu7", "6lu7", "n"], asked=asked)

    out = capsys.readouterr().out
    assert code == 0 and "Workflow cancelled." in out and FAILED not in out
    assert [q for q in asked if q.startswith("I am missing the protein PDB ID.")] == asked[:2]
    assert "I could not extract a valid value from that answer." in out


# The CLI as the user starts it: its logging goes to the terminal only when it is the main program.
PROGRAM = """
import runpy, sys
sys.path.insert(0, {repo!r})
from services.llm_orchestrator.llm_base import LLMTransportError
from services.llm_orchestrator.llm_factory import LLM_PROVIDERS, LLMProvider
from services.llm_orchestrator.llm_fake import FakeLLMClient

failing = FakeLLMClient([LLMTransportError("Failed to generate response: refused")])
LLM_PROVIDERS["fake"] = LLMProvider(label="A fake", takes_api_key=False, build=lambda **_: failing)
sys.argv = ["nlp_orchestrator.py", "--llm-provider", "fake", "--llm-model", "m", *sys.argv[1:]]
runpy.run_path({cli!r}, run_name="__main__")
"""


@pytest.mark.parametrize("flags", [[], ["--verbose", "normal"], ["--verbose", "mcp_demo"], ["--debug"]],
                         ids=lambda f: " ".join(f) or "default")
@pytest.mark.parametrize("interactive", [False, True], ids=["one-shot", "session"])
def test_the_terminal_shows_no_traceback(flags, interactive, tmp_path):
    """EC3: "neither the CLI nor the GUI crashes or shows a traceback", log lines included."""
    environment = {k: v for k, v in os.environ.items() if k not in LLM_ENV}
    environment.update(harness.service_env())  # what the CLI needs to build its Tool services
    environment.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    program = PROGRAM.format(repo=str(REPO), cli=str(REPO / "nlp_orchestrator.py"))
    how, typed, code = (["--interactive"], f"new {REQUEST}\nend\n", 0) if interactive else ([REQUEST], "", 1)

    ran = subprocess.run([sys.executable, "-c", program, *flags, "--output-dir", str(tmp_path / "out"), *how],
                         input=typed, capture_output=True, encoding="utf-8", cwd=tmp_path, env=environment, timeout=120)

    assert _complaints(ran.stdout) == [f"{FAILED}Failed to generate response: refused"], ran.stdout + ran.stderr
    assert "Traceback" not in ran.stdout + ran.stderr
    assert ran.returncode == code


# ---------------------------------------------------------------------------
# EC3: the GUI's chat
# ---------------------------------------------------------------------------

def _chat_state():
    from ui.core.state import GuiSession
    from ui.worker_cap import WorkerCap

    return GuiSession(worker_cap=WorkerCap(10, "compose"))


@every_error
@pytest.mark.parametrize("prior", [None, {"services": ["dock"], "parameters": {"protein_id": "6LU7"}}],
                         ids=["first-message", "follow-up"])
def test_the_chat_replies_and_logs_a_warning_without_a_traceback(name, prior, caplog):
    """EC3: "reply `Sorry, I couldn't parse that: <message>`; logged as a warning without a traceback"."""
    from ui.core import chat

    caplog.set_level(logging.DEBUG)
    state = _chat_state()

    try:
        chat.parse_message(fake_client(error(name)("the LLM is gone")), REQUEST, prior)
    except error(name) as caught:  # as the chat drawer does
        chat.parse_failed(state, caught)

    assert state.messages[-1]["content"] == "Sorry, I couldn't parse that: the LLM is gone"
    [record] = [r for r in caplog.records if r.name == "ui.core.chat"]
    assert record.levelno == logging.WARNING
    assert not record.exc_info and not record.exc_text and "Traceback" not in caplog.text


def test_the_chat_still_logs_a_programming_error_with_its_traceback(caplog):
    """An unchanged rule: the traceback is dropped for an `LLMError` only, not for a `RuntimeError`."""
    from ui.core import chat

    bug = RuntimeError("a bug")
    chat.parse_failed(_chat_state(), bug)

    assert [r.exc_info[1] for r in caplog.records if r.name == "ui.core.chat" and r.exc_info] == [bug]


def test_a_reply_without_json_is_still_no_json_found(monkeypatch, tmp_path, capsys):
    """Only a blank reply became an empty-reply error; text without JSON reads as before."""
    OPENAI.client(monkeypatch, OPENAI.text("I cannot help with that."))

    assert run_cli(monkeypatch, tmp_path, "--llm-provider", "openai", "--llm-model", "m", REQUEST) == 1
    assert _complaints(capsys.readouterr().out) == [f"{FAILED}No JSON found in LLM response"]


def test_the_cli_survives_a_key_that_cannot_be_sent(monkeypatch, tmp_path, capsys):
    """EC3 and EC2: no crash, and the key is not printed."""
    OPENAI.client(monkeypatch, Answer(200, b""))

    code = run_cli(monkeypatch, tmp_path, "--llm-provider", "openai", "--llm-model", "m",
                   "--llm-api-key", f"{KEY}\n", REQUEST)

    captured = capsys.readouterr()
    assert code == 1 and len(_complaints(captured.out)) == 1
    assert KEY not in captured.out + captured.err
