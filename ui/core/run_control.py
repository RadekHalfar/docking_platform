"""Run, redock, stop and save-session actions.

Replies go into ``state.messages``; what else
the page must do comes back as an :class:`~ui.core.state.Outcome`
(``error``: an inline error next to the control).

The bridge class is passed in (*bridge_factory*), never imported here: the
GUI tests swap it for a fake, and the GUI owns which class it runs.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Optional

from common.utils import generate_job_id
from services.llm_orchestrator.interactive_session import compute_changed_params
from services.llm_orchestrator.job_cleanup import discard_unstarted_job
from services.llm_orchestrator.rerun_planner import compute_rerun_steps, missing_required_params
from services.llm_orchestrator.step_outcome import outcome_notes
from services.llm_orchestrator.workflow_definition import WORKFLOW_STEPS, with_default_parameters
from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager
from ui.core.form import FormError, clear_box_picker_state, sync_form_into_params
from ui.core.state import BUSY_REASONS, Outcome, reply
from ui.job_history import JOB_NAME_MAX_CHARS, escape_markdown

logger = logging.getLogger(__name__)

BridgeFactory = Callable[[], Any]

RUNNING_REASON = "A session is running — Stop it"


def active_bridge_job_id(state) -> Optional[str]:
    """job_id this client's own docking bridge is actively running, if any.

    Only this client's own bridge is visible here -- a different
    tab/process running the same job_id is not detectable, and that
    residual gap is documented rather than silently assumed solved.

    Used to guard every action that would detach the state from the job a
    live bridge is writing into (New Session, Reset, Load, Delete, restore,
    save) -- detaching without checking this first would orphan the running
    background thread (it keeps writing to its job_dir with nothing left in
    the state able to observe or stop it) and, for Load/Delete
    specifically, desyncs ``job_id`` from the bridge's real target, which
    defeats the very running-job guard those actions rely on.
    """
    bridge = state.bridge
    if bridge is not None and bridge.is_running():
        return state.job_id
    return None


def any_bridge_running(state) -> bool:
    """Whether the docking bridge or the box picker's receptor prep is running."""
    return any(b is not None and b.is_running() for b in (state.bridge, state.box_picker_bridge))


def blocked_reason(state) -> Optional[str]:
    """Why the actions that change or replace the session are refused -- a
    run going in this client, or background work (``state.busy``) -- or
    None. Run, Confirm redock and Save Session check it themselves; the GUI
    also disables their buttons with it."""
    bridge = state.bridge
    if bridge is not None and bridge.is_running():
        return RUNNING_REASON
    if state.busy is not None:
        return BUSY_REASONS[state.busy]
    return None


def _start(bridge_factory: BridgeFactory, workflow: dict, job_id: str, output_base: Path, **kwargs):
    """A started bridge, or None when the start failed (logged with its
    traceback). Only a failed thread start (RuntimeError) or I/O (OSError)
    is caught; anything else is a programming error and propagates."""
    bridge = bridge_factory()
    try:
        bridge.start_workflow(workflow, job_id, str(output_base), **kwargs)
    except (RuntimeError, OSError):
        logger.exception("could not start the run of %s", job_id)
        return None
    return bridge


def run_docking(state, output_base: Path, bridge_factory: BridgeFactory) -> Outcome:
    """"Run Docking": start a new job, or -- with a session active -- stage
    a redock plan for confirmation (:func:`plan_redock`). Refused while
    :func:`blocked_reason` gives a reason. The run state (job id, the
    session's activation, the bridge) is assigned only once the run has
    started."""
    blocked = blocked_reason(state)
    if blocked is not None:
        return Outcome(error=f"{blocked} before docking again.")
    # NOTE (known limitation): this, confirm_redock() and save_session() do their file work
    # (validation's file checks, WorkflowStateManager init, checkpoint,
    # job.log) inline: 150-600 ms per click on a Docker Desktop bind mount,
    # which NiceGUI runs on the event loop every client shares. Fix if the
    # GUI serves more than one user, or a stall is noticed: split each like
    # ui.core.save_results (plan on the loop -> file work in run.io_bound ->
    # apply on the loop), with state.busy (GuiSession) holding the session
    # meanwhile. Likewise, NiceGUI's Load (sessions.resume_session) and its Save
    # results bundle click (save_results.plan_save's save_block_reason) do
    # the same kind of reads inline, ~55 ms for the largest (1.2 MB)
    # session; the same fix and trigger apply.
    try:
        params = sync_form_into_params(state)
    except FormError as exc:
        return Outcome(error=str(exc))

    session = state.interactive_session
    if session.has_active_job():
        return plan_redock(state, params)

    # Always include visualization — it runs after docking and produces the PNG.
    services = list(WORKFLOW_STEPS)
    try:
        validated = state.parser.validate_workflow({"services": services, "parameters": params})
    except ValueError as exc:
        # A domain refusal; anything else is a programming error and
        # propagates with its traceback.
        return Outcome(error=f"Validation error: {exc}")

    missing = validated.get("missing_required", [])
    if missing:
        reply(state, f"Cannot start — required parameters missing: **{', '.join(missing)}**.")
        return Outcome()

    job_id = generate_job_id()
    job_name = state.form.get("param_job_name", "").strip()[:JOB_NAME_MAX_CHARS]

    state_manager = WorkflowStateManager(Path(output_base) / job_id)
    state_manager.save_parameters_checkpoint(validated["parameters"], source="initial_parse")
    state_manager.clear_draft_parameters()

    bridge = _start(
        bridge_factory, validated, job_id, output_base, job_name=job_name, state_manager=state_manager
    )
    if bridge is None:
        # Nothing ran in the new Job folder: remove it rather than leave a
        # Job that holds only the Parameters it never ran.
        discard_unstarted_job(state_manager.job_dir)
        return Outcome(error="Could not start the run — see the log for details.")

    # A brand-new job has started -- any box-picker receptor loaded for a
    # previous (unrelated) protein/session no longer applies. Without this,
    # a geometry chat command would keep preferring that stale path over
    # this new job's own prepare_protein result once it completes, silently
    # computing geometry from the wrong protein.
    clear_box_picker_state(state)
    state.job_id = job_id
    state.job_name = job_name
    state.viewed_job_id = job_id
    state.job_done = False
    state.run_log = []
    session.activate(job_id, state_manager)
    state.bridge = bridge

    reply(state, f"Starting docking session `{job_id}`...")
    return Outcome()


def plan_redock(state, params: dict) -> Outcome:
    """Diff *params* against the active session's last checkpoint and, if a
    rerun is warranted, stage a plan (``state.pending_rerun``) for
    confirmation.

    Mirrors the CLI's ``_execute_partial_rerun`` (describe_rerun_plan +
    ``[Y/n]`` prompt) via a two-step "Run Docking" → "Confirm redock" pair,
    since a GUI has no blocking ``input()``.
    """
    session = state.interactive_session
    # The form doesn't carry every parameter (energy_range, num_modes,
    # population, ...): with the defaults filled in, params is what the
    # checkpoint below holds and what the redock runs with.
    params = with_default_parameters(params)
    old_params = session.state_manager.load_latest_parameters() or {}
    changed = compute_changed_params(old_params, params)
    # pending_changed_params holds changes already checkpointed but not yet
    # run to completion: a restored revision, or an
    # earlier redock that was cancelled / failed. The form matches the
    # checkpoint in those cases, so the diff alone would miss them.
    rerun_keys = changed | session.pending_changed_params

    # Steps the last run never got to (stopped or failed part-way) must run
    # even with no parameter change, and must stay plannable: intersecting
    # with the executed steps alone would drop dock/visualize for good after
    # a stopped first run.
    last = session.last_results or {}
    executed = set(last.get("services_executed", []))
    unfinished = set() if last.get("status") == "completed" else set(WORKFLOW_STEPS) - executed
    # Nor did a run that was interrupted: it left no result to see here.
    unfinished |= set(session.state_manager.steps_to_redo())
    if not rerun_keys and not unfinished:
        reply(state, "No parameter changes detected — nothing to redock.")
        return Outcome()

    planned = set(compute_rerun_steps(rerun_keys, original_services=executed | unfinished)) | unfinished
    steps = [s for s in WORKFLOW_STEPS if s in planned]

    # Checked before the checkpoint: a refused redock writes no revision
    # (e.g. a cleared Docking Box, which the params no longer carry).
    missing = missing_required_params(steps, params)
    if missing:
        return Outcome(
            error="Cannot redock — required parameters are missing: " + ", ".join(sorted(set(missing)))
        )

    if changed:
        session.state_manager.save_parameters_checkpoint(params, source="interactive_update")
        session.state_manager.clear_draft_parameters()

    if not steps:
        reply(state, "Parameters updated, but no steps need to be re-executed.")
        # Not for the reply: the checkpoint above is a new revision, which
        # the revision history panel must show.
        return Outcome()

    # The checkpoint above now runs ahead of the results on disk until a
    # run completes (process_docking_bridge() clears this) -- Cancel must
    # not lose that.
    session.refresh_pending(changed)

    state.pending_rerun = {"job_id": session.job_id, "steps": steps, "params": params}
    return Outcome()


def confirm_redock(state, output_base: Path, bridge_factory: BridgeFactory) -> Outcome:
    """"Confirm redock": run the staged plan. Refused while
    :func:`blocked_reason` gives a reason; the plan then stays staged."""
    blocked = blocked_reason(state)
    if blocked is not None:
        return Outcome(error=f"{blocked} before redocking.")
    pending = state.pending_rerun
    state.pending_rerun = None
    if not pending:
        return Outcome()

    session = state.interactive_session
    if pending.get("job_id") != session.job_id:
        # The active session changed (e.g. a Load) after this plan was
        # staged but before it was confirmed -- the staged steps/params
        # were computed for a different job_id and must not be applied here.
        return Outcome(
            error="Redock plan was for a different session and has been discarded — please try again.",
        )

    rerun_workflow = {"services": pending["steps"], "parameters": pending["params"]}

    bridge = _start(
        bridge_factory, rerun_workflow, session.job_id, output_base,
        job_name=state.job_name, state_manager=session.state_manager,
    )
    if bridge is None:
        # The plan is gone, but its checkpoint stays and
        # pending_changed_params keeps it plannable on the next Run.
        return Outcome(error="Could not start the redock — see the log for details.")

    state.job_done = False
    state.run_log = []
    state.viewed_job_id = session.job_id
    state.bridge = bridge

    reply(state, f"Redocking `{session.job_id}` — steps: {', '.join(pending['steps'])}...")
    return Outcome()


def cancel_redock(state) -> Outcome:
    """"Cancel" on a staged redock plan. Its checkpoint stays, and
    ``pending_changed_params`` keeps it plannable next time."""
    state.pending_rerun = None
    return Outcome()


def stop_run(state) -> Outcome:
    """"Stop": ask the running docking bridge to stop (see
    ``OrchestratorBridge.request_stop``)."""
    if state.bridge is not None and state.bridge.is_running():
        state.bridge.request_stop()
    return Outcome()


def save_session(state) -> Outcome:
    """"Save Session": persist the form's parameter edits as a draft,
    without running/redocking anything. Lets edits (e.g. a box-size tweak)
    survive switching to a different session and back.

    With nothing changed against the checkpoint, any earlier draft is
    dropped: Load prefers a draft, so a stale one would bring back an edit
    the form has since been set back from. Refused while
    :func:`blocked_reason` gives a reason."""
    blocked = blocked_reason(state)
    if blocked is not None:
        return Outcome(error=f"{blocked} before saving the session.")
    session = state.interactive_session
    if not session.has_active_job():
        return Outcome()
    try:
        params = sync_form_into_params(state)
    except FormError as exc:
        return Outcome(error=str(exc))
    checkpointed = session.state_manager.load_latest_parameters() or {}
    if not compute_changed_params(checkpointed, params):
        session.state_manager.clear_draft_parameters()
        reply(state, "No parameter changes to save.")
    else:
        session.state_manager.save_draft_parameters(params)
        reply(state, "Parameters saved. Click **Run Docking** to apply them.")
    return Outcome()


def process_docking_bridge(state) -> bool:
    """Collect a running job's log lines into ``state.run_log`` and, once
    it has finished, record the outcome and post the reply -- exactly once
    (``state.job_done``). Called on every page update / poll tick.

    Returns whether the state changed (new log lines, or the outcome
    recorded), so a GUI that redraws only on change (NiceGUI's timer) also
    draws a run that ended before any tick saw it running."""
    bridge = state.bridge
    if not bridge:
        return False

    # Drained once more after the job ends, or its last lines ("WORKFLOW
    # COMPLETED SUCCESSFULLY") are lost. is_running() is read *before*
    # draining: once the thread is seen finished, everything it printed is
    # already queued. The log is the run's own, not the last chat message's
    # a chat sent mid-run stays as typed.
    running = bridge.is_running()
    lines = bridge.get_log_lines()
    state.run_log.extend(lines)
    if running or state.job_done:
        return bool(lines)
    result = bridge.get_result()
    error = bridge.get_error()
    # Sync the session's view of "what's been run" from the already-merged
    # result execute_workflow() returns, so a subsequent redock's
    # original_services/last_results reflect this run instead of going
    # stale -- reusing the on-disk merge execute_workflow() already does
    # rather than re-deriving it here.
    session = state.interactive_session
    if result is not None and session.has_active_job() and session.job_id == state.job_id:
        session.last_results = result

    status = (result or {}).get("status")
    if status == "completed":
        # The checkpointed parameters have now actually been run. Only a
        # *completed* run clears them (stricter than the CLI): after a
        # stop/failure the results on disk still predate them, so the next
        # redock must still include them.
        if session.job_id == state.job_id:
            session.pending_changed_params = set()
        notes = outcome_notes(result)
        if notes:
            # The blank line before the list: the chat's markdown renders a
            # list only after one.
            outcome_message = "⚠️ Workflow completed with warnings:\n\n" + "\n".join(
                f"- {escape_markdown(note)}" for note in notes
            )
        else:
            outcome_message = "Workflow completed successfully!"
    elif error:
        outcome_message = f"Workflow failed: {error}"
    elif status == "cancelled":
        outcome_message = "Session stopped."
    elif status == "failed":
        outcome_message = "Workflow failed: " + ("; ".join(result.get("errors", [])) or "unknown error")
    elif result is None:
        # Finished with neither a result nor an error: still an ending the
        # user must see, never a run left looking "running".
        outcome_message = "Workflow failed: the run ended without a result."
    else:
        outcome_message = f"Workflow failed: the run ended with status {status!r}."
    state.job_done = True
    reply(state, outcome_message)
    return True
