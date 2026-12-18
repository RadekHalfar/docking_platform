"""Characterisation for Stage 20: the message -> (Intent, reply kind) table of both front ends,
recorded against the code before the stage (`intent_table.json`). Green before and after it.

Each row is one chat message, typed with no Job active or with one active, the LLM a
`FakeLLMClient` fed the row's `llm_replies` (the classifier's reply, when the CLI asks for one).
What is pinned:
- the CLI's Intent and reply kind, for every row;
- the GUI's reply kind, for every row (its Intent changes by design: Stage 20 makes it the CLI's,
  which `tests/acceptance/20` checks; `gui.intent_before` records what it was, and is not checked);
- the GUI's reply kind when no LLM is set up (`gui_without_llm`);
- for `new_to_gui`, the rows whose Intent the GUI gets for the first time (one only the classifier
  recognises, or one the CLI's rule order decides): the CLI's Intent and reply kind only. The GUI's
  reply there changes by design (`gui.reply_kind_before` -> `gui.reply_kind_after`, EC1), which
  `tests/acceptance/20` checks.

Reply kinds: the vocabulary in docs/stages/20/acceptance.md ("Reply kinds").

    python3 -m pytest tests/characterization/20 -p no:cacheprovider
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests import harness

pytestmark = pytest.mark.acceptance

TABLE = json.loads((Path(__file__).parent / "intent_table.json").read_text(encoding="utf-8"))
ROWS = TABLE["rows"]

REAL_DATA_MESSAGES = {"review", "show me the parameters", "dock HEM into 6LU7", "undo", "save as x", "state",
                      "history", "run 6lu7", "set the box size to 20", "help"}
# One message per rule of the deterministic tier, in its order (docs/stages/20/stage.md).
ONE_PER_RULE = {"state": "show_state", "history": "show_history", "end": "end_session", "help": "help",
                "undo": "undo_revision", "save as x": "save_results", "new dock ATP into 1HSG": "new_workflow",
                "search for aspirin": "search_ligand", "use vina": "set_docking_algorithm",
                "run 6lu7": "rerun_steps", "use protein center": "set_protein_geometry",
                "set the box size to 20": "update_parameters"}


def _id(row):
    return f"{row['message']}|{'job' if row['job_active'] else 'no job'}"


def test_the_table_covers_the_real_data_example_and_one_message_per_rule_in_both_states():
    """EC1 (sharpened): "covers at least the real-data example's ten messages and one message per
    deterministic rule, each with no job active and with one active"."""
    recorded = {(row["message"], row["job_active"]) for row in ROWS}
    for message in REAL_DATA_MESSAGES | set(ONE_PER_RULE):
        assert {(message, False), (message, True)} <= recorded, message
    by_key = {(row["message"], row["job_active"]): row for row in ROWS}
    for message, intent in ONE_PER_RULE.items():
        assert by_key[(message, False)]["cli"]["intent"]["intent"] == intent, message


@pytest.mark.parametrize("row", ROWS + TABLE["new_to_gui"], ids=_id)
def test_the_cli_gives_the_recorded_intent_and_reply_kind(row):
    turn = harness.cli_turn(row["message"], llm_replies=row["llm_replies"], job_active=row["job_active"])

    assert (turn.intent, turn.reply_kind) == (row["cli"]["intent"], row["cli"]["reply_kind"]), turn.output


@pytest.mark.parametrize("row", ROWS, ids=_id)
def test_the_gui_gives_the_recorded_reply_kind(row):
    turn = harness.gui_turn(row["message"], llm_replies=row["llm_replies"], job_active=row["job_active"])

    assert turn.reply_kind == row["gui"]["reply_kind"], turn.output


@pytest.mark.parametrize("row", TABLE["gui_without_llm"], ids=_id)
def test_the_gui_without_an_llm_gives_the_recorded_reply_kind(row):
    turn = harness.gui_turn(row["message"], job_active=row["job_active"], llm=False)

    assert turn.reply_kind == row["reply_kind"], turn.output
