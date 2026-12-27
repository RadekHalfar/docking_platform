"""Characterisation for Stage 20: the message -> (Intent, reply kind) table of both front ends,
recorded against the code before the stage (`intent_table.json`). Green before and after it.

Each row is one chat message, typed with no Job active or with one active, the LLM a
`FakeLLMClient` fed the row's `llm_replies` (the classifier's reply, when the CLI asks for one).
What is pinned:
- the CLI's Intent and reply kind, for every row. Two rows record two kinds, the one the CLI gives
  once Stage 26 has changed it (`reply_kind`) and the one it gives until then
  (`reply_kind_before_stage_26`): see "The two rows Stage 26 changes" below;
- the GUI's reply kind, for every row (its Intent changes by design: Stage 20 makes it the CLI's,
  which `tests/acceptance/20` checks; `gui.intent_before` records what it was, and is not checked);
- the GUI's reply kind when no LLM is set up (`gui_without_llm`);
- for `new_to_gui`, the rows whose Intent the GUI gets for the first time (one only the classifier
  recognises, or one the CLI's rule order decides): the CLI's Intent and reply kind only. The GUI's
  reply there changes by design (`gui.reply_kind_before` -> `gui.reply_kind_after`, EC1), which
  `tests/acceptance/20` checks.

Reply kinds: the vocabulary in docs/stages/20/acceptance.md ("Reply kinds").

The two rows Stage 26 changes: with no Job active, `dock HEM into 6LU7` and `run 6lu7` are a
`rerun_steps` Intent whose text is not a bare run command, and Stage 26 hands such a request to
the Workflow parser instead of refusing it ("No active job yet."), as the GUI already does. Their
Intent does not change; only the CLI's reply kind does, `needs_job` -> `workflow`. Each of the two
rows therefore records both kinds, and this file expects the one the CLI gives at the time it
runs: `reply_kind_before_stage_26` while Stage 26 has not started (no `stage-26-start` tag, the
spec gate's definition, which also decides when `tests/acceptance/26` starts running), and
`reply_kind` from then on. `run` with no Job (a bare run command) keeps refusing and records one
kind, which is how narrow the change is.

    python3 -m pytest tests/characterization/20 -p no:cacheprovider
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tests import harness

pytestmark = pytest.mark.acceptance

TABLE = json.loads((Path(__file__).parent / "intent_table.json").read_text(encoding="utf-8"))
ROWS = TABLE["rows"]
REPO = Path(__file__).resolve().parents[2]

#: The stage that changes two recorded CLI reply kinds, and the row field holding the kind
#: those two rows give until then.
CHANGED_BY = "26"
BEFORE_FIELD = "reply_kind_before_stage_26"


def _has_started(stage_id):
    """Whether stage *stage_id* has started: a `stage-<id>-start` tag, as .playbook/spec_gate.py
    reads it. When git cannot answer (no git, or no work tree), the stage counts as started, so
    the kind the table records as `reply_kind` is the one expected."""
    try:
        done = subprocess.run(["git", "-C", str(REPO), "tag", "-l", f"stage-{stage_id}-start"],
                              check=False, capture_output=True, text=True)
    except OSError:
        return True
    return done.returncode != 0 or bool(done.stdout.strip())


CHANGED_BY_HAS_STARTED = _has_started(CHANGED_BY)


def _cli_reply_kind(row):
    """The CLI reply kind this row records for now: the kind recorded for before stage CHANGED_BY
    while that stage has not started, else `reply_kind`."""
    before = row["cli"].get(BEFORE_FIELD)
    if before is not None and not CHANGED_BY_HAS_STARTED:
        return before
    return row["cli"]["reply_kind"]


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


def test_only_the_two_rerun_rows_with_no_job_record_a_reply_kind_stage_26_changes():
    """How narrow Stage 26's change is: exactly two rows record a second kind, both a `rerun_steps`
    with no Job whose text is not a bare run command, both `needs_job` -> `workflow`; the bare run
    command `run` with no Job records `needs_job` alone."""
    changed = {_id(row): (row["cli"][BEFORE_FIELD], row["cli"]["reply_kind"])
               for row in ROWS + TABLE["new_to_gui"] if BEFORE_FIELD in row["cli"]}

    assert changed == {"dock HEM into 6LU7|no job": ("needs_job", "workflow"),
                       "run 6lu7|no job": ("needs_job", "workflow")}
    bare_run = [row for row in ROWS if row["message"] == "run" and not row["job_active"]]
    assert [row["cli"]["reply_kind"] for row in bare_run] == ["needs_job"]


@pytest.mark.parametrize("row", ROWS + TABLE["new_to_gui"], ids=_id)
def test_the_cli_gives_the_recorded_intent_and_reply_kind(row):
    turn = harness.cli_turn(row["message"], llm_replies=row["llm_replies"], job_active=row["job_active"])

    assert (turn.intent, turn.reply_kind) == (row["cli"]["intent"], _cli_reply_kind(row)), turn.output


@pytest.mark.parametrize("row", ROWS, ids=_id)
def test_the_gui_gives_the_recorded_reply_kind(row):
    turn = harness.gui_turn(row["message"], llm_replies=row["llm_replies"], job_active=row["job_active"])

    assert turn.reply_kind == row["gui"]["reply_kind"], turn.output


@pytest.mark.parametrize("row", TABLE["gui_without_llm"], ids=_id)
def test_the_gui_without_an_llm_gives_the_recorded_reply_kind(row):
    turn = harness.gui_turn(row["message"], job_active=row["job_active"], llm=False)

    assert turn.reply_kind == row["reply_kind"], turn.output
