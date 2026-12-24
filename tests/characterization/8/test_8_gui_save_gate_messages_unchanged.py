"""The GUI save gate's messages today, pinned for Stage 8 (EC2's "The GUI's messages are
unchanged", EC11).

`save_block_reason`, `plan_save` and `plan_chat_save` on a plain `GuiSession` whose Job folder is
`output_base / job_id` (true of every Session the GUI creates or loads, so the gate reading the
folder through the Session's state manager instead reads the same file).

Amended for R10-18 (`/amend-acceptance 8`, owner 2026-12-24): the three messages that called the
stored Job a "session" are reworded by Stage 23, which pins only that the word is gone. Those rows
now pin what each message must still tell the user; the other two keep their words.

    python3 -m pytest tests/characterization/8 -p no:cacheprovider
"""

from __future__ import annotations

import json
import re

import pytest

from services.llm_orchestrator.workflow_definition import WORKFLOW_STEPS
from services.llm_orchestrator.workflow_parser import WorkflowParser
from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager
from tests.ui_fakes import RunningBridge
from ui.core import save_results
from ui.core.state import GuiSession
from ui.worker_cap import WorkerCap

JOB_ID = "job_20261205_000002_char08"
PARAMS = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}


@pytest.fixture
def output_base(tmp_path):
    return tmp_path


@pytest.fixture
def state(output_base):
    """A Session whose latest Parameters ran and whose last run completed."""
    s = GuiSession(worker_cap=WorkerCap(10, "compose"))
    sm = WorkflowStateManager(output_base / JOB_ID)
    validated = WorkflowParser().validate_workflow({"services": list(WORKFLOW_STEPS), "parameters": dict(PARAMS)})
    sm.save_parameters_checkpoint(validated["parameters"], source="initial_parse")
    sm.save_execution_state_checkpoint({"protein_file": "/x/6lu7.pdbqt"}, step="visualize")
    (output_base / JOB_ID / "workflow_results.json").write_text(json.dumps({"status": "completed"}))
    s.interactive_session.activate(JOB_ID, sm)
    s.job_id = s.viewed_job_id = JOB_ID
    return s


_SESSION_WORD = re.compile(r"\bsessions?\b", re.IGNORECASE)
#: A fact the refusal must still give the user, for each state whose wording R10-18 replaced.
REWORDED = {"no_job": "job", "running": "running", "last_run_not_completed": "run"}


def _both(state, output_base):
    reason = save_results.save_block_reason(state, output_base)
    reply, job = save_results.plan_save(state, output_base, "trial", "all")
    return reason, reply, job


def _refused(state, output_base, code) -> str:
    """The refusal a reworded state gives: no "session", the fact the user needs, and `plan_save`
    repeating it after "Cannot save:"."""
    reason, reply, job = _both(state, output_base)

    assert reason and not _SESSION_WORD.search(reason), reason
    assert REWORDED[code] in reason.lower(), reason
    assert reply == f"Cannot save: {reason}" and job is None
    return reason


def test_all_clear(state, output_base):
    reason, reply, job = _both(state, output_base)

    assert reason is None and reply is None
    assert (job.job_id, job.name, job.scope, job.overwrite) == (JOB_ID, "trial", "all", False)


def test_no_job(output_base):
    fresh = GuiSession(worker_cap=WorkerCap(10, "compose"))

    assert _refused(fresh, output_base, "no_job")


def test_a_run_going(state, output_base):
    state.bridge = RunningBridge()

    assert _refused(state, output_base, "running")


def test_pending_changes(state, output_base):
    state.interactive_session.pending_changed_params = {"ph", "center"}
    text = ("Parameters changed since the last completed run (center, ph) — "
            "click **Run Docking** first, or restore a revision.")

    assert _both(state, output_base) == (text, f"Cannot save: {text}", None)


def test_parameters_not_run(state, output_base):
    revision = state.interactive_session.state_manager.save_parameters_checkpoint(
        {**PARAMS, "ph": 6.5}, source="interactive_update")
    text = (f"The parameters (revision {revision}) have not been run yet — the results shown come from "
            "earlier parameters. Click **Run Docking** first, or restore the revision the results came from.")

    assert _both(state, output_base) == (text, f"Cannot save: {text}", None)


@pytest.mark.parametrize("results", ['{"status": "failed"}', '{"status": "cancelled"}', None, "{not json"])
def test_last_run_not_completed(state, output_base, results):
    path = output_base / JOB_ID / "workflow_results.json"
    if results is None:
        path.unlink()
    else:
        path.write_text(results)

    assert _refused(state, output_base, "last_run_not_completed")


def test_an_invalid_name(state, output_base):
    reply, job = save_results.plan_save(state, output_base, "../escape", "all")

    assert reply == "Invalid bundle name: Bundle name must not contain path separators or '..'."
    assert job is None


def test_a_chat_save_without_a_name(state, output_base):
    assert save_results.plan_chat_save(state, output_base, {"intent": "save_results", "name": None}) == (
        "Give the bundle a name, e.g. `save results as run1`.", None)
