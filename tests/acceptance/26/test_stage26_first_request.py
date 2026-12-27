"""Stage 26, EC5-EC7: a first interactive request that starts with "dock" starts a Job.

The interactive CLI is driven twice over: end to end through Stage 12's scripted `main()`
(`cli`, with `--interactive`), which shows whether a Job folder appears and what its Parameters
are, and one message at a time through `harness.cli_turn`, which reports the Intent the CLI
recognised and the reply kind its dispatch chose. The recorded Intent table of characterisation 20
supplies EC7's rows.

    python3 -m pytest tests/acceptance/26/test_stage26_first_request.py -p no:cacheprovider
"""

from __future__ import annotations

import pytest
from stage26_support import (
    EXECUTE_PROMPT,
    INTENT_TABLE,
    NEEDS_JOB,
    SPARE,
    cli,
    job_folders,
    row_id,
    saved_parameters,
    workflow_reply,
)

from tests import harness

pytestmark = pytest.mark.acceptance

#: EC5's request, typed as the first line of a Session.
FIRST_REQUEST = "dock MK1 into 1HSG with center 13 22.5 5.5 and box size 20 20 20"
CENTER = [13.0, 22.5, 5.5]
BOX = [20.0, 20.0, 20.0]
#: EC6's bare run words.
RUN_WORDS = ["run", "rerun", "start docking"]

JOB_ROWS = [row for row in INTENT_TABLE["rows"] if row["job_active"]]
NO_JOB_ROWS = [row for row in INTENT_TABLE["rows"] if not row["job_active"]]


def _starts_a_job(row) -> bool:
    """Whether this stage turns the recorded refusal of *row* into a parsed request: a
    `rerun_steps` with no active Job whose text is not a bare run command."""
    from services.llm_orchestrator.intent import detect_run_command

    intent = row["cli"]["intent"] or {}
    return intent.get("intent") == "rerun_steps" and not detect_run_command(row["message"])


# ---------------------------------------------------------------------------
# EC5: the first request starts a Job
# ---------------------------------------------------------------------------

def test_a_first_request_that_starts_with_dock_starts_a_job(monkeypatch, tmp_path, capsys):
    """EC5 (`.scratch/stage23-findings/issues/04`): in `--interactive` mode with no Job, EC5's
    request is parsed, a Job is started with the Parameters it gives, and the confirmation is
    reached; the no-Job refusal is not printed."""
    out = tmp_path / "out"
    questions: list = []

    cli(monkeypatch, out, "--clarification-mode", "hybrid", "--interactive",
        replies=[workflow_reply(protein_id="1HSG", ligand_ids=["MK1"], center=CENTER, box_size=BOX), *SPARE],
        answers=[FIRST_REQUEST, "n"], asked=questions)
    printed = capsys.readouterr().out

    assert NEEDS_JOB not in printed, printed
    assert any(EXECUTE_PROMPT in question for question in questions), questions
    parameters = saved_parameters(out)
    assert parameters["protein_id"] == "1HSG"
    assert (parameters["center"], parameters["box_size"]) == (CENTER, BOX)


def test_the_cli_hands_a_first_dock_request_to_the_workflow_path():
    """EC5 at the dispatch: the Intent stays `rerun_steps` (the regex does not change) and the
    reply is the workflow path, not the no-Job refusal."""
    turn = harness.cli_turn(FIRST_REQUEST, job_active=False)

    assert turn.intent == {"intent": "rerun_steps", "name": None}, turn.output
    assert turn.reply_kind == "workflow", turn.output
    assert NEEDS_JOB not in turn.output, turn.output


def test_the_gui_leaves_the_same_first_request_to_its_parse():
    """Q3 front-end parity: the GUI already hands this message to its request parse
    (`ui/core/chat.py`'s bare-run test), which is the rule the CLI takes over."""
    turn = harness.gui_turn(FIRST_REQUEST, job_active=False)

    assert turn.reply_kind == "parse", turn.output
    assert NEEDS_JOB not in turn.output, turn.output


# ---------------------------------------------------------------------------
# EC6: a bare run word with no Job still refuses
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("word", RUN_WORDS)
def test_a_bare_run_word_with_no_job_is_refused_and_makes_no_job(monkeypatch, tmp_path, capsys, word):
    """EC6: `run`, `rerun` and `start docking` name nothing to dock, so with no active Job each
    prints the refusal and leaves no Job folder behind."""
    out = tmp_path / "out"

    cli(monkeypatch, out, "--clarification-mode", "hybrid", "--interactive",
        replies=[*SPARE], answers=[word])
    printed = capsys.readouterr().out

    assert NEEDS_JOB in printed, printed
    assert job_folders(out) == []


@pytest.mark.parametrize("word", RUN_WORDS)
def test_a_bare_run_word_with_no_job_still_answers_needs_job(word):
    """EC6 at the dispatch: the reply kind of a bare run word with no Job is the refusal."""
    turn = harness.cli_turn(word, job_active=False)

    assert turn.reply_kind == "needs_job", turn.output


# ---------------------------------------------------------------------------
# EC7: every other recorded answer is unchanged
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("row", JOB_ROWS, ids=row_id)
def test_an_intent_with_a_job_active_answers_exactly_as_recorded(row):
    """EC7: with a Job active, every Intent and reply kind of the recorded Intent table
    (`tests/characterization/20/intent_table.json`) is what it was."""
    turn = harness.cli_turn(row["message"], llm_replies=row["llm_replies"], job_active=True)

    assert (turn.intent, turn.reply_kind) == (row["cli"]["intent"], row["cli"]["reply_kind"]), turn.output


@pytest.mark.parametrize("row", NO_JOB_ROWS, ids=row_id)
def test_with_no_job_only_a_rerun_that_names_something_changes(row):
    """EC5 and EC6 over the whole recorded table: with no Job the Intent is unchanged, and so is
    the reply kind of every row but a `rerun_steps` whose text is not a bare run command, which now
    takes the workflow path."""
    expected = "workflow" if _starts_a_job(row) else row["cli"]["reply_kind"]

    turn = harness.cli_turn(row["message"], llm_replies=row["llm_replies"], job_active=False)

    assert (turn.intent, turn.reply_kind) == (row["cli"]["intent"], expected), turn.output
