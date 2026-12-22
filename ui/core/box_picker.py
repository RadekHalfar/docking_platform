"""The box picker and protein geometry.

The picker keeps no box
of its own: the Docking Box form fields (``form.BOX_FORM_KEYS``) are the
only box state, and a viewer click or a − / + step writes them. The
receptor it shows comes from a background get_input_files +
prepare_protein job (``state.box_picker_bridge``), which a geometry chat
command can also start (``ui.core.chat.protein_geometry_command``).

As in ``run_control``, the bridge class is passed in (*bridge_factory*).
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable, Optional

from common.config import ConfigError
from common.path_utils import from_container_path
from common.pdb_geometry import read_protein_geometry
from common.utils import generate_job_id
from services.llm_orchestrator.interactive_session import (
    receptor_is_of,
    resolve_prepared_protein_pdb_path,
)
from services.llm_orchestrator.workflow_parser import WorkflowParser
from ui.core.form import (
    BOX_FORM_KEYS,
    apply_parsed_params,
    clear_box_picker_state,
    form_ph,
    protein_source,
    read_box_fields,
    run_parameters,
    run_source,
)
from ui.core.state import reply
from ui.job_history import plain_text

logger = logging.getLogger(__name__)

# Smallest box edge (Å) the box picker's − buttons step down to.
PICKER_MIN_BOX_SIZE = 1.0
# Box edge (Å) the picker's viewer draws while the Box size fields are unset
# (the component's own fallback), and what a click or a size step fills in
# then -- so the box that was shown is the box that gets docked.
PICKER_DEFAULT_BOX_SIZE = 20.0
# The CLI proposes a different default box ([25, 30, 35] in its own constant),
# so the two front ends suggest different boxes for the same protein. Make one
# of them the rule once the owner has decided which front end's rule is the
# rule for a command with nothing changed.

PREP_SERVICES = ["get_input_files", "prepare_protein"]


def drawable_box_size(state) -> Optional[list[float]]:
    """The Docking Box size if the picker's viewer can draw it -- all three
    fields parse and are positive -- else None. With None the viewer shows
    a ``PICKER_DEFAULT_BOX_SIZE`` placeholder, and a click or − / + writes
    that placeholder into the fields first, so the box shown is the box
    docked."""
    _, box_size = read_box_fields(state)
    return box_size if box_size is not None and min(box_size) > 0 else None


def viewer_box_size(state) -> list[float]:
    """The box size the picker's viewer draws: :func:`drawable_box_size`,
    or the ``PICKER_DEFAULT_BOX_SIZE`` placeholder."""
    return drawable_box_size(state) or [PICKER_DEFAULT_BOX_SIZE] * 3


def apply_viewer_click(state, center: list) -> None:
    """Write a center clicked in the box picker's viewer into the Docking
    Box fields -- the picker keeps no box of its own, so "Run Docking" and
    the viewer both read these. If the viewer was showing its placeholder
    (``drawable_box_size()`` is None), fill that in, so the box picked is
    the box docked.
    """
    for key, value in zip(BOX_FORM_KEYS[:3], center):
        state.form[key] = f"{value:.3f}"
    if drawable_box_size(state) is None:
        for key in BOX_FORM_KEYS[3:]:
            state.form[key] = f"{PICKER_DEFAULT_BOX_SIZE:.3f}"


def step_box_size(state, axis: int, delta: float) -> None:
    """The picker's − / + buttons: change one Box size field by *delta* Å,
    never below ``PICKER_MIN_BOX_SIZE``. While the viewer shows its
    placeholder (``drawable_box_size()`` is None) the step starts from
    that placeholder and writes all three fields -- stepping one axis alone
    would leave a size the viewer still can't draw, so the button would
    seem to do nothing.
    """
    size = drawable_box_size(state)
    axes = (axis,) if size else range(3)
    size = size or [PICKER_DEFAULT_BOX_SIZE] * 3
    size[axis] = max(PICKER_MIN_BOX_SIZE, size[axis] + delta)
    for a in axes:
        state.form[BOX_FORM_KEYS[3 + a]] = f"{size[a]:.3f}"


def start_box_picker_prep(state, output_base: Path, bridge_factory: Callable) -> tuple[bool, Optional[str], str]:
    """Validate params and start the background get_input_files +
    prepare_protein job that fetches/prepares a receptor for box picking.

    Returns ``(started, message, severity)``. On success ``started`` is
    True and ``message`` is None. On failure ``started`` is False and
    ``message``/``severity`` ("error" or "warning") describe why, for the
    caller to surface however fits its UI (an inline error/warning for the
    button, a chat reply for the geometry auto-fetch).

    Prep needs only a protein source: it reads the form without syncing it
    (a Docking Box or Exhaustiveness field being edited does not refuse
    it; the pH field is used when it is a number), and validates with a
    parser of its own, so the client's parser keeps the docking Workflow a
    chat follow-up merges onto (and still reports a missing Docking Box).
    """
    try:
        params = run_parameters(state, run_source(state))
        ph = form_ph(state)
        if ph is not None:
            params["ph"] = ph
        validated = WorkflowParser().validate_workflow({"services": list(PREP_SERVICES), "parameters": params})
    except ValueError as exc:
        return False, f"Validation error: {exc}", "error"

    missing = validated.get("missing_required", [])
    if missing:
        return False, f"Provide a protein source first — missing: {', '.join(missing)}", "warning"

    try:
        bridge = bridge_factory()
    except ConfigError as exc:
        # The tool services cannot be reached (MCP_SHARED_SECRET unset, say): refused before
        # the old picker state goes.
        return False, f"Cannot start: {exc}", "error"
    job_id = generate_job_id()
    try:
        bridge.start_workflow(validated, job_id, str(output_base), services=list(PREP_SERVICES))
    except (RuntimeError, OSError):
        # A failed thread start or I/O, as a run's own start handles it
        # (run_control._start): the picker keeps what it had, since nothing
        # new is on its way.
        logger.exception("could not start the receptor prep of %s", job_id)
        return False, "Could not start preparing the receptor — see the log.", "error"
    clear_box_picker_state(state)
    state.box_picker_bridge = bridge
    return True, None, ""


def find_receptor_pdb(state, output_base: Path) -> Optional[Path]:
    """Find the prepared receptor PDB to compute protein geometry from.

    Prefers the box picker's already-loaded receptor (freshest, if the user
    used that control), else falls back to the active session's last
    completed ``prepare_protein`` result -- the same two sources the box
    picker and results viewer already read from. Returns ``None`` if
    neither is available or the file is no longer on disk.
    """
    protein_id, protein_file = protein_source(state)
    raw_path = state.box_picker_receptor_pdb
    if raw_path and not receptor_is_of(
        {"id": state.box_picker_receptor_protein}, protein_id, protein_file
    ):
        # Loaded for the protein before the form's: reading it would compute
        # the box from the wrong protein.
        raw_path = None
    if not raw_path:
        raw_path = resolve_prepared_protein_pdb_path(
            state.interactive_session.last_results,
            protein_id=protein_id,
            protein_file=protein_file,
        )

    if not raw_path:
        return None
    resolved = from_container_path(raw_path, output_base)
    return resolved if resolved is not None and resolved.exists() else None


def set_protein_geometry(state, target: str, center: list[float], box_size: list[float]) -> None:
    """Apply a :func:`read_protein_geometry` result to the Docking Box
    fields (which the box picker's viewer draws) and report it in chat."""
    if target == "center":
        apply_parsed_params(state, {"center": center})
        message = f"Protein center set to ({center[0]}, {center[1]}, {center[2]})."
    else:
        apply_parsed_params(state, {"box_size": box_size})
        message = (
            f"Box size set to ({box_size[0]}, {box_size[1]}, {box_size[2]}) "
            "to cover the whole protein (+10% margin)."
        )
    reply(state, message)


#: Why a receptor path from a result is not read.
RECEPTOR_OUTSIDE = "the prepared receptor lies outside the output folder"


def geometry_failed(state, exc: Exception) -> None:
    reply(state, f"Could not compute protein geometry: {plain_text(str(exc))}")


def apply_protein_geometry(state, receptor_path: Path, target: str) -> None:
    """Compute center/box_size from *receptor_path*'s bounding box, apply it
    to the Docking Box fields, and report the result in chat -- all at once
    (the GUI passes its own *apply_geometry*, which reads off the event
    loop).

    The default *apply_geometry* of the immediate path
    (:func:`ui.core.chat.protein_geometry_command`, a receptor is already
    prepared) and the deferred one (:func:`process_box_picker_bridge`, once
    a just-started fetch/prepare job finishes).
    """
    try:
        center, box_size = read_protein_geometry(receptor_path)
    except (OSError, ValueError) as exc:
        geometry_failed(state, exc)
        return
    set_protein_geometry(state, target, center, box_size)


# How a caller applies protein geometry: (state, receptor_path, target).
ApplyGeometry = Callable[[object, Path, str], None]


def process_box_picker_bridge(
    state, output_base: Path, *, apply_geometry: ApplyGeometry = apply_protein_geometry
) -> bool:
    """Handle a finished "Load receptor for box picking" job: record the
    receptor, apply a geometry chat command that was waiting for it, and
    clear the bridge. Called on every page update / poll tick, like
    ``run_control.process_docking_bridge``; returns whether it handled a
    finished job (the state changed)."""
    bridge = state.box_picker_bridge
    if not bridge or bridge.is_running():
        return False

    error = bridge.get_error()
    result = bridge.get_result()
    # A geometry chat command ("use protein center...") may have started
    # this very job (no receptor was loaded yet), and more may have queued
    # while it ran -- pop them now so each is resolved (or reported as
    # failed) exactly once, however this job turns out.
    pending_targets = state.pending_geometry_targets or ()
    state.pending_geometry_targets = None
    panel_error = None  # shown in the picker section
    failure = None  # chat reply for a pending geometry command
    if error:
        panel_error = f"Could not prepare receptor: {error}"
        failure = f"Could not fetch the protein: {plain_text(str(error))}"
    elif result and result.get("status") == "completed":
        pdb_path = resolve_prepared_protein_pdb_path(result)
        if pdb_path:
            state.box_picker_receptor_pdb = pdb_path
            entry = result.get("results", {}).get("prepare_protein", {}).get("prepared_proteins", [{}])[0]
            state.box_picker_receptor_protein = entry.get("id") or entry.get("input_path")
            local_path = from_container_path(pdb_path, output_base)
            for target in pending_targets:
                if local_path is None:
                    geometry_failed(state, ValueError(RECEPTOR_OUTSIDE))
                else:
                    apply_geometry(state, local_path, target)
        else:
            panel_error = "Receptor was prepared but no PDB path was returned."
            failure = "Receptor was prepared but no PDB path was returned -- could not set this."
    elif result and result.get("status") == "failed":
        failure_detail = "; ".join(result.get("errors", [])) or "unknown error"
        panel_error = "Could not prepare receptor: " + failure_detail
        failure = f"Could not fetch the protein: {plain_text(failure_detail)}"
    elif result and result.get("status") == "cancelled":
        panel_error = "Receptor preparation was stopped."
        failure = "Receptor preparation was stopped -- could not set this."
    elif result is None:
        panel_error = "Receptor preparation ended without a result."
        failure = "Receptor preparation ended without a result -- could not set this."
    else:
        status = result.get("status")
        panel_error = f"Receptor preparation ended with status {status!r}."
        failure = f"Receptor preparation ended with status {status!r} -- could not set this."
    if panel_error:
        state.box_picker_error = panel_error
    if pending_targets and failure:
        reply(state, failure)
    state.box_picker_bridge = None
    return True
