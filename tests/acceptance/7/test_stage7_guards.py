"""Stage 7, guards (R0-31, R0-36, R0-68): EC8 and EC9 at `ui/core`.

Hermetic: a plain `GuiSession`, recording bridges, a tmp `output_base`. The guard is tested
through core, as EC8 asks; the GUI half (Save Session disabled during a delete) is in
`test_stage7_gui.py`.

    python3 -m pytest tests/acceptance/7/test_stage7_guards.py -p no:cacheprovider
"""

from __future__ import annotations

import copy
import logging
import re

import pytest
from stage7_support import Bridge, Factory, active_session, job_dirs, new_state, rcsb_form

from tests.ui_fakes import RunningBridge
from ui.core import run_control

pytestmark = pytest.mark.acceptance


@pytest.fixture
def output_base(tmp_path):
    base = tmp_path / "out"
    base.mkdir()
    return base


@pytest.fixture
def factory():
    return Factory()


def _block(state, how: str) -> None:
    from ui.core.state import DELETING, SAVING

    if how == "running":
        state.bridge = RunningBridge()
    elif how == "saving":
        state.busy = SAVING
    else:
        state.busy = DELETING


BLOCKS = ["running", "saving", "deleting"]

#: Stage 23's EC7 (R10-18): a user-visible GUI string never calls a stored Job a "session".
SESSION_WORD = re.compile(r"\bsessions?\b", re.IGNORECASE)


# ---------------------------------------------------------------------------
# The rule
# ---------------------------------------------------------------------------

def test_busy_lives_in_the_gui_session_with_its_reasons():
    """EC8: `state.busy` holds SAVING, DELETING or None; each has a reason text.

    DELETING's wording is pinned only as far as EC8 needs it (a distinct marker that says a
    delete is running): Stage 23's EC7 (R10-18) takes the word "session" out of it."""
    from ui.core.state import BUSY_REASONS, DELETING, SAVING

    state = new_state()
    assert state.busy is None
    assert SAVING == "Saving results..."
    assert isinstance(DELETING, str) and "delet" in DELETING.lower() and DELETING != SAVING
    assert not SESSION_WORD.search(DELETING), DELETING
    assert set(BUSY_REASONS) == {SAVING, DELETING}
    assert all(isinstance(r, str) and r for r in BUSY_REASONS.values())


def test_blocked_reason_names_a_running_bridge_first_then_busy():
    """EC8: `blocked_reason(state)` is None when idle, gives the busy reason while a save or a
    delete runs, and a running bridge comes first."""
    from ui.core.state import BUSY_REASONS, DELETING, SAVING

    state = new_state()
    assert run_control.blocked_reason(state) is None

    state.busy = SAVING
    assert run_control.blocked_reason(state) == BUSY_REASONS[SAVING]
    state.busy = DELETING
    assert run_control.blocked_reason(state) == BUSY_REASONS[DELETING]

    state.bridge = RunningBridge()
    running_reason = run_control.blocked_reason(state)
    assert running_reason and running_reason not in BUSY_REASONS.values()

    state.busy = None
    assert run_control.blocked_reason(state) == running_reason

    state.bridge = Bridge()  # finished
    assert run_control.blocked_reason(state) is None


# ---------------------------------------------------------------------------
# The three actions refuse while blocked
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("how", BLOCKS)
def test_run_docking_is_refused_while_blocked(output_base, factory, how):
    """EC8: `run_docking` returns an `Outcome.error` with the reason, starts no bridge and writes
    no checkpoint."""
    state = new_state()
    rcsb_form(state)
    _block(state, how)
    reason = run_control.blocked_reason(state)

    outcome = run_control.run_docking(state, output_base, factory)

    assert outcome.error and reason in outcome.error
    assert factory.made == []
    assert job_dirs(output_base) == []
    assert state.job_id is None


@pytest.mark.parametrize("how", BLOCKS)
def test_a_redock_is_not_planned_while_blocked(output_base, factory, how):
    """EC8: Run on an active Session (the redock plan) is refused too: no checkpoint, no plan."""
    state = new_state()
    state_manager = active_session(state, output_base, factory)
    revisions = len(state_manager.list_revisions())
    made = len(factory.made)
    state.form["param_center_x"] = "9"
    _block(state, how)
    reason = run_control.blocked_reason(state)

    outcome = run_control.run_docking(state, output_base, factory)

    assert outcome.error and reason in outcome.error
    assert len(factory.made) == made
    assert state.pending_rerun is None
    assert len(state_manager.list_revisions()) == revisions


@pytest.mark.parametrize("how", BLOCKS)
def test_confirm_redock_is_refused_while_blocked_and_keeps_the_plan(output_base, factory, how):
    """EC8: `confirm_redock` returns an `Outcome.error`, starts no bridge "and keep[s] a staged
    redock plan"."""
    state = new_state()
    state_manager = active_session(state, output_base, factory)
    state.form["param_center_x"] = "9"
    assert run_control.run_docking(state, output_base, factory).error is None
    staged = copy.deepcopy(state.pending_rerun)
    assert staged
    revisions = len(state_manager.list_revisions())
    made = len(factory.made)
    _block(state, how)
    reason = run_control.blocked_reason(state)

    outcome = run_control.confirm_redock(state, output_base, factory)

    assert outcome.error and reason in outcome.error
    assert len(factory.made) == made
    assert state.pending_rerun == staged
    assert len(state_manager.list_revisions()) == revisions


@pytest.mark.parametrize("how", BLOCKS)
def test_save_session_is_refused_while_blocked(output_base, factory, how):
    """EC8: `save_session` returns an `Outcome.error` and writes no draft."""
    state = new_state()
    state_manager = active_session(state, output_base, factory)
    state.form["param_center_x"] = "9"
    _block(state, how)
    reason = run_control.blocked_reason(state)

    outcome = run_control.save_session(state)

    assert outcome.error and reason in outcome.error
    assert state_manager.load_draft_parameters() is None


# ---------------------------------------------------------------------------
# EC9: a failed start changes nothing
# ---------------------------------------------------------------------------

def _run_state(state) -> dict:
    return {
        "job_id": state.job_id,
        "job_name": state.job_name,
        "viewed_job_id": state.viewed_job_id,
        "bridge": state.bridge,
        "job_done": state.job_done,
        "run_log": list(state.run_log),
        "session": state.interactive_session,
        "session_job": state.interactive_session.job_id,
        "session_active": state.interactive_session.has_active_job(),
    }


def _traceback_logged(caplog, exc) -> bool:
    return any(r.exc_info is not None and r.exc_info[1] is exc for r in caplog.records)


@pytest.mark.parametrize("error", [RuntimeError("can't start new thread"), OSError("no space left")])
def test_a_new_run_whose_start_fails_leaves_the_state_as_before(output_base, factory, caplog, error):
    """EC9: "If starting the run fails … the result is an `Outcome.error` and a logged traceback.
    `job_id`, `job_name`, `viewed_job_id`, `bridge`, `job_done`, `run_log` and the interactive
    session keep their values from before the click"."""
    caplog.set_level(logging.DEBUG)
    state = new_state()
    rcsb_form(state)
    state.form["param_job_name"] = "trial_b"
    state.viewed_job_id = "job_20261201_000000_viewed"
    state.bridge = Bridge(result={"status": "completed", "results": {}})
    state.job_done = True
    state.run_log = ["an earlier run's line"]
    before = _run_state(state)
    factory.start_error = error

    outcome = run_control.run_docking(state, output_base, factory)

    assert outcome.error
    assert _traceback_logged(caplog, error)
    after = _run_state(state)
    assert after["bridge"] is before["bridge"] and after["session"] is before["session"]
    assert after == before


@pytest.mark.parametrize("error", [RuntimeError("can't start new thread"), OSError("no space left")])
def test_a_redock_whose_start_fails_leaves_the_state_as_before(output_base, factory, caplog, error):
    """EC9 for `confirm_redock`: the same values are kept."""
    caplog.set_level(logging.DEBUG)
    state = new_state()
    active_session(state, output_base, factory)
    state.form["param_center_x"] = "9"
    assert run_control.run_docking(state, output_base, factory).error is None
    assert state.pending_rerun
    state.job_done = True
    state.run_log = ["the first run's line"]
    state.viewed_job_id = "job_20261201_000000_viewed"
    before = _run_state(state)
    factory.start_error = error

    outcome = run_control.confirm_redock(state, output_base, factory)

    assert outcome.error
    assert _traceback_logged(caplog, error)
    after = _run_state(state)
    assert after["bridge"] is before["bridge"] and after["session"] is before["session"]
    assert after == before
