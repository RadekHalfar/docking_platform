"""Stage 12, what an LLM may answer: EC1 (request shape), EC2 (Parameter shape), EC5 (JSON, intent, name).

    python3 -m pytest tests/acceptance/12/test_stage12_llm_replies.py -p no:cacheprovider
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys

import pytest
from stage12_support import (
    BOX,
    BOXED_REQUEST,
    FAILED,
    LLM_ENV,
    PARAMETERS,
    PROTEIN_FILE,
    REPO,
    REQUEST,
    STEPS,
    chat,
    cli,
    complaints,
    fake_client,
    gui_state,
    job_folders,
    workflow_reply,
)

from services.llm_orchestrator import (
    LLMError,
    WorkflowParser,
    classify_session_intent,
    extract_updates_from_command_with_llm,
    extract_updates_with_llm,
    llm_split_command_sequence,
    parse_followup_with_llm,
    parse_workflow_with_llm,
)
from tests import harness

pytestmark = pytest.mark.acceptance

PLAIN = "dock it"  # names nothing that adds a visualize Step


def _reply_error():
    from services.llm_orchestrator.workflow_llm_parser import LLMReplyError

    return LLMReplyError


def _parse(reply, request=PLAIN):
    return parse_workflow_with_llm(fake_client(reply if isinstance(reply, str) else json.dumps(reply)), request)


# ---------------------------------------------------------------------------
# EC1: the request's shape
# ---------------------------------------------------------------------------

GOOD = {"services": ["dock"], "parameters": PARAMETERS}
REJECTED = {
    "services absent": ({"parameters": PARAMETERS}, "services"),
    "services null": ({**GOOD, "services": None}, "services"),
    "services a string": ({**GOOD, "services": "dock"}, "services"),
    "services a number": ({**GOOD, "services": 4}, "services"),
    "services an object": ({**GOOD, "services": {"dock": True}}, "services"),
    "services holds null": ({**GOOD, "services": ["dock", None]}, "services"),
    "services holds a list": ({**GOOD, "services": ["dock", ["visualize"]]}, "services"),
    "no known Step": ({**GOOD, "services": ["fold", "d", "o"]}, "services"),
    "parameters null": ({**GOOD, "parameters": None}, "parameters"),
    "parameters a string": ({**GOOD, "parameters": "6LU7"}, "parameters"),
    "parameters a number": ({**GOOD, "parameters": 7.4}, "parameters"),
    "parameters a list": ({**GOOD, "parameters": ["6LU7"]}, "parameters"),
    "parameters an empty list": ({**GOOD, "parameters": []}, "parameters"),
}
rejected = pytest.mark.parametrize("case", REJECTED)


def test_the_errors_place_among_the_others():
    """Decided: "`LLMReplyError` is a `ValueError`, not an `LLMError`"; exported by the package."""
    import services.llm_orchestrator as package

    assert package.LLMReplyError is _reply_error()
    assert issubclass(_reply_error(), ValueError) and not issubclass(_reply_error(), LLMError)


@rejected
def test_a_rejected_reply_names_its_field(case):
    """EC1, the shape table."""
    reply, field = REJECTED[case]

    with pytest.raises(_reply_error()) as raised:
        _parse(reply)

    assert raised.value.field == field and field in str(raised.value)


def test_no_known_step_is_rejected_even_when_the_request_asks_to_visualize():
    with pytest.raises(_reply_error()) as raised:
        _parse({**GOOD, "services": ["fold"]}, "fold it and visualize")

    assert raised.value.field == "services"


def test_a_reply_without_json_keeps_its_text():
    """"A reply without JSON raises it with `field=None` and today's text"."""
    with pytest.raises(_reply_error(), match="^No JSON found in LLM response$") as raised:
        _parse("I cannot help with that.")
    assert raised.value.field is None

    with pytest.raises(_reply_error(), match="^No JSON found in LLM response$") as raised:
        parse_followup_with_llm(fake_client("Sorry."), PLAIN, {"protein_id": "6LU7"}, [])
    assert raised.value.field is None


@pytest.mark.parametrize("services, kept", [
    (["fold", "dock", "Dock", "prepare_protein"], ["dock", "prepare_protein"]),
    ([], []),
    (STEPS, STEPS),
])
def test_unknown_steps_are_left_out(services, kept):
    """"`services` a list with some unknown Steps: these are left out"; "`[]`: accepted, as today"."""
    assert _parse({**GOOD, "services": services})["services"] == kept


def test_absent_parameters_are_empty():
    assert _parse({"services": ["dock"]})["parameters"] == {}


@rejected
def test_the_cli_prints_one_line_and_exits_1(case, monkeypatch, tmp_path, capsys):
    """EC1: "prints one `❌ Failed to process workflow: …` line and exits 1"; "no Job folder is made";
    neither shows "or logs a traceback"."""
    reply, _field = REJECTED[case]
    with pytest.raises(_reply_error()) as expected:
        _parse(reply)
    logged: list = []
    handler = logging.Handler()
    handler.emit = logged.append
    cli_log = logging.getLogger("nlp_orchestrator")
    cli_log.addHandler(handler)
    try:
        code, _client, tools = cli(monkeypatch, tmp_path / "out", REQUEST, replies=[json.dumps(reply)])
    finally:
        cli_log.removeHandler(handler)

    captured = capsys.readouterr()
    assert code == 1 and complaints(captured.out) == [f"{FAILED}{expected.value}"]
    assert "Traceback" not in captured.out + captured.err
    assert [r.getMessage() for r in logged if r.exc_info] == []
    assert job_folders(tmp_path / "out") == [] and tools.calls == []


@rejected
def test_the_chat_says_it_could_not_parse_that(case, caplog):
    """EC1: "the chat replies `Sorry, I couldn't parse that: …`", without a traceback in the log."""
    caplog.set_level(logging.DEBUG)
    reply, field = REJECTED[case]
    state = gui_state()
    form, params = dict(state.form), dict(state.params)

    said = chat(state, fake_client(json.dumps(reply)), PLAIN)

    assert said.startswith("Sorry, I couldn't parse that: ") and field in said
    assert (state.form, state.params) == (form, params)
    assert [r.getMessage() for r in caplog.records if r.exc_info] == []


# The CLI as the user starts it: its logging goes to the terminal only when it is the main program.
PROGRAM = """
import runpy, sys
sys.path.insert(0, {repo!r})
from services.llm_orchestrator.llm_factory import LLM_PROVIDERS, LLMProvider
from services.llm_orchestrator.llm_fake import FakeLLMClient

client = FakeLLMClient([{reply!r}])
LLM_PROVIDERS["fake"] = LLMProvider(label="A fake", takes_api_key=False, build=lambda **_: client)
sys.argv = ["nlp_orchestrator.py", "--llm-provider", "fake", "--llm-model", "m", *sys.argv[1:]]
runpy.run_path({cli!r}, run_name="__main__")
"""
REFUSED = {
    "a wrong shape (EC1)": (json.dumps({**GOOD, "parameters": None}), [], "parameters"),
    "a contradiction (EC8)": (workflow_reply(**PARAMETERS), ["--protein-file", str(PROTEIN_FILE)], "6LU7"),
}


@pytest.mark.parametrize("flags", [[], ["--verbose", "normal"], ["--debug"]], ids=lambda f: " ".join(f) or "default")
@pytest.mark.parametrize("case", REFUSED)
def test_the_terminal_shows_no_traceback(case, flags, tmp_path):
    reply, args, named = REFUSED[case]
    environment = {k: v for k, v in os.environ.items() if k not in LLM_ENV}
    environment.update(harness.service_env())  # what the CLI needs to build its Tool services
    environment.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    program = PROGRAM.format(repo=str(REPO), cli=str(REPO / "nlp_orchestrator.py"), reply=reply)

    ran = subprocess.run([sys.executable, "-c", program, *flags, "--output-dir", str(tmp_path / "out"), *args,
                          BOXED_REQUEST],
                         input="", capture_output=True, encoding="utf-8", cwd=tmp_path, env=environment, timeout=120)

    assert len(complaints(ran.stdout)) == 1, ran.stdout + ran.stderr
    [complaint] = complaints(ran.stdout)
    assert complaint.startswith(FAILED) and named in complaint
    assert "Traceback" not in ran.stdout + ran.stderr
    assert ran.returncode == 1 and job_folders(tmp_path / "out") == []


# ---------------------------------------------------------------------------
# EC2: the Parameters' shape
# ---------------------------------------------------------------------------

def _parser():
    parser = WorkflowParser()
    parser.validate_workflow({"services": ["dock"], "parameters": {}})
    return parser


READ_PARAMETERS = {
    "parse_workflow_with_llm": lambda p, text: parse_workflow_with_llm(
        fake_client(json.dumps({"services": ["dock"], "parameters": p})), text)["parameters"],
    "parse_followup_with_llm": lambda p, text: parse_followup_with_llm(
        fake_client(json.dumps({"services_add": [], "parameters": p})), text, {"protein_id": "6LU7"}, [])["parameters"],
    "extract_updates_with_llm": lambda p, text: extract_updates_with_llm(
        fake_client(json.dumps({"parameter_updates": p})), _parser(), text, "protein_id"),
    "extract_updates_from_command_with_llm": lambda p, text: extract_updates_from_command_with_llm(
        fake_client(json.dumps({"parameter_updates": p})), text),
}
#: `PLAIN` with the box numbers of `NUMBERS` typed in, so a reply that gives one of those boxes gives
#: the user's own numbers and is kept (amended 2026-12-24: a box number the user's text does not hold
#: is dropped). It names nothing that adds a visualize Step.
BOX_TYPED = "dock it at 1 2 3, 1.5 wide"
# Per Parameter: values of the wrong shape, values of the right one.
TEXT = ([None, "", "  ", 5, True, ["x"], {"x": 1}], ["1abc", " x "])
NAMES = ([None, "ATP", 5, True, {"ATP": 2}, ["ATP", None], ["ATP", 5], ["ATP", " "], [["ATP"]]], [["ATP"], ["ATP", "HEM"]])
NUMBERS = ([None, "1 2 3", 5, False, {"x": 1}], [[1, 2, 3], [1.5]])
NUMBER = ([None, True, [7], {"x": 7}], [7, 6.5, "7"])
SHAPES = {
    **dict.fromkeys(["protein_id", "protein_file", "ligand_folder", "docking_algorithm"], TEXT),
    **dict.fromkeys(["ligand_ids", "ligand_files"], NAMES),
    **dict.fromkeys(["center", "box_size"], NUMBERS),
    **dict.fromkeys(["ph", "exhaustiveness", "cpu", "population", "num_modes", "energy_range"], NUMBER),
    # Amended 2026-12-24: a key the parameter table does not hold is dropped whatever its shape
    # (R9-4), so this Parameter has no value that is kept.
    "some_other_key": ([None, "x", 1, False, [], {"x": 1}], []),
}


@pytest.mark.parametrize("parameter", SHAPES)
@pytest.mark.parametrize("function", READ_PARAMETERS)
def test_a_parameter_of_the_wrong_shape_is_left_out(function, parameter):
    """EC2: "a value of the wrong shape is left out, as if the LLM had not given it"; the others stay.

    Amended 2026-12-24: `some_other_key` is a key the parameter table does not hold, so every value of
    it is dropped, whatever its shape; `remove_waters`, which the table does hold, stays."""
    wrong, right = SHAPES[parameter]
    text = BOX_TYPED if parameter in ("center", "box_size") else PLAIN
    other = {"remove_waters": True}

    for value in wrong:
        assert READ_PARAMETERS[function]({parameter: value, **other}, text) == other, value
    for value in right:
        assert READ_PARAMETERS[function]({parameter: value, **other}, text) == {parameter: value, **other}, value


@pytest.mark.parametrize("value", [None, "x", 5, {"x": 1}], ids=repr)
def test_a_follow_up_stays_lenient(value):
    """Decided: "`parse_followup_with_llm` stays lenient about `parameters` and `services_add` (empty when wrong)"."""
    reply = {"services_add": value, "parameters": value if not isinstance(value, dict) else ["x"]}

    parsed = parse_followup_with_llm(fake_client(json.dumps(reply)), PLAIN, {"protein_id": "6LU7"}, ["dock"])

    assert parsed == {"services_add": [], "parameters": {}}


def test_a_left_out_parameter_is_asked_for(monkeypatch, tmp_path, capsys):
    """EC2 through the CLI: a string where the ligands' list belongs is a missing Parameter."""
    asked: list = []
    code, _client, _tools = cli(
        monkeypatch, tmp_path / "out", "--clarification-mode", "legacy", BOXED_REQUEST,
        replies=[workflow_reply(protein_id="6LU7", ligand_ids="ATP", **BOX)], answers=["HEM", "n"], asked=asked)

    assert code == 0, capsys.readouterr().out
    assert asked[0].startswith("I am missing ligand IDs.")


# ---------------------------------------------------------------------------
# EC5: finding the JSON
# ---------------------------------------------------------------------------

READERS = {
    "parse_workflow_with_llm": (
        {"services": ["dock"], "parameters": {"ph": 6}}, {"services": ["dock"], "parameters": {"ph": 6}},
        lambda c: {k: v for k, v in parse_workflow_with_llm(c, PLAIN).items() if k in ("services", "parameters")}),
    "parse_followup_with_llm, parameters": (
        {"parameters": {"ph": 6}}, {"services_add": [], "parameters": {"ph": 6}},
        lambda c: parse_followup_with_llm(c, PLAIN, {"protein_id": "6LU7"}, [])),
    "parse_followup_with_llm, services_add": (
        {"services_add": ["dock"]}, {"services_add": ["dock"], "parameters": {}},
        lambda c: parse_followup_with_llm(c, PLAIN, {"protein_id": "6LU7"}, [])),
    "extract_updates_with_llm": (
        {"parameter_updates": {"ph": 6}}, {"ph": 6}, lambda c: extract_updates_with_llm(c, _parser(), "six", "ph")),
    "extract_updates_from_command_with_llm": (
        {"parameter_updates": {"ph": 6}}, {"ph": 6}, lambda c: extract_updates_from_command_with_llm(c, "set it")),
    "llm_split_command_sequence": (
        {"segments": ["state", "save results as a"]}, ["state", "save results as a"],
        lambda c: llm_split_command_sequence(c, "state then save results as a")),
    "classify_session_intent": (
        {"intent": "show_state"}, "show_state", lambda c: classify_session_intent(c, "frobnicate the widget")["intent"]),
}
AROUND = {
    "another object first": '{"thought": "easy"}\n%s',
    "another object after": '%s\n{"thought": "done"}',
    "braces in the prose before": "Given {protein} and {a: b}, I read: %s",
    "braces in the prose after": "%s\nwhere {x} is a placeholder }",
    "a lone brace first": "{ %s",
}


@pytest.mark.parametrize("around", AROUND)
@pytest.mark.parametrize("reader", READERS)
def test_the_json_is_found(reader, around):
    """EC5: "A reply with two objects, or with braces in its prose, is read"."""
    payload, expected, read = READERS[reader]

    assert read(fake_client(AROUND[around] % json.dumps(payload))) == expected


@pytest.mark.parametrize("reader", READERS)
def test_the_first_object_with_the_key_wins(reader):
    payload, expected, read = READERS[reader]
    later = {"services": ["visualize"], "parameters": {"ph": 1}, "services_add": ["visualize"], "intent": "help",
             "parameter_updates": {"ph": 1}, "segments": ["help", "state"]}

    assert read(fake_client(f"{json.dumps(payload)} or {json.dumps(later)}")) == expected


# ---------------------------------------------------------------------------
# EC5: the intent and the name
# ---------------------------------------------------------------------------

ODD = [None, 5, 5.5, True, "", "no_such_word", [], ["save_results"], {}, {"intent": "help"}]


@pytest.mark.parametrize("intent", ODD, ids=repr)
def test_an_odd_intent_is_unknown(intent):
    """"an `intent` that is not a known string is `"unknown"`"."""
    reply = json.dumps({"intent": intent, "name": None})

    assert classify_session_intent(fake_client(reply), "frobnicate the widget")["intent"] == "unknown"


@pytest.mark.parametrize("name, read", [
    ("trial", "trial"), (5, "5"), (5.5, "5.5"), (-1, "-1"), (None, None), (True, None), (False, None),
    ([], None), (["a"], None), ({"a": 1}, None),
], ids=repr)
def test_the_name_is_a_string_or_none(name, read):
    """"`name`: a string as is, a number as its text (`5` → `"5"`), anything else `None`"."""
    reply = json.dumps({"intent": "save_results", "name": name})

    assert classify_session_intent(fake_client(reply), "frobnicate the widget")["name"] == read


@pytest.mark.parametrize("name", [5, 5.5, True, ["a"], {"a": 1}, None], ids=repr)
@pytest.mark.parametrize("intent", ["save_results", "undo_revision", "search_ligand", "set_docking_algorithm",
                                    "set_protein_geometry", ["save_results"]], ids=str)
def test_the_command_that_follows_does_not_crash(intent, name, monkeypatch, tmp_path):
    """EC5: "never crashes `classify_session_intent` or the CLI command that follows". Every question
    the command asks is answered with Enter."""
    from session_driver import CliDriver

    front = CliDriver(tmp_path, monkeypatch)
    front.start()
    read = classify_session_intent(fake_client(json.dumps({"intent": intent, "name": name})), "frobnicate the widget")

    front.dispatch(read, "frobnicate the widget", "", "", "")

    if intent == "save_results" and name == 5:
        assert front.saved() == ["5"]
