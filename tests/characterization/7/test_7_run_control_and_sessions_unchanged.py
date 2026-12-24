"""What `ui/core` run control and sessions do today, pinned for Stage 7 (EC13).

Left out on purpose (the stage changes them): a run while another runs or while a save or a
delete is in progress (R0-31, R0-36), a failed start (R0-68), a finished bridge with no result and
no error or an unknown status (R0-5), the box picker's prep (R0-69), validation catches and
`rename_session_file`'s catch for anything but `FileNotFoundError` (R0-71), `resume_session`'s
return value and input mode, and a Load of a Job without showable Parameters (R0-32). Every Job
loaded here has RCSB IDs Parameters and the form is already in RCSB IDs.

The four replies that called a stored Job a "session" (the start reply, the redock plan for
another Job, the cancelled run and `undo` without an active Job) are pinned as "names the Job and
does not say session": Stage 23's EC7 (R10-18) rewords them, and the behaviour they pin - which
reply is posted when - is unchanged.

    python3 -m pytest tests/characterization/7 -p no:cacheprovider
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.llm_orchestrator.workflow_definition import CORE_PARAMS, WORKFLOW_STEPS
from services.llm_orchestrator.workflow_parser import WorkflowParser
from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager
from ui.core import run_control, sessions
from ui.core.form import BOX_FORM_KEYS
from ui.core.state import GREETING_MESSAGE, GuiSession, Outcome
from ui.job_history import JOB_NAME_MAX_CHARS
from ui.worker_cap import WorkerCap

CAP = WorkerCap(10, "compose")
JOB_ID = "job_20261205_000001_char07"
#: Stage 23's EC7 (R10-18): no user-visible GUI string calls a stored Job a "session".
SESSION_WORD = re.compile(r"\bsessions?\b", re.IGNORECASE)
REV1 = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}


class Bridge:
    def __init__(self, result=None, error=None, running=False, lines=()):
        self._result, self._error, self._running = result, error, running
        self._lines = list(lines)
        self.started_with = None
        self.stop_calls = 0

    def start_workflow(self, *args, **kwargs):
        self.started_with = (args, kwargs)

    def is_running(self):
        return self._running

    def request_stop(self):
        self.stop_calls += 1

    def stop_requested(self):
        return self.stop_calls > 0

    def get_log_lines(self):
        lines, self._lines = self._lines, []
        return lines

    def get_result(self):
        return self._result

    def get_error(self):
        return self._error


class Factory:
    def __init__(self):
        self.made = []

    def __call__(self):
        bridge = Bridge()
        self.made.append(bridge)
        return bridge


@pytest.fixture
def state():
    return GuiSession(worker_cap=CAP)


@pytest.fixture
def factory():
    return Factory()


@pytest.fixture
def output_base(tmp_path):
    base = tmp_path / "out"
    base.mkdir()
    return base


def _rcsb(state, box=("1", "2", "3", "20", "20", "20")):
    state.form.update(input_mode="rcsb", param_protein_id="6lu7", param_ligand_ids_text="ATP")
    state.form.update(zip(BOX_FORM_KEYS, box, strict=True))


def _validated(params):
    return WorkflowParser().validate_workflow({"services": list(WORKFLOW_STEPS), "parameters": dict(params)})[
        "parameters"
    ]


def _start(state, output_base, factory):
    _rcsb(state)
    assert run_control.run_docking(state, output_base, factory) == Outcome()
    return factory.made[-1]


def _complete(state, bridge):
    bridge._result = {"status": "completed", "results": {}, "services_executed": list(WORKFLOW_STEPS)}
    assert run_control.process_docking_bridge(state) is True


# ---------------------------------------------------------------------------
# Run Docking
# ---------------------------------------------------------------------------

def test_run_with_required_parameters_missing_replies_and_starts_nothing(state, output_base, factory):
    state.form.update(input_mode="rcsb", param_protein_id="6lu7", param_ligand_ids_text="ATP")

    assert run_control.run_docking(state, output_base, factory) == Outcome()

    assert state.messages[-1]["content"] == "Cannot start — required parameters missing: **center, box_size**."
    assert factory.made == [] and list(output_base.iterdir()) == []
    assert state.job_id is None


def test_run_starts_a_job_with_the_validated_workflow(state, output_base, factory):
    state.form["param_job_name"] = "x" * (JOB_NAME_MAX_CHARS + 10)

    bridge = _start(state, output_base, factory)

    (workflow, job_id, base), kwargs = bridge.started_with
    assert workflow["services"] == list(WORKFLOW_STEPS)
    assert workflow["parameters"]["protein_id"] == "6lu7" and workflow["parameters"]["ligand_ids"] == ["ATP"]
    assert base == str(output_base)
    assert kwargs["job_name"] == "x" * JOB_NAME_MAX_CHARS
    session = state.interactive_session
    assert kwargs["state_manager"] is session.state_manager
    assert state.bridge is bridge
    assert state.job_id == job_id == state.viewed_job_id == session.job_id
    assert state.job_name == "x" * JOB_NAME_MAX_CHARS
    assert state.job_done is False and state.run_log == []
    started = state.messages[-1]["content"]
    assert job_id in started and "start" in started.lower(), started
    assert not SESSION_WORD.search(started), started
    checkpoint = WorkflowStateManager(output_base / job_id).load_latest_parameters()
    assert checkpoint == workflow["parameters"]


def test_run_on_an_active_session_stages_a_redock_plan(state, output_base, factory):
    bridge = _start(state, output_base, factory)
    _complete(state, bridge)
    state.form["param_center_x"] = "5"

    assert run_control.run_docking(state, output_base, factory) == Outcome()

    pending = state.pending_rerun
    assert pending["job_id"] == state.job_id
    assert pending["steps"] == ["dock", "visualize"]
    assert pending["params"]["center"] == [5.0, 2.0, 3.0]
    assert len(factory.made) == 1


def test_run_with_nothing_changed_after_a_completed_run_says_so(state, output_base, factory):
    bridge = _start(state, output_base, factory)
    _complete(state, bridge)

    assert run_control.run_docking(state, output_base, factory) == Outcome()

    assert state.messages[-1]["content"] == "No parameter changes detected — nothing to redock."
    assert state.pending_rerun is None


def test_confirm_redock_runs_the_staged_plan(state, output_base, factory):
    bridge = _start(state, output_base, factory)
    _complete(state, bridge)
    state.form["param_center_x"] = "5"
    run_control.run_docking(state, output_base, factory)
    state.viewed_job_id = "job_other"

    assert run_control.confirm_redock(state, output_base, factory) == Outcome()

    redock = factory.made[-1]
    (workflow, job_id, base), kwargs = redock.started_with
    assert workflow["services"] == ["dock", "visualize"] and workflow["parameters"]["center"] == [5.0, 2.0, 3.0]
    assert job_id == state.job_id and kwargs["state_manager"] is state.interactive_session.state_manager
    assert state.bridge is redock and state.pending_rerun is None
    assert state.job_done is False and state.run_log == [] and state.viewed_job_id == state.job_id
    assert state.messages[-1]["content"] == f"Redocking `{state.job_id}` — steps: dock, visualize..."


def test_confirm_redock_of_a_plan_for_another_session_is_discarded(state, output_base, factory):
    _start(state, output_base, factory)
    state.pending_rerun = {"job_id": "job_other", "steps": ["dock"], "params": {}}

    outcome = run_control.confirm_redock(state, output_base, factory)

    assert outcome.error and "job" in outcome.error.lower(), outcome.error
    assert not SESSION_WORD.search(outcome.error), outcome.error
    assert state.pending_rerun is None and len(factory.made) == 1


def test_confirm_without_a_plan_and_cancel(state, output_base, factory):
    assert run_control.confirm_redock(state, output_base, factory) == Outcome()
    state.pending_rerun = {"job_id": "j", "steps": [], "params": {}}
    assert run_control.cancel_redock(state) == Outcome()
    assert state.pending_rerun is None and factory.made == []


def test_stop_asks_only_a_running_bridge(state):
    running = Bridge(running=True)
    state.bridge = running
    run_control.stop_run(state)
    finished = Bridge()
    state.bridge = finished
    run_control.stop_run(state)

    assert running.stop_calls == 1 and finished.stop_calls == 0


# ---------------------------------------------------------------------------
# Save Session
# ---------------------------------------------------------------------------

def test_save_session_without_an_active_session_does_nothing(state):
    _rcsb(state)

    assert run_control.save_session(state) == Outcome()
    assert state.messages == [GREETING_MESSAGE]


def test_save_session_writes_a_draft_and_drops_it_when_set_back(state, output_base, factory):
    _start(state, output_base, factory)
    state_manager = state.interactive_session.state_manager

    state.form["param_center_x"] = "5"
    assert run_control.save_session(state) == Outcome()
    assert state.messages[-1]["content"] == "Parameters saved. Click **Run Docking** to apply them."
    assert state_manager.load_draft_parameters()["center"] == [5.0, 2.0, 3.0]

    state.form["param_center_x"] = "1"
    assert run_control.save_session(state) == Outcome()
    assert state.messages[-1]["content"] == "No parameter changes to save."
    assert state_manager.load_draft_parameters() is None


# ---------------------------------------------------------------------------
# The finished run
# ---------------------------------------------------------------------------

#: The cancelled run's reply ("Session stopped." today). Stage 23's EC7 (R10-18) rewords it, so
#: this row pins what must hold: the reply says the run was stopped and names no "session".
STOPPED = re.compile(r"stopped", re.IGNORECASE)


@pytest.mark.parametrize(
    ("result", "error", "reply"),
    [
        ({"status": "completed", "results": {}}, None, "Workflow completed successfully!"),
        (None, "service down", "Workflow failed: service down"),
        ({"status": "failed", "results": {}}, "boom", "Workflow failed: boom"),
        ({"status": "cancelled", "results": {}}, None, STOPPED),
        ({"status": "failed", "results": {}, "errors": ["a", "b"]}, None, "Workflow failed: a; b"),
        ({"status": "failed", "results": {}, "errors": []}, None, "Workflow failed: unknown error"),
    ],
)
def test_a_finished_run_gets_its_reply_once(state, result, error, reply):
    state.bridge = Bridge(result=result, error=error, lines=["last line"])

    assert run_control.process_docking_bridge(state) is True

    assert state.job_done is True
    said = state.messages[-1]["content"]
    if isinstance(reply, re.Pattern):
        assert reply.search(said) and not SESSION_WORD.search(said), said
    else:
        assert said == reply
    assert state.run_log == ["last line"]
    count = len(state.messages)
    assert run_control.process_docking_bridge(state) is False
    assert len(state.messages) == count


def test_a_running_bridge_streams_its_log(state):
    state.bridge = Bridge(running=True, lines=["STEP 1"])

    assert run_control.process_docking_bridge(state) is True
    assert run_control.process_docking_bridge(state) is False
    assert state.run_log == ["STEP 1"] and state.job_done is False


def test_no_bridge_is_nothing_to_process(state):
    assert run_control.process_docking_bridge(state) is False


def test_a_completed_run_clears_the_pending_parameters(state, output_base, factory):
    bridge = _start(state, output_base, factory)
    state.interactive_session.pending_changed_params |= {"center"}

    _complete(state, bridge)

    assert state.interactive_session.pending_changed_params == set()
    assert state.interactive_session.last_results["status"] == "completed"


def test_active_bridge_job_id_and_any_bridge_running(state):
    state.job_id = "job_x"
    assert run_control.active_bridge_job_id(state) is None
    state.bridge = Bridge(running=True)
    assert run_control.active_bridge_job_id(state) == "job_x"
    state.bridge = Bridge()
    state.box_picker_bridge = Bridge(running=True)
    assert run_control.active_bridge_job_id(state) is None
    assert run_control.any_bridge_running(state) is True


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------

@pytest.fixture
def job(tmp_path):
    """A completed RCSB IDs Session on disk: rev 1, rev 2 (center changed), rev 3 = its run."""
    sm = WorkflowStateManager(tmp_path / JOB_ID)
    sm.save_parameters_checkpoint(_validated(REV1), source="initial_parse")
    sm.save_parameters_checkpoint(_validated({**REV1, "center": [5.0, 6.0, 7.0]}), source="interactive_update")
    sm.save_execution_state_checkpoint({"protein_file": "/x/6lu7.pdbqt"}, step="visualize")
    results = {"status": "completed", "job_name": "trial_a", "services_executed": list(WORKFLOW_STEPS)}
    (tmp_path / JOB_ID / "workflow_results.json").write_text(json.dumps(results))
    return {"job_id": JOB_ID, "job_dir": str(tmp_path / JOB_ID), "job_name": "trial_a"}


def test_load_resumes_the_session_and_fills_the_form(state, tmp_path, job):
    state.form["input_mode"] = "rcsb"
    state.bridge = Bridge(result={"status": "completed"})
    state.pending_rerun = {"job_id": "old"}

    sessions.resume_session(state, job, tmp_path)

    session = state.interactive_session
    assert session.has_active_job() and session.job_id == JOB_ID
    assert session.last_results["status"] == "completed"
    assert state.job_id == state.viewed_job_id == JOB_ID and state.job_name == "trial_a"
    assert state.job_done is True and state.bridge is None and state.pending_rerun is None
    assert state.form["input_mode"] == "rcsb"
    assert state.form["param_protein_id"] == "6lu7" and state.form["param_ligand_ids_text"] == "ATP"
    assert [state.form[k] for k in BOX_FORM_KEYS[:3]] == ["5.0", "6.0", "7.0"]
    assert state.params["center"] == [5.0, 6.0, 7.0]
    assert state.parser.parsed_workflow["parameters"]["protein_id"] == "6lu7"


def test_load_prefers_a_draft(state, tmp_path, job):
    state.form["input_mode"] = "rcsb"
    WorkflowStateManager(Path(job["job_dir"])).save_draft_parameters(_validated({**REV1, "center": [9.0, 9.0, 9.0]}))

    sessions.resume_session(state, job, tmp_path)

    assert state.form["param_center_x"] == "9.0"


def test_load_of_parameters_that_never_ran_marks_everything_pending(state, tmp_path, job):
    state.form["input_mode"] = "rcsb"
    WorkflowStateManager(Path(job["job_dir"])).save_parameters_checkpoint(
        _validated({**REV1, "center": [8.0, 8.0, 8.0]}), source="interactive_update"
    )

    sessions.resume_session(state, job, tmp_path)

    assert state.interactive_session.pending_changed_params >= CORE_PARAMS


def test_rename_writes_the_label_and_the_viewed_session_follows(state, tmp_path, job):
    state.viewed_job_id = JOB_ID

    assert sessions.rename_session_file(job, "renamed") is None
    sessions.apply_session_rename(state, job, "renamed")

    data = json.loads((Path(job["job_dir"]) / "workflow_results.json").read_text())
    assert data["job_name"] == "renamed" and job["job_name"] == "renamed" and state.job_name == "renamed"


def test_rename_of_a_session_without_results_is_reported(tmp_path):
    error = sessions.rename_session_file({"job_id": "j", "job_dir": str(tmp_path / "nothing")}, "x")

    assert error is not None and error.startswith("Rename failed: ")


def test_delete_of_the_active_session_starts_a_new_one(state, tmp_path, job):
    state.form["input_mode"] = "rcsb"
    sessions.resume_session(state, job, tmp_path)

    assert sessions.remove_session_dir(job) is None
    sessions.forget_session(state, job)

    assert not Path(job["job_dir"]).exists()
    assert state.job_id is None and state.viewed_job_id is None
    assert not state.interactive_session.has_active_job()
    assert state.messages == [GREETING_MESSAGE]


def test_undo_replies(state, tmp_path, job):
    no_job = sessions.undo_to_revision(state, 1)
    assert "job" in no_job.lower() and "restored" not in no_job.lower(), no_job
    assert not SESSION_WORD.search(no_job), no_job
    assert not state.interactive_session.has_active_job()
    state.form["input_mode"] = "rcsb"
    sessions.resume_session(state, job, tmp_path)

    assert sessions.undo_to_revision(state, 3).startswith("Revision 3 has no parameter checkpoint")
    reply = sessions.undo_to_revision(state, 1)

    assert reply.startswith("Restored revision 1.")
    assert state.form["param_center_x"] == "1.0"
    assert state.interactive_session.pending_changed_params >= CORE_PARAMS
