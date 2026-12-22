"""One browser client's page controller.

It holds the client's :class:`~ui.core.state.GuiSession` and what every
action needs besides it (``output_base``, the bridge class), runs the live
progress timer, and redraws the views after anything changes state.

Each event handler calls a ``ui/core`` action and then :meth:`sync`, which
asks every view to bring its widgets in line with the state. The views
update only what changed, so a redraw costs little.

All clients share one event loop, so slow file work runs off it
(``run.io_bound``): the views' timer reads (:meth:`View.poll`), a geometry
command's receptor read (:meth:`apply_geometry`) and a results bundle copy
(:meth:`start_save`, from the chat, the Results tab's panel or its conflict
buttons); those last two take up to 80 ms and 37 s on a Docker Desktop
bind mount. A save, and a session's delete,
hold :attr:`PageController.busy` (the state's ``busy``) while they run.

When a run finishes, completed or failed, the page switches to the Results
tab (:attr:`PageController.show_results`); a stopped run leaves it where it is.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Callable, Optional, Protocol

from nicegui import background_tasks, run

from ui import orchestrator_bridge
from ui.core import box_picker, chat, run_control, save_results
from ui.core.state import DELETING, SAVING, GuiSession, Outcome, reply
from ui.job_history import plain_text

__all__ = ["DELETING", "SAVING", "PageController", "View"]

logger = logging.getLogger(__name__)

# How often a client's timer checks its background jobs. Tests shorten it.
POLL_INTERVAL_S = 1.0

# The chat's reply when a run command staged a redock plan: the button has
# only the dialog, but a chat message should get an answer.
REDOCK_STAGED = "Redock plan ready — confirm it in the dialog."

# The finished runs that switch the page to the Results tab.
SHOW_RESULTS_ON = ("completed", "failed")


class View(Protocol):
    def sync(self) -> None:
        """Bring the widgets in line with the state. No file I/O: a sync
        runs on every event, on the shared event loop."""

    async def poll(self) -> None:
        """Re-read what the view shows from disk, off the event loop. The
        timer calls it before a sync while a job is running."""


class PageController:
    def __init__(self, state: GuiSession, output_base: Path, tools: Callable[[], Any]) -> None:
        self.state = state
        # The tool-call port, from the GUI's composition root (ui_nice/app.py); called when a
        # bridge is made, so a page that never runs a dock never needs the shared secret.
        self._tools = tools
        self.output_base = Path(output_base)
        self.upload_dir = self.output_base / "uploads"
        # An action's Outcome.error, shown next to the action buttons until
        # the next action.
        self.error: Optional[str] = None
        # Why the box picker's last Load didn't start, (message, severity),
        # shown under its button until the next action.
        self.picker_message: Optional[tuple[str, str]] = None
        # True while views write the state into their widgets: NiceGUI fires
        # a widget's change handler on a programmatic change too, and the
        # handlers ignore those (the state already holds the value).
        self.syncing = False
        self._views: list[View] = []
        # Switches the page to the Results tab (set by the layout).
        self.show_results: Optional[Callable[[], None]] = None
        # Geometry commands are applied one at a time, in the order sent.
        self._geometry_lock = asyncio.Lock()

    @property
    def busy(self) -> Optional[str]:
        """What runs in the background (SAVING, DELETING), or None: the
        state's ``busy``. While set, the chat input and the actions that
        would change the session it works on are off: Run, Confirm redock,
        Save Session, New Session and Reset, and the Sessions tab's Load,
        Delete and Restore revision (blocked_reason) -- else a Delete during
        a save removes the job dir under the copy, and a Load swaps the
        session it reports to."""
        return self.state.busy

    @busy.setter
    def busy(self, value: Optional[str]) -> None:
        self.state.busy = value

    def bridge_factory(self):
        """A new docking bridge. Looked up at call time, so a test that swaps
        ``ui.orchestrator_bridge.OrchestratorBridge`` reaches it."""
        return orchestrator_bridge.OrchestratorBridge(self._tools())

    def add_view(self, view: View) -> None:
        self._views.append(view)

    def sync(self) -> None:
        self.syncing = True
        try:
            for view in self._views:
                view.sync()
        finally:
            self.syncing = False

    def blocked_reason(self) -> Optional[str]:
        """Why the actions that change or replace the session are off -- a
        run going in this client, or background work (:attr:`busy`) -- or None."""
        return run_control.blocked_reason(self.state)

    def start_action(self) -> None:
        """Called first by every action handler: an earlier action's
        messages are cleared."""
        self.error = None
        self.picker_message = None

    def show_outcome(self, outcome: Outcome) -> None:
        if outcome.error:
            self.error = outcome.error
        self.sync()

    # ── The background jobs ─────────────────────────────────────────────────

    def process(self) -> bool:
        """Fold the background jobs' progress and outcome into the state:
        the docking run's log and finish, and the box picker's receptor
        prep (which a geometry chat command can start). Returns whether the
        state changed."""
        changed = run_control.process_docking_bridge(self.state)
        if box_picker.process_box_picker_bridge(self.state, self.output_base, apply_geometry=self.apply_geometry):
            changed = True
        return changed

    async def tick(self) -> None:
        """The timer: redraw while a job runs, and whenever processing it
        changed the state -- including a job that ended before any tick saw
        it running."""
        was_done = self.state.job_done
        changed = self.process()
        if self.state.job_done and not was_done:
            self._show_finished_run()
        if not (changed or run_control.any_bridge_running(self.state)):
            return
        for view in self._views:
            await view.poll()
        self.sync()

    def _show_finished_run(self) -> None:
        bridge = self.state.bridge
        status = "failed" if bridge.get_error() else (bridge.get_result() or {}).get("status")
        if status in SHOW_RESULTS_ON and self.show_results is not None:
            self.show_results()

    # ── Slow commands, run off the event loop ────────────────────────────────

    def apply_geometry(self, state: GuiSession, receptor_path: Path, target: str) -> None:
        """``ui.core`` 's *apply_geometry*: read the receptor off the event
        loop, then apply the geometry and redraw."""
        background_tasks.create(
            self._apply_geometry(Path(receptor_path), target, chat.parse_context(state)),
            name="protein geometry",
        )

    async def _apply_geometry(self, receptor_path: Path, target: str, context: tuple) -> None:
        async with self._geometry_lock:
            try:
                center, box_size = await run.io_bound(box_picker.read_protein_geometry, receptor_path)
            except (OSError, ValueError) as exc:
                box_picker.geometry_failed(self.state, exc)
            else:
                if chat.context_changed(context, self.state):
                    # A Load, an undo or a New Session while the receptor was
                    # being read: this box belongs to the session it started on.
                    reply(self.state, chat.STALE_PARSE_REPLY)
                else:
                    box_picker.set_protein_geometry(self.state, target, center, box_size)
        self.sync()

    def run_docking(self) -> None:
        """``ui.core.chat`` 's *run_docking*: what a Run Docking click does
        (``SetupView._on_run``), with any refusal as the chat's reply, since
        that is where the user is looking. A redock stages its plan, and
        the next sync opens the Confirm redock dialog."""
        blocked = self.blocked_reason()
        if blocked is not None:
            reply(self.state, f"{blocked} before docking again.")
            return
        outcome = run_control.run_docking(self.state, self.output_base, self.bridge_factory)
        if outcome.error:
            reply(self.state, outcome.error)
        elif self.state.pending_rerun:
            reply(self.state, REDOCK_STAGED)

    def run_save(self, intent: dict) -> None:
        """``ui.core.chat`` 's *run_save*: check the save now, copy the
        bundle off the event loop, then reply."""
        self.start_save(*save_results.plan_chat_save(self.state, self.output_base, intent))

    def start_save(self, message: Optional[str], job: Optional[save_results.SaveJob]) -> None:
        """Run a save that ``ui.core.save_results`` planned: the copy off the
        event loop, then the reply. Without a job, *message* (if any) is the
        reply: why it couldn't be planned."""
        if job is None:
            if message:
                reply(self.state, message)
            return
        self.busy = SAVING
        background_tasks.create(self._save(job), name="save results")

    async def _save(self, job: save_results.SaveJob) -> None:
        try:
            result = await run.io_bound(save_results.write_bundle, job)
            reply(self.state, save_results.finish_save(self.state, job, result))
        except Exception as exc:
            # Background-task boundary: save_results_bundle reports file
            # errors itself, so this is anything else (e.g. unreadable
            # checkpoints). Without it the user would get no reply at all.
            logger.exception("save results as %r failed", job.name)
            reply(self.state, f"Save failed: {plain_text(str(exc))}")
        finally:
            self.busy = None
            self.sync()
