"""Stage 23, EC4 (one parameter table: R9-4, R9-11, R9-27, R6-A1, R10-22) and EC5 (an LLM reply's box
numbers: R9-14, `.scratch/stage12b-findings/issues/03`, `.scratch/stage13-findings/issues/04`).

The four LLM readers are fed by a `FakeLLMClient`; the front ends are the CLI's `main()` (Stage 12's
scripted runner) and the GUI chat's parse (`ui.core.chat.parse_message` and
`apply_parsed_message`, through Stage 12's `chat`). Source checks read the parsed code, so comments
and docstrings do not count.

    python3 -m pytest tests/acceptance/23/test_stage23_parameters.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
import json
import re

import pytest
from stage23_support import (
    REPO,
    chat,
    cli,
    rel,
    saved_parameters,
    string_constants,
    tree,
    updates_reply,
    workflow_reply,
)

from services.llm_orchestrator import (
    LLMError,
    WorkflowParser,
    extract_updates_from_command_with_llm,
    extract_updates_with_llm,
    parse_followup_with_llm,
    parse_workflow_with_llm,
)
from services.llm_orchestrator.llm_base import LLMTransportError
from services.llm_orchestrator.llm_fake import FakeLLMClient

pytestmark = pytest.mark.acceptance

PACKAGE = REPO / "services" / "llm_orchestrator"
CLI = REPO / "nlp_orchestrator.py"


def _parser():
    parser = WorkflowParser()
    parser.validate_workflow({"services": ["dock"], "parameters": {}})
    return parser


#: Each LLM reader: what it returns for *parameters* in its reply to *text*.
READERS = {
    "parse_workflow_with_llm": lambda text, p: parse_workflow_with_llm(
        FakeLLMClient([json.dumps({"services": ["dock"], "parameters": p})]), text)["parameters"],
    "parse_followup_with_llm": lambda text, p: parse_followup_with_llm(
        FakeLLMClient([json.dumps({"services_add": [], "parameters": p})]), text, {"protein_id": "6LU7"}, [])["parameters"],
    "extract_updates_with_llm": lambda text, p: extract_updates_with_llm(
        FakeLLMClient([json.dumps({"parameter_updates": p})]), _parser(), text, "center"),
    "extract_updates_from_command_with_llm": lambda text, p: extract_updates_from_command_with_llm(
        FakeLLMClient([json.dumps({"parameter_updates": p})]), text),
}
readers = pytest.mark.parametrize("reader", READERS)


def _table():
    from services.llm_orchestrator.workflow_definition import PARAMETERS

    return PARAMETERS


# ---------------------------------------------------------------------------
# EC4: the parameter table
# ---------------------------------------------------------------------------

def test_the_table_holds_every_parameter_and_the_defaults_are_derived_from_it():
    """Public interface: "`PARAMETERS: Mapping[str, ParameterSpec]`, where `ParameterSpec` has
    `name`, `shape`, `default`, `steps`, `llm_settable` and `prompt`. `DEFAULT_PARAMETERS` and
    `CORE_PARAMS` stay as derived names."""
    from services.llm_orchestrator.workflow_definition import CORE_PARAMS, DEFAULT_PARAMETERS

    table = _table()
    for name, spec in table.items():
        assert spec.name == name
        for field in ("shape", "default", "steps", "llm_settable", "prompt"):
            assert hasattr(spec, field), (name, field)
    assert set(DEFAULT_PARAMETERS) | set(CORE_PARAMS) <= set(table)
    assert {name: table[name].default for name in DEFAULT_PARAMETERS} == DEFAULT_PARAMETERS


@pytest.mark.parametrize("key", ["some_other_key", "seed", "output_dir"])
@readers
def test_a_key_the_table_does_not_hold_is_dropped(reader, key):
    """EC4: "A key in an LLM reply that the parameter table does not hold is dropped from all four
    LLM readers' results" (R9-4: `seed`; R11's `output_dir` reaching the Tool calls)."""
    assert key not in _table()

    assert READERS[reader]("set it", {key: 42, "remove_waters": True}) == {"remove_waters": True}


def _defaults_restated(path, call_names=("get", "setdefault", "pop")) -> list:
    """`<x>.get("<parameter>", <its default>)` and the like in *path*: a default of the table
    written again."""
    from services.llm_orchestrator.workflow_definition import DEFAULT_PARAMETERS

    found = []
    for node in ast.walk(tree(path)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in call_names
                and len(node.args) >= 2 and isinstance(node.args[0], ast.Constant)):
            continue
        key = node.args[0].value
        if key not in DEFAULT_PARAMETERS:
            continue
        try:
            value = ast.literal_eval(node.args[1])
        except ValueError:
            continue
        if value == DEFAULT_PARAMETERS[key] and value is not None:
            found.append(f"{rel(path)}:{node.lineno} {key}={value!r}")
    return found


@pytest.mark.parametrize("module", ["step_table.py", "workflow_parser.py"])
def test_no_default_is_written_again_in_the_steps_or_the_parser(module):
    """EC4: "a source search finds none of `DEFAULT_PARAMETERS`' values restated in `step_table.py`,
    `workflow_parser.py`'s fill loop"."""
    assert _defaults_restated(PACKAGE / module) == []


def _prompt_defaults(path) -> list:
    """Lines of *path*'s string constants that name a parameter, say "default" and give its
    default value: a prompt's default written by hand."""
    from services.llm_orchestrator.workflow_definition import DEFAULT_PARAMETERS

    found = []
    for node in string_constants(path):
        for line in node.value.splitlines():
            if "default" not in line.lower():
                continue
            for key, value in DEFAULT_PARAMETERS.items():
                if value is None or isinstance(value, (bool, dict)):
                    continue
                if re.search(rf"\b{re.escape(key)}\b", line) and re.search(rf"(?<![\w.]){re.escape(str(value))}(?![\w.])", line):
                    found.append(f"{rel(path)}:{node.lineno} {key}: {line.strip()}")
    return found


def test_no_prompt_writes_a_default_by_hand():
    """EC4: "... or the prompt text": the LLM readers' prompts take their parameter text from the
    table, so no string in the package's code restates a default beside its parameter's name."""
    offenders = [f for path in sorted(PACKAGE.glob("*.py")) if path.name != "workflow_definition.py"
                 for f in _prompt_defaults(path)]
    assert offenders == [], "\n".join(offenders)


def test_the_request_prompt_carries_each_settable_parameters_text_from_the_table():
    """Scope: "one parameter table (... LLM-settable, prompt text) from which ... the prompt's
    parameter text [is] derived"."""
    client = FakeLLMClient([json.dumps({"services": ["dock"], "parameters": {}})])
    parse_workflow_with_llm(client, "dock it")
    [(prompt, system, _temperature)] = client.calls
    sent = f"{system}\n{prompt}"

    missing = [spec.name for spec in _table().values() if spec.llm_settable and spec.prompt not in sent]
    assert missing == []


def _parameter_lists(path) -> list:
    """String constants of *path* that list three or more parameter names in a row, comma-separated:
    an allowed-field list written by hand."""
    names = "|".join(sorted((re.escape(n) for n in _table()), key=len, reverse=True))
    pattern = re.compile(rf"\b(?:{names})\b\s*,\s*\b(?:{names})\b\s*,\s*\b(?:{names})\b")
    return [f"{rel(path)}:{n.lineno}" for n in string_constants(path) if pattern.search(n.value)]


def test_the_allowed_field_lists_are_not_written_by_hand():
    """EC4: "The allowed-field lists are derived from the table" (R9-30: "the allowed-field list
    repeated six times")."""
    offenders = [f for path in [*sorted(PACKAGE.glob("*.py")), CLI] if path.name != "workflow_definition.py"
                 for f in _parameter_lists(path)]
    assert offenders == []


@pytest.mark.parametrize("reader", ["extract_updates_with_llm", "extract_updates_from_command_with_llm"])
def test_each_update_reader_offers_every_settable_parameter(reader):
    """EC4: the allowed fields each update reader sends are the table's LLM-settable parameters."""
    client = FakeLLMClient([json.dumps({"parameter_updates": {}})])
    if reader == "extract_updates_with_llm":
        extract_updates_with_llm(client, _parser(), "six", "ph")
    else:
        extract_updates_from_command_with_llm(client, "set it")
    [(prompt, system, _temperature)] = client.calls
    sent = f"{system}\n{prompt}"

    assert [s.name for s in _table().values() if s.llm_settable and not re.search(rf"\b{s.name}\b", sent)] == []


def _read_change():
    from services.llm_orchestrator.workflow_llm_parser import read_change

    return read_change


def test_the_one_change_reader_raises_an_llm_failure():
    """EC4: "One function reads a parameter change for both front ends. An `LLMError` there reaches
    the user as a typed failure, not `{}`"; public interface: `read_change(user_input, *, llm,
    current) -> ParameterChange`."""
    with pytest.raises(LLMError, match="the provider is down"):
        _read_change()("set center to 1 2 3", llm=FakeLLMClient([LLMTransportError("the provider is down")]),
                       current={"protein_id": "6LU7", "ligand_ids": ["ATP"]})


def test_both_front_ends_read_a_change_through_the_one_reader():
    """EC4: "One function reads a parameter change for both front ends"."""
    def calls_it(path):
        return any(isinstance(n, ast.Name) and n.id == "read_change"
                   or isinstance(n, ast.Attribute) and n.attr == "read_change" for n in ast.walk(tree(path)))

    gui = [p for p in sorted((REPO / "ui").rglob("*.py")) if calls_it(p)]
    assert calls_it(CLI) and gui, ("nlp_orchestrator.py", [rel(p) for p in gui])


def test_a_cli_change_the_llm_cannot_read_tells_the_user_why(monkeypatch, tmp_path, capsys):
    """EC4: "An `LLMError` there reaches the user as a typed failure, not `{}`": the CLI's Session
    command names the failure and changes nothing (today it says nothing changed)."""
    box = {"center": [1, 2, 3], "box_size": [20, 20, 20]}
    request = "Dock 6lu7 with ATP, center 1 2 3, box 20 20 20"
    code, _client, _tools = cli(
        monkeypatch, tmp_path / "out", "--interactive",
        replies=[workflow_reply(protein_id="6LU7", ligand_ids=["ATP"], **box),
                 LLMTransportError("the provider is down"), LLMTransportError("the provider is down")],
        answers=[f"new {request}", "n", "set the exhaustiveness to 16", "end"])

    out = capsys.readouterr().out
    assert code == 0, out
    assert "the provider is down" in out, out
    assert saved_parameters(tmp_path / "out")["exhaustiveness"] == 8


def test_a_gui_change_the_llm_cannot_read_tells_the_user_why():
    """EC4, the GUI's half of the same row."""
    state = _blank_gui()
    said = chat(state, FakeLLMClient([LLMTransportError("the provider is down")]), "set the exhaustiveness to 16")

    assert "the provider is down" in said


def _literal_policy(path) -> list:
    """Calls in *path* given `temperature=` or `timeout=` as a number written in place, alone or
    in an expression."""
    found = []
    for node in ast.walk(tree(path)):
        if isinstance(node, ast.Call):
            for keyword in node.keywords:
                if keyword.arg in ("temperature", "timeout") and any(
                        isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool)
                        for n in ast.walk(keyword.value)):
                    found.append(f"{rel(path)}:{node.lineno} {keyword.arg}")
    return found


def test_temperature_and_the_timeouts_come_from_config():
    """EC4: "`temperature` and the inline timeouts come from checked-in config" (R9-27: seven
    `temperature=0.1`, the conversion timeout `max(300, 5·n)`, the health `timeout=10`)."""
    offenders = [f for path in [*sorted(PACKAGE.rglob("*.py")), CLI] for f in _literal_policy(path)]
    assert offenders == [], "\n".join(offenders)


# ---------------------------------------------------------------------------
# EC5: an LLM reply's box numbers
# ---------------------------------------------------------------------------

BOXES = {
    "an invented centre": ("dock it here", {"center": [10, 20, 30]}, set()),
    "an invented size": ("dock it here", {"box_size": [25, 30, 35]}, set()),
    "a lost minus sign": ("centre -10.7 12.4 68.9, box 24 24 24",
                          {"center": [10.7, 12.4, 68.9], "box_size": [24, 24, 24]}, {"box_size"}),
    "one invented number": ("centre 1 2 3", {"center": [1, 2, 4]}, set()),
    "a typed box": ("centre -12, 5, 3 and box 20 20 20", {"center": [-12, 5, 3], "box_size": [20, 20, 20]},
                    {"center", "box_size"}),
    "a typed box in decimals": ("centre -12.0, 5.5, 3 and box 20.0, 22, 24",
                                {"center": [-12, 5.5, 3.0], "box_size": [20, 22.0, 24]}, {"center", "box_size"}),
}


@pytest.mark.parametrize("case", BOXES)
@readers
def test_a_box_number_the_user_did_not_type_drops_that_box(reader, case):
    """EC5: "A reply whose `center` or `box_size` holds a number the user's text does not, sign
    included, has that box dropped"; "A box the user typed is kept"; the lost-minus reproduction
    (`.scratch/stage12b-findings/issues/03`) is a row. Other keys are kept."""
    text, box, kept = BOXES[case]

    read = READERS[reader](text, {**box, "remove_waters": True})

    assert read.get("remove_waters") is True
    for key in ("center", "box_size"):
        if key in kept:
            assert read[key] == box[key], key
        else:
            assert key not in read, (key, read)


@pytest.mark.parametrize("target, box", [("center", [10, 20, 30]), ("box_size", [25, 30, 35])])
def test_a_clarification_answer_of_y_gives_no_box(target, box):
    """EC5: "The "y" clarification answer ... [is a row]" (`.scratch/stage13-findings/issues/04`: the
    prompt's example box became the answer)."""
    client = FakeLLMClient([updates_reply(**{target: box})])

    assert extract_updates_with_llm(client, _parser(), "y", target) == {}


def test_the_cli_asks_again_for_a_box_the_user_did_not_give(monkeypatch, tmp_path):
    """EC5: "The front end asks for the box again, as it does when none was given" (the CLI's legacy
    clarification)."""
    request = "Download 6lu7 and ATP, prepare and dock"
    asked = {}
    for name, box in {"none": {}, "invented": {"center": [10, 20, 30], "box_size": [25, 30, 35]}}.items():
        questions: list = []
        cli(monkeypatch, tmp_path / name, "--clarification-mode", "legacy", request,
            replies=[workflow_reply(protein_id="6LU7", ligand_ids=["ATP"], **box)], asked=questions)
        asked[name] = questions[:1]

    assert asked["none"] and "center" in asked["none"][0].lower()
    assert asked["invented"] == asked["none"]


def test_the_cli_asks_again_after_an_answer_of_y(monkeypatch, tmp_path):
    """EC5: the "y" row through the CLI's hybrid clarification: the centre question is asked again,
    not filled with the prompt's example."""
    down = LLMTransportError("no wording")
    questions: list = []
    cli(monkeypatch, tmp_path / "out", "--clarification-mode", "hybrid", "Download 6lu7 and ATP, prepare and dock",
        replies=[workflow_reply(protein_id="6LU7", ligand_ids=["ATP"]), down,
                 updates_reply(center=[10, 20, 30]), down, down, down],
        answers=["y"], asked=questions)

    assert len(questions) >= 2 and "center" in questions[0].lower(), questions
    assert questions[1] == questions[0], questions


def test_the_cli_keeps_a_typed_minus_sign(monkeypatch, tmp_path):
    """Real-data example: "A request "dock MK1 into 1HSG at -12, 5, 3" keeps the minus sign": a
    reply that loses it is not docked; one that keeps it is saved as typed."""
    request = "dock MK1 into 1HSG at -12, 5, 3 with a box of 20 20 20"
    lost: list = []
    cli(monkeypatch, tmp_path / "lost", "--clarification-mode", "legacy", request,
        replies=[workflow_reply(protein_id="1HSG", ligand_ids=["MK1"], center=[12, 5, 3], box_size=[20, 20, 20])],
        asked=lost)
    assert lost and "center" in lost[0].lower(), lost

    cli(monkeypatch, tmp_path / "kept", "--clarification-mode", "legacy", request,
        replies=[workflow_reply(protein_id="1HSG", ligand_ids=["MK1"], center=[-12, 5, 3], box_size=[20, 20, 20])],
        answers=["n"])
    assert saved_parameters(tmp_path / "kept")["center"] == [-12.0, 5.0, 3.0]


def _blank_gui():
    from ui.core.state import GuiSession
    from ui.worker_cap import WorkerCap

    return GuiSession(worker_cap=WorkerCap(10, "compose"))


def test_the_gui_asks_again_for_a_box_the_user_did_not_give():
    """EC5, the GUI chat: a reply with an invented box is answered as one with no box, and the
    form's box stays empty."""
    from ui.core.form import BOX_FORM_KEYS

    said, forms = {}, {}
    for name, box in {"none": {}, "invented": {"center": [10, 20, 30], "box_size": [25, 30, 35]}}.items():
        state = _blank_gui()
        said[name] = chat(state, FakeLLMClient([workflow_reply(protein_id="6LU7", ligand_ids=["ATP"], **box)]),
                          "Download 6lu7 and ATP, prepare and dock")
        forms[name] = [state.form.get(key) for key in BOX_FORM_KEYS]

    assert "center" in said["none"].lower()
    assert said["invented"] == said["none"] and forms["invented"] == forms["none"]
