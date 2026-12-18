"""Stage 20, one Intent recognition module: EC1 and the public interface of
`services.llm_orchestrator.intent` (`recognize_intent`, `split_commands`, `Intent`).

The message -> (Intent, reply kind) table was recorded before the stage, per front end
(`tests/characterization/20/intent_table.json`; its own tests pin the CLI's answers and the GUI's
reply kinds). Here: both front ends, and `recognize_intent` itself, give the CLI's pre-stage
Intent for every row. The LLM is the Stage 11 `FakeLLMClient` fed each row's fixed replies.

Forks (docs/stages/20/stage.md): these checks take fork 1 (a), the GUI keeps `parse_message`
for the Intents it has no handler for, and fork 2's recommendation, the GUI asks the classifier
during an active Job as the CLI does. The rows that depend on fork 2 are the job-active rows only
the classifier recognises (`review`, `show me the parameters`, ..., and the classifier rows of
`new_to_gui`): with the classifier skipped in the GUI their GUI Intent would be None.

    python3 -m pytest tests/acceptance/20 -p no:cacheprovider
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

from services.llm_orchestrator.llm_fake import FakeLLMClient
from tests import harness

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[3]
TABLE = json.loads((REPO / "tests" / "characterization" / "20" / "intent_table.json").read_text(encoding="utf-8"))
# A command chain is the CLI's alone: it runs each segment as its own Intent (`split_commands`),
# and the GUI has no chains (fork 1), so a chain row has no one Intent both front ends share.
ROWS = [row for row in TABLE["rows"] if not row["chain"]]
CHAIN_ROWS = [row for row in TABLE["rows"] if row["chain"]]


def _id(row):
    return f"{row['message']}|{'job' if row['job_active'] else 'no job'}"


def _intent_module():
    """The new module (imported in the test, so the source checks still collect before it exists)."""
    return importlib.import_module("services.llm_orchestrator.intent")


def _public(name):
    """*name* from the intent module, else from the `services.llm_orchestrator` package."""
    module = _intent_module()
    if hasattr(module, name):
        return getattr(module, name)
    return getattr(importlib.import_module("services.llm_orchestrator"), name)


# ---------------------------------------------------------------------------
# EC1: the same Intent through both front ends
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("row", ROWS, ids=_id)
def test_both_front_ends_give_the_clis_pre_stage_intent(row):
    """EC1: "After the stage, both front ends give the CLI's pre-stage Intent for every row (Q3)"."""
    cli = harness.cli_turn(row["message"], llm_replies=row["llm_replies"], job_active=row["job_active"])
    gui = harness.gui_turn(row["message"], llm_replies=row["llm_replies"], job_active=row["job_active"])

    assert cli.intent == row["cli"]["intent"], cli.output
    assert gui.intent == row["cli"]["intent"], gui.output


@pytest.mark.parametrize("row", ROWS + TABLE["new_to_gui"], ids=_id)
def test_recognize_intent_gives_the_clis_pre_stage_intent_with_the_clis_llm_calls(row):
    """Public interface: `recognize_intent` "applies today's CLI rule: deterministic only when no
    job is active, otherwise the classifier tier after the deterministic one". The classifier is
    asked exactly when the CLI asked it (each row's replies are the CLI's LLM calls)."""
    client = FakeLLMClient(row["llm_replies"])

    intent = _intent_module().recognize_intent(row["message"], llm_client=client, job_active=row["job_active"])

    assert intent == row["cli"]["intent"]
    assert len(client.calls) == len(row["llm_replies"])


@pytest.mark.parametrize("row", CHAIN_ROWS, ids=_id)
def test_a_chain_still_runs_as_a_chain_in_the_cli(row):
    """EC1, CLI reply kinds unchanged, for the chain row: the CLI splits it and runs a chain."""
    turn = harness.cli_turn(row["message"], llm_replies=row["llm_replies"], job_active=row["job_active"])

    assert turn.reply_kind == "chain", turn.output


# Rows whose Intent the GUI gets for the first time (`new_to_gui` in the table): two job-active
# messages only the classifier recognises (forks 1 (a) and 2), and two the CLI's rule order decides
# ("undo protein center" is `undo_revision`, not a geometry command). The CLI's answers were recorded
# before the stage; the GUI's expected reply is its handler for that Intent (`reply_kind_after`).
NEW_TO_GUI = TABLE["new_to_gui"]


@pytest.mark.parametrize("row", NEW_TO_GUI, ids=_id)
def test_the_gui_takes_its_handler_for_an_intent_it_gets_for_the_first_time(row):
    """EC1: "A row whose Intent the GUI now gets for the first time (one only the classifier
    recognises, or one the CLI's rule order decides) takes the GUI's handler for that Intent"."""
    cli = harness.cli_turn(row["message"], llm_replies=row["llm_replies"], job_active=row["job_active"])
    gui = harness.gui_turn(row["message"], llm_replies=row["llm_replies"], job_active=row["job_active"])

    assert (cli.intent, cli.reply_kind) == (row["cli"]["intent"], row["cli"]["reply_kind"]), cli.output
    assert (gui.intent, gui.reply_kind) == (row["cli"]["intent"], row["gui"]["reply_kind_after"]), gui.output


REAL_DATA_GUI_ACTS = [row for row in ROWS
                      if row["real_data"] and row["job_active"] and row["gui"]["reply_kind"] not in ("parse", "no_llm")]


def test_the_real_data_example_has_messages_the_gui_acts_on():
    assert {row["message"] for row in REAL_DATA_GUI_ACTS} == {"undo", "save as x", "history"}


@pytest.mark.parametrize("row", REAL_DATA_GUI_ACTS, ids=_id)
def test_for_the_intents_the_gui_acts_on_both_front_ends_give_the_same_reply_kind(row):
    """Real-data example: "for the Intents the GUI acts on, both show the same reply kind" (with a
    Job active; with none, the CLI answers that there is no active job, as before)."""
    cli = harness.cli_turn(row["message"], llm_replies=row["llm_replies"], job_active=True)
    gui = harness.gui_turn(row["message"], llm_replies=row["llm_replies"], job_active=True)

    assert cli.reply_kind == gui.reply_kind == row["cli"]["reply_kind"], (cli.output, gui.output)


# ---------------------------------------------------------------------------
# Public interface: split_commands, Intent, the names made public
# ---------------------------------------------------------------------------

SPLIT = json.dumps({"segments": ["show the state", "save my results as trial_a"]})
SHOW_STATE = '{"intent": "show_state", "name": null}'
SAVE_A = '{"intent": "save_results", "name": "trial_a", "scope": "all"}'

# (text, job_active, the LLM's replies, segments, LLM calls); recorded with the CLI's splitting
# before the stage (`split_command_sequence`, then `_llm_split_command_sequence` when the text says
# "then", only with an active job and never for `new ...`).
SPLITS = [
    ("state and help", True, [], ["state", "help"], 0),
    ("state and help", False, [], ["state and help"], 0),
    ("change ligand to HEM and then rerun docking", True, [], ["change ligand to HEM", "rerun docking"], 0),
    ("set center 5,6,7 and box 20,20,20", True, [], ["set center 5,6,7 and box 20,20,20"], 0),
    ("new dock ATP and then run", True, [], ["new dock ATP and then run"], 0),
    ("show the state then save my results as trial_a", True, [SPLIT, SHOW_STATE, SAVE_A],
     ["show the state", "save my results as trial_a"], 3),
    ("show the state then save my results as trial_a", False, [],
     ["show the state then save my results as trial_a"], 0),
    ("show the state then frobnicate", True,
     [json.dumps({"segments": ["show the state", "frobnicate"]}), SHOW_STATE, '{"intent": "unknown"}'],
     ["show the state then frobnicate"], 3),
]


@pytest.mark.parametrize("text, job_active, replies, segments, calls", SPLITS,
                         ids=[f"{s[0]}|{'job' if s[1] else 'no job'}" for s in SPLITS])
def test_split_commands_is_the_clis_splitting(text, job_active, replies, segments, calls):
    """Public interface: `split_commands` is "today's CLI splitting, the LLM split included"."""
    client = FakeLLMClient(replies)

    assert _intent_module().split_commands(text, llm_client=client, job_active=job_active) == segments
    assert len(client.calls) == calls


def test_the_intent_module_exports_the_three_names_and_no_private_one():
    """Public interface: "A new module `services/llm_orchestrator/intent.py`, with no underscore
    name in its `__all__`"."""
    exported = set(_intent_module().__all__)

    assert {"recognize_intent", "split_commands", "Intent"} <= exported
    assert [name for name in exported if name.startswith("_")] == []


def test_an_intent_has_todays_shape():
    """Public interface: "`Intent`: a `TypedDict` of today's shape (`intent`, `name`, optional
    `scope` and `rerun`); no new keys"."""
    from typing import is_typeddict

    intent = _intent_module().Intent

    assert is_typeddict(intent)
    assert set(intent.__required_keys__) == {"intent", "name"}
    assert set(intent.__optional_keys__) == {"scope", "rerun"}


@pytest.mark.parametrize("row", [row for row in ROWS if not row["job_active"]], ids=_id)
def test_deterministic_intent_is_public_and_answers_as_before(row):
    """Public interface: "`_deterministic_intent` → `deterministic_intent`"; with no Job active the
    CLI's Intent is the deterministic tier's."""
    assert _public("deterministic_intent")(row["message"]) == row["cli"]["intent"]


def test_llm_split_command_sequence_is_public_and_splits_as_before():
    """Public interface: "`_llm_split_command_sequence` → `llm_split_command_sequence`"."""
    client = FakeLLMClient([SPLIT, SHOW_STATE, SAVE_A])

    segments = _public("llm_split_command_sequence")(client, "show the state then save my results as trial_a")

    assert segments == ["show the state", "save my results as trial_a"]


@pytest.mark.parametrize("row", [row for row in ROWS + NEW_TO_GUI if not row["job_active"]], ids=_id)
def test_with_no_llm_client_recognize_intent_is_the_deterministic_tier_alone(row):
    """Public interface: "with no `llm_client`, the deterministic tier alone (`None` when it does not
    match)", also with a Job active (the GUI with no LLM set up). With no Job the CLI's recorded
    Intent is the deterministic tier's."""
    for job_active in (False, True):
        assert _intent_module().recognize_intent(row["message"], llm_client=None,
                                                 job_active=job_active) == row["cli"]["intent"]


@pytest.mark.parametrize("row", TABLE["gui_without_llm"], ids=_id)
def test_the_gui_with_no_llm_recognises_with_the_deterministic_tier_alone(row):
    """Public interface (no `llm_client`) through the GUI: "review" is None, "history" `show_history`."""
    expected = {r["message"]: r["cli"]["intent"] for r in ROWS if not r["job_active"]}[row["message"]]

    assert harness.gui_turn(row["message"], job_active=row["job_active"], llm=False).intent == expected


# The GUI's pre-checks, moved into the module (public); values recorded with today's functions.
DETECTORS = [
    ("detect_run_command", "run", True), ("detect_run_command", "start docking", True),
    ("detect_run_command", "run 6lu7", False), ("detect_run_command", "dock HEM into 6LU7", False),
    ("detect_protein_geometry_command", "use protein center", "center"),
    ("detect_protein_geometry_command", "cover the whole protein", "box_size"),
    ("detect_protein_geometry_command", "cover the whole protein pocket", None),
    ("detect_protein_geometry_command", "set center to 1,2,3", None),
    ("detect_docking_algorithm_command", "use vina", {"algorithm": "vina", "rerun": False}),
    ("detect_docking_algorithm_command", "dock with moldina", {"algorithm": "moldina", "rerun": True}),
    ("detect_docking_algorithm_command", "dock 6lu7 with ATP", None),
    ("detect_docking_algorithm_command", "use gnina", None),
]


@pytest.mark.parametrize("name, text, expected", DETECTORS, ids=[f"{d[0]}|{d[1]}" for d in DETECTORS])
def test_the_gui_pre_checks_live_in_the_intent_module(name, text, expected):
    """Public interface: "`detect_run_command`, `detect_protein_geometry_command` and
    `detect_docking_algorithm_command` move into the module (public)", answering as before."""
    assert getattr(_intent_module(), name)(text) == expected
