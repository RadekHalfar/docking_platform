"""Session history actions: Load, rename, delete, revision history and
undo.

Scanning the sessions on
disk is ``ui.job_history``'s job (it re-reads only sessions that changed);
:func:`list_sessions` gives both lists in one call, and when to re-list is
the GUI's concern.

Rename and delete come in two halves: the file work
(:func:`rename_session_file`, :func:`remove_session_dir`), which NiceGUI
runs off its event loop, and the state update that follows it
(:func:`apply_session_rename`, :func:`forget_session`).
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional

from common.file_io import load_json_dict_or_none
from services.llm_orchestrator.workflow_definition import CORE_PARAMS, WORKFLOW_STEPS
from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager, describe_revision
from ui.core.form import (
    clear_box_picker_state,
    detach_run,
    load_session_params,
    mode_for_source,
    start_new_session,
)
from ui.core.run_control import active_bridge_job_id
from ui.core.state import BUSY_REASONS, reply
from ui.job_history import JOB_NAME_MAX_CHARS, escape_markdown, list_completed_and_failed_jobs, rename_job

# A failed session's first error, as its row shows it.
FIRST_ERROR_CHARS = 80


def load_workflow_results(output_base: Path, job_id: str) -> Optional[dict]:
    """Read workflow_results.json straight from disk for a job.

    Used to view jobs loaded from history (or run in a previous session /
    via the CLI), which have no in-memory OrchestratorBridge to poll.
    """
    return load_json_dict_or_none(Path(output_base) / job_id / "workflow_results.json")


def load_params_into_form(state, params: dict) -> None:
    """Make *params* the form's full parameter state: ``state.params``, every
    form field (load_session_params) and the chat parser. Shared by a Load
    and a revision restore.
    """
    # A receptor loaded for box picking belongs to the previous protein; kept
    # across a Load or restore that changes the protein, a geometry chat
    # command would compute from the wrong one (New Session and a fresh job
    # clear it too).
    protein_keys = ("protein_id", "protein_file")
    if [state.params.get(k) for k in protein_keys] != [params.get(k) for k in protein_keys]:
        clear_box_picker_state(state)
    load_session_params(state, params)
    # Seed parser.parsed_workflow so a chat follow-up sent right after this
    # merges onto these parameters instead of being treated as a brand-new
    # workflow (see the parse_followup_with_llm use in the chat handler).
    state.parser.validate_workflow({"services": list(WORKFLOW_STEPS), "parameters": params})


NO_PARAMETERS_REPLY = (
    "Showing session `{job_id}`. It has no saved parameters (e.g. a box-picker "
    "receptor preparation), so it can't be redocked here — **Run Docking** starts "
    "a new session with the form's parameters."
)
UNSHOWABLE_SOURCE_REPLY = (
    "Showing session `{job_id}`. Its parameters combine sources no input mode can "
    "show (e.g. a Protein ID together with a protein file), so it can't be redocked "
    "here — **Run Docking** starts a new session with the form's parameters."
)


def _has_revision_history(job_dir: Path) -> bool:
    """Whether *job_dir* has a Revision history (a manifest or checkpoints)
    -- checked before a WorkflowStateManager is built, which would write a
    fresh manifest into a Job that never had one."""
    checkpoints = job_dir / "checkpoints"
    return (job_dir / "workflow_manifest.json").exists() or (
        checkpoints.is_dir() and any(checkpoints.iterdir())
    )


def resume_session(state, job: dict, output_base: Path) -> bool:
    """"Load": show a session's results *and* resume it as the active
    interactive session, so redocking can continue immediately instead of
    starting a brand-new job on the next "Run Docking". Returns True.

    A Job the form cannot carry on is loaded **view only** (returns False):
    one without saved Parameters (no draft, no checkpoint -- e.g. a box
    picker's prep Job), or one whose Parameters no input mode can show
    (:func:`~ui.core.form.mode_for_source` is None). The GUI then detaches
    as on New Session, keeps the form, views that Job's results and says
    why; nothing is written into the loaded Job, and the next Run starts a
    new one. Otherwise the input mode follows the loaded source.

    *job* is a ``ui.job_history`` listing entry. Reconstructing a
    WorkflowStateManager against an existing job_dir is safe -- it only
    creates the manifest file if missing, never overwrites existing
    checkpoints (see workflow_state_manager.py). It raises for a Job whose
    Revision history cannot be read (``CorruptJsonError``,
    ``UnreadableJsonError``, ``ManifestMissingError`` -- each a ValueError or
    an OSError), before any state changes, so a refused Load leaves the GUI
    on its current Session. The caller must make sure no bridge is running
    (:func:`active_bridge_job_id`).
    """
    job_dir = Path(job["job_dir"])
    state_manager = WorkflowStateManager(job_dir) if _has_revision_history(job_dir) else None
    # A draft (saved via "Save Session" without docking) takes priority
    # over the last real checkpoint since it's strictly newer.
    loaded_params = state_manager and (
        state_manager.load_draft_parameters() or state_manager.load_latest_parameters()
    )
    mode = mode_for_source(loaded_params) if loaded_params else None
    if mode is None:
        start_new_session(state)
        state.viewed_job_id = job["job_id"]
        template = UNSHOWABLE_SOURCE_REPLY if loaded_params else NO_PARAMETERS_REPLY
        reply(state, template.format(job_id=job["job_id"]))
        return False

    state.viewed_job_id = job["job_id"]
    state.form["input_mode"] = mode
    load_params_into_form(state, loaded_params)
    last_results = load_workflow_results(output_base, job["job_id"])
    session = state.interactive_session
    session.activate(job["job_id"], state_manager, last_results=last_results)
    # activate() starts `pending` empty, but the latest parameters may never
    # have run (a restored revision, a cancelled redock plan) -- the next
    # redock would then say "nothing to redock" while Save says "Run
    # Docking first". The per-key detail isn't
    # on disk, so mark everything those parameters affect, as undo does.
    if not state_manager.parameters_ran():
        session.pending_changed_params |= CORE_PARAMS
    state.job_id = job["job_id"]
    state.job_name = job.get("job_name", "")
    # The previous session's run goes, as on New Session: its finished
    # bridge would otherwise be drawn as the loaded session's result, and a redock staged for it must not be confirmed
    # against this job (confirm_redock also checks job_id as a second guard).
    detach_run(state)
    # Keeps process_docking_bridge()'s completion sync from overwriting
    # session.last_results with a previous bridge's result (it only runs
    # while job_done is False, i.e. for a run it's actively tracking).
    state.job_done = True
    return True


def list_sessions(output_base: Path) -> tuple[list[dict], list[dict]]:
    """The completed and the failed/cancelled sessions, each newest first
    (``ui.job_history`` listing entries). Reads every session's results
    file once -- slow with many sessions, so NiceGUI runs it off its loop."""
    return list_completed_and_failed_jobs(str(output_base))


def session_row_label(job: dict, detail: str) -> str:
    """A session row's markdown label: its name in bold (if it has one),
    its id, then *detail*."""
    job_name = job.get("job_name") or ""
    if job_name:
        return f"**{escape_markdown(job_name)}**  `{job['job_id']}`  {detail}"
    return f"{job['job_id']}  {detail}"


def completed_session_detail(job: dict) -> str:
    return f"{job['protein_id']} ({job['ligand_count']} ligand(s))"


def failed_session_detail(job: dict) -> str:
    first_error = job.get("first_error", "Unknown error")
    if len(first_error) > FIRST_ERROR_CHARS:
        first_error = first_error[:FIRST_ERROR_CHARS - 3] + "..."
    return f"{job['protein_id']} — {first_error}"


def rename_session_file(job: dict, new_name: str) -> Optional[str]:
    """Write a session's new display label; returns an error message, or None.

    Only a domain or I/O failure is reported (rename_job raises
    JsonFileError subclasses, each a ValueError or an OSError, and
    FileNotFoundError); anything else propagates with its traceback."""
    try:
        rename_job(job["job_dir"], new_name)
    except (OSError, ValueError) as exc:
        return f"Rename failed: {exc}"
    return None


def apply_session_rename(state, job: dict, new_name: str) -> None:
    """After :func:`rename_session_file`: the viewed session's label and
    the listing entry *job* follow. The entry is what a later Load of it
    resumes with, so a Load before the GUI re-lists (seconds, with many
    sessions) would otherwise keep the old name."""
    name = new_name.strip()[:JOB_NAME_MAX_CHARS]
    job["job_name"] = name
    if state.viewed_job_id == job["job_id"]:
        state.job_name = name


def remove_session_dir(job: dict) -> Optional[str]:
    """Delete a session's directory; returns an error message, or None."""
    try:
        shutil.rmtree(job["job_dir"])
    except OSError as exc:
        return f"Delete failed: {exc}"
    return None


def forget_session(state, job: dict) -> None:
    """After :func:`remove_session_dir`: stop viewing the deleted session,
    and start a new one if it was the active session."""
    if state.viewed_job_id == job["job_id"]:
        state.viewed_job_id = None
    if state.job_id == job["job_id"]:
        start_new_session(state)




def undo_to_revision(state, revision: int) -> str:
    """Restore the active session's parameters to *revision* (``undo <rev>``)
    and return the reply to show.

    Shared by the revision history panel's button and the chat command.
    It rewrites the form, so the GUI redraws the form's fields afterwards.
    """
    session = state.interactive_session
    if not session.has_active_job():
        return "No active session — run or load one first."
    if active_bridge_job_id(state) is not None:
        # The orchestrator re-reads the latest parameters before every
        # step, so a restore now would change the running job mid-flight.
        return "A session is running — Stop it before restoring a revision."
    if state.busy is not None:
        # A save reads the Revision and Parameters on its worker: a restore
        # in between would label the bundle with Parameters it did not check.
        return f"{BUSY_REASONS[state.busy]} before restoring a revision."

    try:
        has_parameters = session.state_manager.load_checkpoint(revision)["parameters"] is not None
    except ValueError as exc:
        return f"Cannot restore revision {revision}: {exc}"
    if not has_parameters:
        # Restoring only a runtime-state checkpoint would roll back
        # workflow_state.json under results it no longer matches, with
        # nothing marked to rerun -- the revision history panel only offers
        # parameter revisions, so chat doesn't either.
        return (
            f"Revision {revision} has no parameter checkpoint — only revisions marked "
            "[params] in `show history` can be restored."
        )

    restored = session.state_manager.restore_revision(revision)["parameters"]

    # A draft would otherwise win over the restored revision on the next Load.
    session.state_manager.clear_draft_parameters()
    state.pending_rerun = None
    load_params_into_form(state, restored)
    # The results on disk come from the newer parameters -- the next redock
    # must rerun everything those affect, even though the form now matches
    # the checkpoint exactly (mirrors the CLI's undo).
    session.pending_changed_params |= CORE_PARAMS
    return (
        f"Restored revision {revision}. The results panel still shows the last run — "
        "click **Run Docking** to rerun with the restored parameters."
    )


def format_history_markdown(revisions: list[dict]) -> str:
    """A job's revision history (``WorkflowStateManager.list_revisions()``)
    as a markdown table -- the GUI's equivalent of the CLI's ``show history``."""
    if not revisions:
        return "No revisions recorded yet."

    lines = ["| Rev | Time (UTC) | Event | Details |", "|---|---|---|---|"]
    for r in revisions:
        details = describe_revision(r)
        timestamp = r["timestamp"][:19].replace("T", " ")
        event, details = (escape_markdown(s).replace("|", "\\|") for s in (r["event_type"], details))
        lines.append(f"| {r['revision']} | {timestamp} | {event} | {details} |")
    return "\n".join(lines)


def revision_panel_data(state_manager) -> tuple[str, Optional[int], list[int]]:
    """What the revision history panel shows, read in one call: the history
    table, the parameters' current revision, and the revisions it can
    restore (those with parameters), newest first."""
    revisions = state_manager.list_revisions()
    restorable = [r["revision"] for r in reversed(revisions) if r["has_parameters"]]
    return format_history_markdown(revisions), state_manager.get_parameters_revision(), restorable


def history_chat_reply(state, intent: dict) -> str:
    """The reply to a deterministic ``show history`` / ``undo [N]`` chat command."""
    session = state.interactive_session
    if intent["intent"] == "show_history":
        if not session.has_active_job():
            return "No active session — no history yet."
        current = session.state_manager.get_parameters_revision()
        return (
            format_history_markdown(session.state_manager.list_revisions())
            + f"\n\nParameters are currently at revision **{current}**. "
            "Type `undo <revision>` to restore one."
        )
    if intent.get("name") is None:
        return "Which revision? e.g. `undo 3` — type `show history` to list them."
    return undo_to_revision(state, int(intent["name"]))
