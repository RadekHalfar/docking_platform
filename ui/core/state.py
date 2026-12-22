"""The GUI's per-client state as a plain object.

``GuiSession`` holds everything the GUI's logic reads and writes, one per
browser client. Widget-local state (rename toggles, the revision selector,
pose grids, upload bookkeeping) stays in the views; it is not logic state.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from common.docking_algorithm import DEFAULT_DOCKING_ALGORITHM
from services.llm_orchestrator.interactive_session import InteractiveSession
from services.llm_orchestrator.workflow_parser import WorkflowParser
from ui.worker_cap import WorkerCap, default_worker_count

GREETING_MESSAGE = {
    "role": "assistant",
    "content": (
        "Hello! Describe your docking workflow or use the form on the left.\n\n"
        "Example: *Download 6lu7 and dock ATP with center 10 20 30 box 25 30 35*"
    ),
}

# The parameter form's input modes, in the order mode_for_source tries
# them (ui.core.form.MODE_SOURCES says which sources each one uses).
INPUT_MODES = ("rcsb", "local_files", "folder", "mixed")
INPUT_MODE_LABELS = {
    "rcsb": "RCSB IDs",
    "local_files": "Local Files",
    "folder": "Batch Processing",
    "mixed": "Mixed",
}
DEFAULT_INPUT_MODE = "local_files"

# GuiSession.busy while a results bundle is copied, or a session deleted.
SAVING = "Saving results..."
DELETING = "Deleting session..."
# Why the actions that change the session are off while busy.
BUSY_REASONS = {
    SAVING: "Results are being saved — wait for that",
    DELETING: "A session is being deleted — wait for that",
}


def form_defaults(worker_cap: WorkerCap) -> Dict[str, Any]:
    """The parameter form's fields and their empty values, under the
    ``param_*`` field names. ``input_mode`` is not here: a Load resets every
    field below except the session name, but keeps the input mode."""
    return {
        "param_job_name": "",
        "param_protein_id": "",
        "param_ligand_ids_text": "",
        "param_ligand_folder_path": "",
        "param_center_x": "",
        "param_center_y": "",
        "param_center_z": "",
        "param_box_x": "",
        "param_box_y": "",
        "param_box_z": "",
        "param_ph": "7.4",
        "param_exhaustiveness": "8",
        "param_cpu": 1,
        "param_parallel": False,
        "param_co_dock": False,
        "param_max_workers": default_worker_count(worker_cap),
        "param_docking_algorithm": DEFAULT_DOCKING_ALGORITHM,
    }


def reply(state, content: str) -> None:
    """Post an assistant chat message. The one place ``ui/core`` writes a
    reply, so a GUI that pushes chat updates has a single spot to hook."""
    state.messages.append({"role": "assistant", "content": content})


@dataclass(frozen=True)
class Outcome:
    """What a GUI action asks of the page beyond the replies it appended to
    ``messages``: ``error`` -- show this next to the control, not in the
    chat. The page redraws after every action anyway."""

    error: Optional[str] = None


@dataclass
class GuiSession:
    """One browser client's GUI state. Never module-global: every client gets its own."""

    worker_cap: WorkerCap
    messages: List[dict] = field(default_factory=lambda: [dict(GREETING_MESSAGE)])
    # Workflow parameters, incl. what the form doesn't show (upload paths,
    # chat-parsed values); the form is folded in before a run.
    params: Dict[str, Any] = field(default_factory=dict)
    # The parameter form's field values, keyed as form_defaults() + input_mode.
    form: Dict[str, Any] = field(default_factory=dict)
    settings: Dict[str, Any] = field(default_factory=dict)
    llm_client: Any = None
    parser: WorkflowParser = field(default_factory=WorkflowParser)
    interactive_session: InteractiveSession = field(default_factory=InteractiveSession)
    # The docking run's OrchestratorBridge (kept after it finishes, for its result).
    bridge: Any = None
    # The "Load receptor for box picking" job's bridge, cleared once handled.
    box_picker_bridge: Any = None
    job_id: Optional[str] = None
    job_name: str = ""
    viewed_job_id: Optional[str] = None
    # The finished docking run has been handled (reply posted, results synced).
    job_done: bool = False
    # The docking run's streamed log lines. A fresh list per run (run_docking,
    # confirm_redock), so a GUI can tell a new run's log by its identity; the
    # chat messages never carry it.
    run_log: List[str] = field(default_factory=list)
    # A staged redock awaiting confirmation: {"job_id", "steps", "params"}.
    pending_rerun: Optional[dict] = None
    comparison: Optional[dict] = None
    # A save-as name clash awaiting Overwrite / Save as: {"job_id", "name", "scope", "suggested"}.
    save_conflict: Optional[dict] = None
    box_picker_receptor_pdb: Optional[str] = None
    # The protein that receptor was prepared from (an ID or a file name), so a
    # geometry command cannot read it for a protein it is not of.
    box_picker_receptor_protein: Optional[str] = None
    box_picker_error: Optional[str] = None
    # Geometry chat commands ("center", "box_size") waiting for a receptor
    # prep job, in the order given; None when nothing is waiting.
    pending_geometry_targets: Optional[Tuple[str, ...]] = None
    # Background work on this client's sessions (SAVING, DELETING), or None.
    # While set, the actions that would change the session it works on are
    # refused (ui.core.run_control.blocked_reason).
    busy: Optional[str] = None

    def __post_init__(self) -> None:
        for key, default in {**self.form_defaults, "input_mode": DEFAULT_INPUT_MODE}.items():
            self.form.setdefault(key, default)

    @property
    def form_defaults(self) -> Dict[str, Any]:
        return form_defaults(self.worker_cap)
