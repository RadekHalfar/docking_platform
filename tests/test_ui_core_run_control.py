"""Tests for ui/core/run_control.py -- hermetic.

A plain GuiSession, a fake bridge that never starts a thread, and a
tmp_path OUTPUT_BASE. The ``Outcome`` assertions pin down when the page
must redraw.
"""
import re

import pytest

from services.llm_orchestrator.workflow_definition import WORKFLOW_STEPS, with_default_parameters
from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager
from ui.core import run_control
from ui.core.form import BOX_FORM_KEYS, collect_form_params
from ui.core.state import GuiSession, Outcome
from ui.worker_cap import WorkerCap

JOB_ID = "job_20261008_000000_abcdef"
PARAMS = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}


class FakeBridge:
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

    def get_log_lines(self):
        lines, self._lines = self._lines, []
        return lines

    def get_result(self):
        return self._result

    def get_error(self):
        return self._error


class BridgeFactory:
    def __init__(self):
        self.made = []

    def __call__(self):
        bridge = FakeBridge()
        self.made.append(bridge)
        return bridge


@pytest.fixture
def state():
    return GuiSession(worker_cap=WorkerCap(10, "compose"))


@pytest.fixture
def factory():
    return BridgeFactory()


def _fill_form(state, params=PARAMS):
    state.form["input_mode"] = "rcsb"
    state.form["param_protein_id"] = params["protein_id"]
    state.form["param_ligand_ids_text"] = ", ".join(params["ligand_ids"])
    for key, value in zip(BOX_FORM_KEYS, (*params["center"], *params["box_size"])):
        state.form[key] = str(value)


def _active_completed_session(state, tmp_path):
    """An active session whose checkpoint equals what the form will send."""
    _fill_form(state)
    checkpoint = with_default_parameters(collect_form_params(state))
    sm = WorkflowStateManager(tmp_path / JOB_ID)
    sm.save_parameters_checkpoint(checkpoint, source="initial_parse")
    sm.save_execution_state_checkpoint({"protein_file": "/x/p.pdbqt"}, step="visualize")
    state.interactive_session.activate(
        JOB_ID, sm, last_results={"status": "completed", "services_executed": list(WORKFLOW_STEPS)}
    )
    state.job_id = state.viewed_job_id = JOB_ID
    state.job_done = True
    return sm


def _last_reply(state):
    return state.messages[-1]["content"]


# ---------------------------------------------------------------------------
# New run
# ---------------------------------------------------------------------------

def test_run_with_missing_params_replies_without_an_error(state, tmp_path, factory):
    outcome = run_control.run_docking(state, tmp_path, factory)

    assert outcome == Outcome()
    assert _last_reply(state).startswith("Cannot start — required parameters missing")
    assert factory.made == [] and state.job_id is None


def test_run_starts_a_job_and_checkpoints(state, tmp_path, factory):
    _fill_form(state)
    state.form["param_job_name"] = "  trial  "
    state.box_picker_receptor_pdb = "/x/old_protein.pdb"

    outcome = run_control.run_docking(state, tmp_path, factory)

    assert outcome == Outcome()
    assert state.job_id and state.job_id == state.viewed_job_id
    assert state.job_name == "trial"
    assert state.box_picker_receptor_pdb is None  # belonged to an earlier protein
    assert state.bridge is factory.made[0]
    args, kwargs = state.bridge.started_with
    assert args[1] == state.job_id and args[2] == str(tmp_path)
    assert kwargs["job_name"] == "trial"
    sm = state.interactive_session.state_manager
    assert sm.load_latest_parameters()["protein_id"] == "6lu7"
    assert state.interactive_session.job_id == state.job_id
    assert _last_reply(state) == f"Starting docking session `{state.job_id}`..."


def test_run_validation_error_is_returned_inline(state, tmp_path, factory, monkeypatch):
    def invalid(parsed):
        raise ValueError("Invalid workflow")

    monkeypatch.setattr(state.parser, "validate_workflow", invalid)

    outcome = run_control.run_docking(state, tmp_path, factory)

    assert outcome.error.startswith("Validation error:")


# ---------------------------------------------------------------------------
# Redock
# ---------------------------------------------------------------------------

def test_redock_with_nothing_changed_replies_without_an_error(state, tmp_path, factory):
    _active_completed_session(state, tmp_path)

    outcome = run_control.run_docking(state, tmp_path, factory)

    assert outcome == Outcome()
    assert _last_reply(state) == "No parameter changes detected — nothing to redock."
    assert state.pending_rerun is None


def test_redock_after_a_change_stages_a_plan_and_checkpoints(state, tmp_path, factory):
    sm = _active_completed_session(state, tmp_path)
    state.form["param_center_x"] = "9.0"

    outcome = run_control.run_docking(state, tmp_path, factory)

    assert outcome == Outcome()
    assert state.pending_rerun["job_id"] == JOB_ID
    assert state.pending_rerun["steps"] == ["dock", "visualize"]
    assert sm.load_latest_parameters()["center"] == [9.0, 2.0, 3.0]
    assert "center" in state.interactive_session.pending_changed_params
    assert factory.made == []  # nothing runs before Confirm


def test_redock_of_a_change_set_back_leaves_nothing_pending(state, tmp_path, factory):
    sm = _active_completed_session(state, tmp_path)
    sm.end_run(sm.begin_run(list(WORKFLOW_STEPS)), "completed", list(WORKFLOW_STEPS), {})
    session = state.interactive_session
    for center_x, pending in (("9.0", {"center"}), ("1.0", set())):
        state.form["param_center_x"] = center_x
        run_control.run_docking(state, tmp_path, factory)
        run_control.cancel_redock(state)
        assert session.pending_changed_params == pending


def test_redock_plans_the_steps_of_a_run_that_has_not_ended(state, tmp_path, factory):
    sm = _active_completed_session(state, tmp_path)
    sm.begin_run(["dock", "visualize"])

    assert run_control.run_docking(state, tmp_path, factory) == Outcome()

    assert state.pending_rerun["steps"] == ["dock", "visualize"]


def test_redock_after_stopped_first_run_docks_again(state, tmp_path, factory):
    _active_completed_session(state, tmp_path)
    state.interactive_session.last_results = {
        "status": "cancelled", "services_executed": ["get_input_files", "prepare_ligands", "prepare_protein"],
    }

    run_control.run_docking(state, tmp_path, factory)

    assert state.pending_rerun["steps"] == ["dock", "visualize"]


def test_redock_after_a_completed_run_plans_only_the_steps_it_ran(state, tmp_path, factory):
    _active_completed_session(state, tmp_path)
    state.interactive_session.last_results = {"status": "completed", "services_executed": ["dock"]}
    state.form["param_center_x"] = "9.0"

    run_control.run_docking(state, tmp_path, factory)

    assert state.pending_rerun["steps"] == ["dock"]


def test_a_change_that_needs_no_step_of_the_job_stays_pending(state, tmp_path, factory):
    _active_completed_session(state, tmp_path)
    session = state.interactive_session
    session.last_results = {"status": "completed", "services_executed": ["get_input_files", "prepare_protein"]}
    state.form["param_center_x"] = "9.0"

    for _click in range(2):
        assert run_control.run_docking(state, tmp_path, factory) == Outcome()
        assert _last_reply(state) == "Parameters updated, but no steps need to be re-executed."
        assert session.pending_changed_params == {"center"} and state.pending_rerun is None


def test_confirm_runs_the_staged_plan(state, tmp_path, factory):
    sm = _active_completed_session(state, tmp_path)
    state.job_name = "trial"
    state.form["param_center_x"] = "9.0"
    run_control.run_docking(state, tmp_path, factory)
    state.run_log.append("the first run's line")

    outcome = run_control.confirm_redock(state, tmp_path, factory)

    assert outcome == Outcome()
    assert state.pending_rerun is None and state.job_done is False
    assert state.run_log == []
    args, kwargs = state.bridge.started_with
    assert args[0]["services"] == ["dock", "visualize"]
    assert kwargs == {"job_name": "trial", "state_manager": sm}
    assert _last_reply(state).startswith(f"Redocking `{JOB_ID}` — steps: dock, visualize")


def test_confirm_after_the_active_session_changed_is_refused(state, tmp_path, factory):
    _active_completed_session(state, tmp_path)
    state.pending_rerun = {"job_id": "job_other", "steps": ["dock"], "params": {}}

    outcome = run_control.confirm_redock(state, tmp_path, factory)

    assert "different session" in outcome.error
    assert state.pending_rerun is None and factory.made == []


def test_confirm_without_a_plan_does_nothing(state, tmp_path, factory):
    assert run_control.confirm_redock(state, tmp_path, factory) == Outcome()


def test_cancel_drops_the_plan_but_keeps_it_plannable(state, tmp_path, factory):
    _active_completed_session(state, tmp_path)
    state.form["param_center_x"] = "9.0"
    run_control.run_docking(state, tmp_path, factory)
    steps = state.pending_rerun["steps"]

    assert run_control.cancel_redock(state) == Outcome()
    assert state.pending_rerun is None
    run_control.run_docking(state, tmp_path, factory)  # form now equals the checkpoint
    assert state.pending_rerun["steps"] == steps


def test_redock_with_missing_required_param_returns_error(state, tmp_path, factory):
    _active_completed_session(state, tmp_path)
    state.form["param_protein_id"] = ""
    state.params.pop("protein_id", None)
    state.form["param_center_x"] = "9.0"

    outcome = run_control.run_docking(state, tmp_path, factory)

    assert outcome.error.startswith("Cannot redock — required parameters are missing: ")
    assert "protein_id" in outcome.error
    assert state.pending_rerun is None


# ---------------------------------------------------------------------------
# Stop / save session / bridge state
# ---------------------------------------------------------------------------

def test_stop_requests_stop_of_a_running_bridge(state):
    state.bridge = FakeBridge(running=True)
    assert run_control.stop_run(state) == Outcome()
    assert state.bridge.stop_calls == 1


def test_stop_of_a_finished_bridge_does_nothing(state):
    state.bridge = FakeBridge()
    run_control.stop_run(state)
    assert state.bridge.stop_calls == 0


def test_save_session_with_no_change_clears_a_stale_draft(state, tmp_path):
    sm = _active_completed_session(state, tmp_path)
    sm.save_draft_parameters({**PARAMS, "center": [8.0, 8.0, 8.0]})

    assert run_control.save_session(state) == Outcome()
    assert _last_reply(state) == "No parameter changes to save."
    assert sm.load_draft_parameters() is None


def test_save_session_saves_a_change_as_draft(state, tmp_path):
    sm = _active_completed_session(state, tmp_path)
    state.form["param_center_x"] = "8.5"

    run_control.save_session(state)

    assert _last_reply(state) == "Parameters saved. Click **Run Docking** to apply them."
    assert sm.load_draft_parameters()["center"] == [8.5, 2.0, 3.0]
    assert sm.get_parameters_revision() == 1  # a draft is not a revision


def test_save_session_without_active_job_does_nothing(state):
    before = list(state.messages)
    assert run_control.save_session(state) == Outcome()
    assert state.messages == before


def test_active_bridge_job_id_and_any_bridge_running(state):
    state.job_id = JOB_ID
    assert run_control.active_bridge_job_id(state) is None
    assert not run_control.any_bridge_running(state)

    state.box_picker_bridge = FakeBridge(running=True)
    assert run_control.any_bridge_running(state)
    assert run_control.active_bridge_job_id(state) is None  # only the docking bridge counts

    state.bridge = FakeBridge(running=True)
    assert run_control.active_bridge_job_id(state) == JOB_ID


# ---------------------------------------------------------------------------
# process_docking_bridge
# ---------------------------------------------------------------------------

def test_running_bridge_collects_lines_into_the_run_log(state):
    state.bridge = FakeBridge(running=True, lines=["step 1", "step 2"])

    run_control.process_docking_bridge(state)
    state.bridge._lines = ["step 3"]
    run_control.process_docking_bridge(state)

    assert state.run_log == ["step 1", "step 2", "step 3"]
    assert state.job_done is False


def test_chat_message_sent_mid_run_gets_no_log_lines(state):
    # The lines went to whatever
    # message was posted last, so a chat sent mid-run got the log appended.
    state.bridge = FakeBridge(running=True, lines=["step 1"])
    state.messages.append({"role": "user", "content": "show history"})

    run_control.process_docking_bridge(state)

    assert _last_reply(state) == "show history"
    assert state.run_log == ["step 1"]


def test_finished_bridge_collects_its_last_lines_before_the_reply(state):
    # Lines queued just before the thread ended
    # were never drained, so "WORKFLOW COMPLETED SUCCESSFULLY" never showed.
    state.bridge = FakeBridge(result={"status": "completed", "results": {}},
                              lines=["", "WORKFLOW COMPLETED SUCCESSFULLY"])

    run_control.process_docking_bridge(state)

    assert state.run_log == ["", "WORKFLOW COMPLETED SUCCESSFULLY"]
    assert _last_reply(state) == "Workflow completed successfully!"


def test_each_run_starts_a_new_run_log(state, tmp_path, factory):
    _fill_form(state)
    state.run_log.append("an earlier run's line")
    earlier = state.run_log

    run_control.run_docking(state, tmp_path, factory)

    assert state.run_log == [] and state.run_log is not earlier


@pytest.mark.parametrize(
    "result, error, expected",
    [
        ({"status": "completed", "results": {}}, None, "Workflow completed successfully!"),
        ({"status": "failed", "errors": ["dock exploded"]}, None, "Workflow failed: dock exploded"),
        ({"status": "failed", "errors": []}, None, "Workflow failed: unknown error"),
        ({"status": "cancelled"}, None, "Session stopped."),
        (None, "boom", "Workflow failed: boom"),
    ],
)
def test_finished_bridge_replies_exactly_once(state, result, error, expected):
    state.bridge = FakeBridge(result=result, error=error)

    run_control.process_docking_bridge(state)
    run_control.process_docking_bridge(state)

    assert state.job_done is True
    assert [m["content"] for m in state.messages].count(expected) == 1


def test_a_completed_run_names_the_ligands_it_could_not_download(state):
    skipped = {"ligand_id": "AT_P", "error": "Ligand AT_P not found on RCSB"}
    state.bridge = FakeBridge(result={
        "status": "completed",
        "results": {"get_input_files": {"failed_ligands": [skipped]}},
    })

    run_control.process_docking_bridge(state)

    assert state.messages[-1]["content"] == (
        "⚠️ Workflow completed with warnings:\n\n"
        "- Get input files: AT\\_P: Ligand AT\\_P not found on RCSB -- not docked"
    )


def test_finished_bridge_with_unknown_status_ends_as_failed(state):
    state.bridge = FakeBridge(result={"status": "running"})
    run_control.process_docking_bridge(state)
    assert state.job_done is True
    assert state.messages[-1]["content"] == "Workflow failed: the run ended with status 'running'."


@pytest.mark.parametrize("status, cleared", [("completed", True), ("cancelled", False), ("failed", False)])
def test_finished_run_clears_pending_only_when_completed(state, tmp_path, status, cleared):
    _active_completed_session(state, tmp_path)
    state.interactive_session.pending_changed_params = {"center"}
    state.job_done = False
    result = {"status": status, "results": {}, "errors": ["x"]}
    state.bridge = FakeBridge(result=result)

    run_control.process_docking_bridge(state)

    assert state.interactive_session.pending_changed_params == (set() if cleared else {"center"})
    assert state.interactive_session.last_results is result


def test_finished_run_of_another_job_does_not_overwrite_last_results(state, tmp_path):
    _active_completed_session(state, tmp_path)
    before = state.interactive_session.last_results
    state.job_id = "job_other"
    state.job_done = False
    state.bridge = FakeBridge(result={"status": "completed", "results": {}})

    run_control.process_docking_bridge(state)

    assert state.interactive_session.last_results is before


def test_no_bridge_is_a_noop(state):
    run_control.process_docking_bridge(state)
    assert len(state.messages) == 1


def test_process_docking_bridge_reports_whether_the_state_changed(state):
    # NiceGUI redraws on this: a run that ended before
    # any tick saw it running must still count as a change.
    assert run_control.process_docking_bridge(state) is False  # no bridge
    state.bridge = FakeBridge(running=True)
    assert run_control.process_docking_bridge(state) is False  # running, no news
    state.bridge = FakeBridge(running=True, lines=["step 1"])
    assert run_control.process_docking_bridge(state) is True
    state.bridge = FakeBridge(result={"status": "completed", "results": {}})
    assert run_control.process_docking_bridge(state) is True
    assert run_control.process_docking_bridge(state) is False  # already handled


# ---------------------------------------------------------------------------
# A failed start
# ---------------------------------------------------------------------------

class _StartFails(FakeBridge):
    def start_workflow(self, *args, **kwargs):
        raise RuntimeError("can't start new thread")


def test_a_failed_start_is_logged_with_the_job_and_reported(state, tmp_path, caplog):
    _fill_form(state)

    outcome = run_control.run_docking(state, tmp_path, _StartFails)

    assert outcome.error == "Could not start the run — see the log for details."
    [record] = [r for r in caplog.records if r.name == "ui.core.run_control"]
    assert re.fullmatch(r"could not start the run of job_\d{8}_\d{6}_\w+", record.getMessage())
    assert record.exc_info is not None
    assert list(tmp_path.iterdir()) == []  # the Job folder nothing ran in is removed


def test_a_failed_redock_start_is_reported(state, tmp_path, factory):
    _active_completed_session(state, tmp_path)
    state.form["param_center_x"] = "9"
    assert run_control.run_docking(state, tmp_path, factory).error is None
    assert state.pending_rerun

    outcome = run_control.confirm_redock(state, tmp_path, _StartFails)

    assert outcome.error == "Could not start the redock — see the log for details."


def test_a_redock_runs_in_the_sessions_output_base(state, tmp_path, factory):
    _active_completed_session(state, tmp_path)
    state.form["param_center_x"] = "9"
    run_control.run_docking(state, tmp_path, factory)

    run_control.confirm_redock(state, tmp_path, factory)

    args, _kwargs = factory.made[-1].started_with
    assert args[1] == JOB_ID and args[2] == str(tmp_path)


# ---------------------------------------------------------------------------
# No tool-call configuration
# ---------------------------------------------------------------------------

def _unconfigured():
    from common.config import load_tool_service_settings

    load_tool_service_settings({})  # raises ConfigError naming MCP_SHARED_SECRET


def test_run_without_tool_configuration_makes_no_job_and_says_why(state, tmp_path):
    _fill_form(state)

    outcome = run_control.run_docking(state, tmp_path, _unconfigured)

    assert "MCP_SHARED_SECRET" in (outcome.error or "")
    assert list(tmp_path.iterdir()) == []
    assert state.job_id is None and state.bridge is None


def test_confirm_without_tool_configuration_starts_nothing_and_says_why(state, tmp_path, factory):
    _active_completed_session(state, tmp_path)
    state.form["param_center_x"] = "9.0"
    run_control.run_docking(state, tmp_path, factory)

    outcome = run_control.confirm_redock(state, tmp_path, _unconfigured)

    assert "MCP_SHARED_SECRET" in (outcome.error or "")
    assert state.bridge is None


def test_run_while_a_run_is_going_is_refused_inline(state, tmp_path, factory):
    _fill_form(state)
    state.bridge = FakeBridge(running=True)

    outcome = run_control.run_docking(state, tmp_path, factory)

    assert outcome == Outcome(error=f"{run_control.RUNNING_REASON} before docking again.")
    assert factory.made == [] and list(tmp_path.iterdir()) == []


def test_confirm_while_a_run_is_going_is_refused_and_keeps_the_plan(state, tmp_path, factory):
    _active_completed_session(state, tmp_path)
    state.form["param_center_x"] = "9.0"
    run_control.run_docking(state, tmp_path, factory)
    staged = state.pending_rerun
    state.bridge = FakeBridge(running=True)

    outcome = run_control.confirm_redock(state, tmp_path, factory)

    assert outcome == Outcome(error=f"{run_control.RUNNING_REASON} before redocking.")
    assert state.pending_rerun == staged and factory.made == []


def test_a_form_value_that_is_not_a_number_is_refused_inline(state, tmp_path, factory):
    _fill_form(state)
    state.form["param_center_x"] = "ten"

    outcome = run_control.run_docking(state, tmp_path, factory)

    assert outcome.error and "'ten' is not a number." in outcome.error
    assert factory.made == []


def test_a_run_without_a_job_name_has_an_empty_one(state, tmp_path, factory):
    _fill_form(state)
    state.form.pop("param_job_name", None)

    run_control.run_docking(state, tmp_path, factory)

    assert state.job_name == "" and state.bridge.started_with[1]["job_name"] == ""


def test_a_redock_in_another_input_mode_drops_the_sources_it_left(state, tmp_path):
    """The checkpoint a redock writes is the form's sources, not a merge: an
    uploaded ligand left in the previous Parameters would otherwise be docked
    again beside the IDs now named, since IDs do not contradict files."""
    sm = WorkflowStateManager(tmp_path / JOB_ID)
    sm.save_parameters_checkpoint(
        with_default_parameters({"protein_file": "/u/p.pdb", "ligand_files": ["/u/l.sdf"],
                                 "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}),
        source="initial_parse",
    )
    state.interactive_session.activate(
        JOB_ID, sm, last_results={"status": "completed", "services_executed": list(WORKFLOW_STEPS)}
    )
    state.job_id = state.viewed_job_id = JOB_ID
    _fill_form(state)  # the RCSB mode: protein_id and ligand_ids

    run_control.plan_redock(state, collect_form_params(state))

    saved = sm.load_latest_parameters()
    assert saved["protein_id"] == "6lu7" and saved["ligand_ids"] == ["ATP"]
    # Replaced, not merged: the previous mode's sources are cleared, so a run
    # reading this checkpoint docks the IDs alone.
    assert not saved.get("ligand_files") and not saved.get("protein_file")
