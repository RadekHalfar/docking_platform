"""The parameter form <-> workflow parameters.

``state.form`` holds
the form's field values under the ``param_*`` keys of
:func:`ui.core.state.form_defaults` (plus ``input_mode``); ``state.params``
holds the workflow parameters, including what the form doesn't show
(upload paths, chat-parsed values). The GUI keeps its widgets in step with
``state.form``.
"""
from __future__ import annotations

import math
from dataclasses import fields
from pathlib import Path
from typing import Mapping, Optional

from common.docking_algorithm import (
    DEFAULT_DOCKING_ALGORITHM,
    cpus_per_ligand,
    docking_algorithm_label,
    normalize_docking_algorithm,
)
from common.docking_bounds import load_bounds
from common.utils import whole_number
from services.llm_orchestrator.interactive_session import InteractiveSession
from services.llm_orchestrator.run_sources import CONTRADICTS, SOURCE_KEYS, SourceError, resolve_sources
from ui.core.state import DEFAULT_INPUT_MODE, GREETING_MESSAGE, INPUT_MODE_LABELS, INPUT_MODES, GuiSession, reply
from ui.job_history import code_span, plain_text
from ui.worker_cap import default_worker_count, max_workers_for

BOX_FORM_KEYS = (
    "param_center_x", "param_center_y", "param_center_z",
    "param_box_x", "param_box_y", "param_box_z",
)

# The label each checked form field shows, which a FormError names.
FIELD_LABELS = {
    "param_center_x": "Center X", "param_center_y": "Center Y", "param_center_z": "Center Z",
    "param_box_x": "Box X", "param_box_y": "Box Y", "param_box_z": "Box Z",
    "param_ph": "pH", "param_exhaustiveness": "Exhaustiveness",
}


# The source keys each input mode uses -- only what the mode shows, so the
# form never docks a source the user cannot see. protein_id and ligand_ids
# come from the form's ID fields, the others from state.params (uploads, or
# a chat-given ligand folder).
MODE_SOURCES: Mapping[str, frozenset] = {
    "rcsb": frozenset({"protein_id", "ligand_ids"}),
    "local_files": frozenset({"protein_file", "ligand_files"}),
    "folder": frozenset({"protein_id", "ligand_files", "ligand_folder"}),
    "mixed": frozenset({"protein_id", "protein_file", "ligand_ids", "ligand_files"}),
}


class FormError(ValueError):
    """A form field that cannot become a Parameter: *field* is its label
    ("Center Y", "pH", ...), and the message starts with it."""

    def __init__(self, field: str, problem: str) -> None:
        super().__init__(f"{field}: {problem}")
        self.field = field


def selected_docking_algorithm(state) -> str:
    """The algorithm the form's selector has chosen."""
    return state.form.get("param_docking_algorithm", DEFAULT_DOCKING_ALGORITHM)


def form_cpu(state) -> int:
    """The "CPUs per ligand" field as a whole number >= 1 (1 if unset).

    The form holds an int (the field's own values, and what
    :func:`apply_parsed_params` writes); the parse is a guard, so an
    unparsable value can't raise on every redraw.
    """
    return whole_number(state.form.get("param_cpu")) or 1


def effective_cpu(state) -> int:
    """CPUs per ligand the form docks with: :func:`form_cpu` in Vina mode,
    always 1 for Moldina (PSO), which ignores --cpu (:func:`cpus_per_ligand`,
    the same rule as the server's worker clamp). Sending 1 for PSO also
    keeps a cpu left over from Vina mode out of parameters.txt.
    """
    return cpus_per_ligand(selected_docking_algorithm(state), form_cpu(state))


def max_workers(state) -> int:
    """The "Max parallel workers" field's upper bound: the docking
    service's CPU quota // CPUs per ligand. A field value above it (e.g.
    after raising CPUs per ligand) is clamped to it here, as the server
    would clamp it anyway."""
    upper = max_workers_for(state.worker_cap, effective_cpu(state))
    if (whole_number(state.form.get("param_max_workers")) or 1) > upper:
        state.form["param_max_workers"] = upper
    return upper


def reset_workers_to_algorithm_default(state) -> None:
    """Set "Max parallel workers" to the selected algorithm's benchmarked
    best at the current CPUs per ligand. Called whenever the algorithm is
    switched (the selector's change handler, a chat command), never on a
    session load, whose saved worker count wins."""
    state.form["param_max_workers"] = default_worker_count(
        state.worker_cap, selected_docking_algorithm(state), effective_cpu(state)
    )


def set_docking_algorithm(state, algorithm: str) -> None:
    """Select *algorithm* in the form, resetting the worker count to its
    benchmarked best if that is a real switch."""
    if state.form.get("param_docking_algorithm") == algorithm:
        return
    state.form["param_docking_algorithm"] = algorithm
    reset_workers_to_algorithm_default(state)


def apply_parsed_params(state, parsed_params: dict) -> None:
    """Sync LLM-extracted parameters into both ``state.params`` and the form.

    Writes every key it is given, so a chat caller passes only the keys the
    message named: a validator default would overwrite the user's own edit.
    """
    params = state.params
    for k, v in parsed_params.items():
        if v is not None:
            params[k] = v

    form = state.form
    if parsed_params.get("protein_id"):
        form["param_protein_id"] = parsed_params["protein_id"]

    if isinstance(parsed_params.get("ligand_ids"), list):
        form["param_ligand_ids_text"] = ", ".join(parsed_params["ligand_ids"])

    if parsed_params.get("ligand_folder"):
        form["param_ligand_folder_path"] = parsed_params["ligand_folder"]

    center = parsed_params.get("center")
    if isinstance(center, list) and len(center) == 3:
        form["param_center_x"] = str(center[0])
        form["param_center_y"] = str(center[1])
        form["param_center_z"] = str(center[2])

    box = parsed_params.get("box_size")
    if isinstance(box, list) and len(box) == 3:
        form["param_box_x"] = str(box[0])
        form["param_box_y"] = str(box[1])
        form["param_box_z"] = str(box[2])

    if parsed_params.get("ph") is not None:
        form["param_ph"] = str(parsed_params["ph"])

    if parsed_params.get("exhaustiveness") is not None:
        form["param_exhaustiveness"] = str(parsed_params["exhaustiveness"])

    cpu = whole_number(parsed_params.get("cpu"))
    if cpu is not None:
        form["param_cpu"] = cpu

    if isinstance(parsed_params.get("co_dock"), bool):
        form["param_co_dock"] = parsed_params["co_dock"]

    # The chat callers pass only what the message named, never the
    # validator's defaults, so this moves the selector only on an explicit
    # choice. An unrecognised name is not applied: the
    # selector has no option to show it.
    algorithm = normalize_docking_algorithm(parsed_params.get("docking_algorithm"))
    if algorithm is not None:
        set_docking_algorithm(state, algorithm)


def load_session_params(state, loaded_params: dict) -> None:
    """Replace current params with a loaded session's (or restored
    revision's) checkpointed parameters, syncing both ``state.params`` and
    the form.

    The form is reset to its defaults first: apply_parsed_params() only
    writes keys present in *loaded_params*, so without the reset e.g. a
    stale param_protein_id would survive loading a protein_file revision.
    param_job_name is kept -- it only names the *next* new session.
    parallel/max_workers are applied here rather than in
    apply_parsed_params(), whose chat-parse callers carry the validator's
    default ``parallel: False`` and would reset the checkbox every message.
    A session without docking_algorithm (saved by an older version) reads as
    the default, Moldina; switching to its algorithm here doesn't reset the
    worker count -- the saved max_workers (or, without one, the default
    for that algorithm) applies.
    """
    for key, default in state.form_defaults.items():
        if key != "param_job_name":
            state.form[key] = default
    state.params = {}
    apply_parsed_params(state, loaded_params)
    if loaded_params.get("parallel") is not None:
        state.form["param_parallel"] = bool(loaded_params["parallel"])
    state.form["param_co_dock"] = loaded_params.get("co_dock") is True
    if loaded_params.get("max_workers") is not None:
        # Clamped to the field's own bounds (a checkpoint may come from a
        # machine with more cores than this one, or ran more CPUs per ligand).
        state.form["param_max_workers"] = min(
            whole_number(loaded_params["max_workers"]) or 1,
            max_workers_for(state.worker_cap, effective_cpu(state)),
        )


def _finite(value: float) -> float:
    """*value*, or ValueError when it is nan or an infinity: those reach the
    Revision and the saved bundle as JSON no other reader accepts
    (``{"ph": NaN}``), and a box of them has no geometry."""
    if not math.isfinite(value):
        raise ValueError("not a finite number")
    return value


def _box_group(state, keys: tuple) -> Optional[list[float]]:
    """One Docking Box group (Center or Box size) as three numbers, None
    when all three fields are empty; raises FormError naming the first
    field that is empty or not a number while the others are set."""
    texts = [str(state.form.get(k) or "").strip() for k in keys]
    if not any(texts):
        return None
    values = []
    for key, text in zip(keys, texts, strict=True):
        if not text:
            raise FormError(FIELD_LABELS[key], "empty while the other fields of its group are set.")
        try:
            values.append(_finite(float(text)))
        except ValueError:
            raise FormError(FIELD_LABELS[key], f"{text!r} is not a number.") from None
    return values


def _number_field(state, key: str, cast):
    text = str(state.form.get(key) or "").strip()
    if not text:
        raise FormError(FIELD_LABELS[key], "enter a value.")
    try:
        return _finite(cast(text)) if cast is float else cast(text)
    except (ValueError, OverflowError):
        kind = "a whole number" if cast is int else "a number"
        raise FormError(FIELD_LABELS[key], f"{text!r} is not {kind}.") from None


def _bounded_number_field(state, key: str, parameter: str, cast):
    """:func:`_number_field`, refused when it is outside *parameter*'s bounds
    (``common/docking_bounds.json``), with a FormError naming both bounds."""
    value = _number_field(state, key, cast)
    issue = load_bounds().issue(parameter, value)
    if issue is not None:
        raise FormError(FIELD_LABELS[key], f"{issue}.")
    return value


def read_box_fields(state) -> tuple[Optional[list[float]], Optional[list[float]]]:
    """``(center, box_size)`` from the Docking Box fields; each is None
    unless all three of its fields parse as numbers."""
    def triple(keys: tuple) -> Optional[list[float]]:
        try:
            return [_finite(float(state.form.get(k, ""))) for k in keys]
        except (ValueError, TypeError):
            return None

    return triple(BOX_FORM_KEYS[:3]), triple(BOX_FORM_KEYS[3:])


def _id_list(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def _source_value(state, key: str):
    """*key*'s value as the form gives it (None when not set): the ID fields
    for protein_id / ligand_ids, state.params for the others."""
    if key == "protein_id":
        return str(state.form.get("param_protein_id") or "").strip() or None
    if key == "ligand_ids":
        return _id_list(str(state.form.get("param_ligand_ids_text") or "")) or None
    return state.params.get(key) or None


# What the form calls a contradiction's two sides.
_FORM_CONTRADICTIONS = {
    "Protein": "both a Protein ID and a protein upload",
    "Ligands": "both a ligand folder and ligand files",
}


def _contradicts(error: SourceError) -> bool:
    """Whether *error* is about sources that exclude each other (a pair
    :data:`CONTRADICTS` lists), not one ligand given twice or a ligand folder
    to be co-docked, which are for the user to correct in the form."""
    first, *others = error.keys
    return bool(others) and all(other in CONTRADICTS.get(first, ()) for other in others)


def _mode_source(state) -> dict:
    """The set source keys of the current input mode, unchecked."""
    mode = state.form.get("input_mode") or DEFAULT_INPUT_MODE
    return {
        key: value for key in SOURCE_KEYS
        if key in MODE_SOURCES.get(mode, ()) and (value := _source_value(state, key)) is not None
    }


def protein_source(state) -> tuple[Optional[str], Optional[str]]:
    """``(protein_id, protein_file)`` of the current input mode, unchecked --
    which protein the form is about, for a reader that must not act on
    another protein's file (``ui.core.box_picker.find_receptor_pdb``)."""
    source = _mode_source(state)
    return source.get("protein_id"), source.get("protein_file")


def run_source(state) -> dict:
    """The source Parameters a run uses: the set keys of the current input
    mode (:data:`MODE_SOURCES`), and nothing a hidden mode left behind.

    Raises FormError when :func:`resolve_sources` refuses them: Mixed with
    both a Protein ID and a protein upload, a ligand folder with ligand
    files, one ligand ID twice without co-dock, or a ligand folder with it."""
    source = _mode_source(state)
    try:
        resolve_sources({**source, "co_dock": state.form.get("param_co_dock") is True})
    except SourceError as exc:
        if _contradicts(exc):
            raise FormError(exc.field, f"{_FORM_CONTRADICTIONS[exc.field]} are set — clear one.") from exc
        raise FormError(exc.field, exc.problem) from exc
    return source


def mode_for_source(params: Mapping) -> Optional[str]:
    """The first input mode (in :data:`~ui.core.state.INPUT_MODES` order)
    that uses every set source key in *params*, or None when none can show
    them: no source at all, or a contradiction (a Protein ID with a protein
    file, a ligand folder with ligand files or IDs). A ligand given twice is
    shown, for the user to correct."""
    keys = {k for k in SOURCE_KEYS if params.get(k)}
    if not keys:
        return None
    try:
        resolve_sources(params)
    except SourceError as exc:
        if _contradicts(exc):
            return None
    for mode in INPUT_MODES:
        if keys <= MODE_SOURCES[mode]:
            return mode
    return None


def _clear_source(state, key: str) -> None:
    """Unset source *key*, in the form's ID field too."""
    state.params.pop(key, None)
    if key == "protein_id":
        state.form["param_protein_id"] = ""
    elif key == "ligand_ids":
        state.form["param_ligand_ids_text"] = ""


def follow_named_source(state, named) -> Optional[str]:
    """After a chat parse applied *named* parameters: drop the sources they
    contradict (a named Protein ID replaces a protein upload, a ligand folder
    replaces ligand files and IDs, and the other way round) and, if a
    named source is one the input mode does not use, switch to the mode
    that uses everything now in play. Returns the reply line saying so, or
    None when the mode stays."""
    named_sources = [k for k in SOURCE_KEYS if k in named and _source_value(state, k) is not None]
    for key in named_sources:
        for replaced in CONTRADICTS[key]:
            _clear_source(state, replaced)
    mode = state.form.get("input_mode") or DEFAULT_INPUT_MODE
    if all(k in MODE_SOURCES.get(mode, ()) for k in named_sources):
        return None
    in_use = {
        k: value for k in set(MODE_SOURCES.get(mode, ())) | set(named_sources)
        if (value := _source_value(state, k)) is not None
    }
    new_mode = mode_for_source(in_use)
    if new_mode is None or new_mode == mode:
        return None
    state.form["input_mode"] = new_mode
    return f"Switched the input to **{INPUT_MODE_LABELS[new_mode]}** to use what you named."


def form_ph(state) -> Optional[float]:
    """The pH field as a number, or None while it is empty or not a number."""
    try:
        return _finite(float(str(state.form.get("param_ph") or "").strip()))
    except ValueError:
        return None


def collect_form_params(state) -> dict:
    """Read the form and return a params dict for validation/execution.

    Raises FormError for a partly filled or unparsable Docking Box group, or
    an empty or unparsable pH / Exhaustiveness field; an all-empty group is
    simply absent."""
    form = state.form
    params: dict = run_source(state)
    # A group whose three fields are all empty is left out (the caller
    # removes it from the Parameters); anything else unusable is refused.
    center = _box_group(state, BOX_FORM_KEYS[:3])
    if center is not None:
        params["center"] = center
    box_size = _box_group(state, BOX_FORM_KEYS[3:])
    if box_size is not None:
        params["box_size"] = box_size

    # Both fields are checked against the bounds the dock applies
    # (common/docking_bounds.json), so a run is never saved under a number the dock
    # silently clamped away.
    params["ph"] = _bounded_number_field(state, "param_ph", "ph", float)
    params["exhaustiveness"] = _bounded_number_field(state, "param_exhaustiveness",
                                                     "exhaustiveness", int)
    params["docking_algorithm"] = selected_docking_algorithm(state)
    params["cpu"] = effective_cpu(state)

    params["parallel"] = bool(form.get("param_parallel", False))
    params["max_workers"] = whole_number(form.get("param_max_workers")) or 1
    params["co_dock"] = form.get("param_co_dock") is True

    return params


def run_parameters(state, source: dict) -> dict:
    """``state.params`` with *source* as its only source keys: the
    uploads a hidden mode keeps stay in state.params, out of the run."""
    params = {k: v for k, v in state.params.items() if k not in SOURCE_KEYS}
    params.update(source)
    return params


def sync_form_into_params(state) -> dict:
    """Fold the form into ``state.params`` (which also holds upload paths
    and chat-parsed values the form doesn't) and return the run's
    Parameters: a copy carrying only the current mode's source
    (:func:`run_source`). Uploads stay in ``state.params`` across a mode
    switch, so switching back finds them.

    A Docking Box group whose fields are all empty is removed, so a cleared
    box never keeps its previous value. Raises FormError (see
    :func:`collect_form_params`) before ``state.params`` is changed."""
    collected = collect_form_params(state)
    for key in ("center", "box_size"):
        if key not in collected:
            state.params.pop(key, None)
    source = {k: collected.pop(k) for k in SOURCE_KEYS if k in collected}
    # A clear co-dock box is the default: the run's Parameters leave it out.
    if not collected.pop("co_dock", False):
        state.params.pop("co_dock", None)
    else:
        state.params["co_dock"] = True
    state.params.update(collected)
    # The ID fields' values stay in the Parameters too; the run takes only
    # *source*.
    for key in ("protein_id", "ligand_ids"):
        if key in source:
            state.params[key] = source[key]
    return run_parameters(state, source)


def clear_box_picker_state(state) -> None:
    """Discard the box picker's loaded receptor and its pending state.

    Used whenever that state might no longer correspond to the protein
    actually in play: starting a fresh box-picker load, the user
    discarding it explicitly, and detaching from or starting a new docking session,
    where a previously-loaded receptor could otherwise be silently reused
    for the wrong protein by a geometry chat command
    ("set up box center as protein center" / "look across all protein",
    via ``ui.core.box_picker.find_receptor_pdb()``). Also drops a pending
    geometry command awaiting a fetch/prepare job started on its behalf
    (``ui.core.chat.protein_geometry_command()``), for the same reason --
    it shouldn't fire against a different job.
    """
    state.box_picker_receptor_pdb = None
    state.box_picker_receptor_protein = None
    state.pending_geometry_targets = None
    state.box_picker_error = None


def detach_run(state) -> None:
    """Drop the current session's run: its bridge, its log and a staged
    redock. Shared by New Session and a Load, which each switch the active
    session."""
    state.bridge = None
    state.run_log = []
    state.pending_rerun = None


def start_new_session(state) -> None:
    """Detach from the current job/session while keeping the form and LLM
    settings untouched.

    Clears the job, bridge, interactive session and chat, so the next
    "Run Docking" starts a brand-new job_dir/revision history without
    losing whatever the user has already typed into the form. Used by the
    "New Session" button and by deleting the session currently active/in
    view.
    """
    state.interactive_session = InteractiveSession()
    state.job_id = None
    state.job_name = ""
    state.viewed_job_id = None
    detach_run(state)
    state.job_done = False
    state.messages = [dict(GREETING_MESSAGE)]
    clear_box_picker_state(state)


def reset_session(state) -> None:
    """"Reset": everything back to a fresh session's values -- job, chat,
    parameters and the whole form -- except the LLM settings and client.

    The state object itself is kept (a GUI's views hold it); every field
    is replaced by a fresh :class:`GuiSession`'s. The caller must make sure
    no bridge is running (``run_control.active_bridge_job_id``)."""
    fresh = GuiSession(worker_cap=state.worker_cap, settings=state.settings, llm_client=state.llm_client)
    for f in fields(GuiSession):
        setattr(state, f.name, getattr(fresh, f.name))


def commit_protein_id(state) -> None:
    """The Protein ID field was committed (Enter / leaving the field): take
    it into ``state.params`` and confirm in chat, if it changed."""
    pid = str(state.form.get("param_protein_id", "")).strip()
    if pid and pid != state.params.get("protein_id", ""):
        state.params["protein_id"] = pid
        reply(state, f"Updated protein ID: **{plain_text(pid)}**")


def commit_ligand_ids(state) -> None:
    """The Ligand IDs field was committed: take the comma-separated IDs
    into ``state.params`` and confirm in chat, if they changed."""
    text = str(state.form.get("param_ligand_ids_text", "")).strip()
    ids = [l.strip() for l in text.split(",") if l.strip()]
    if ids and ids != state.params.get("ligand_ids"):
        state.params["ligand_ids"] = ids
        reply(state, f"Updated ligands: **{', '.join(map(plain_text, ids))}**")


def params_summary(state) -> Optional[str]:
    """The "Current parameters" summary as markdown, or None while there
    is nothing to show (no parameters and empty Docking Box fields).

    Protein and Ligands are what a run would dock: :func:`run_source`, the
    current mode's source; what it refuses shows as a warning instead.

    The docking box and algorithm come from the form, not from
    ``params["center"]`` / ``params["box_size"]``: the form is what
    :func:`collect_form_params` docks with, and every writer updates it
    (typing, a box-picker click or size step, a chat parse, a geometry
    command), whereas the params lists only change on a chat parse or a
    run -- preferring them left the summary stale after a visual pick.
    """
    form = state.form
    source = _mode_source(state)
    warnings = {}
    try:
        resolve_sources(source)
    except SourceError as exc:
        # The problem text names the IDs it refuses, which an LLM may have
        # extracted: the summary is markdown, so it goes in as text.
        warnings[exc.field] = (
            f"⚠️ {_FORM_CONTRADICTIONS[exc.field]} — clear one" if _contradicts(exc)
            else f"⚠️ {plain_text(exc.problem)}"
        )
    if not state.params and not source and not any(
        str(form.get(k, "")).strip() for k in BOX_FORM_KEYS
    ):
        return None

    if "Protein" in warnings:
        protein = warnings["Protein"]
    elif source.get("protein_id"):
        protein = plain_text(str(source["protein_id"]))
    elif source.get("protein_file"):
        protein = plain_text(Path(source["protein_file"]).name)
    else:
        protein = "—"

    if "Ligands" in warnings:
        ligands = warnings["Ligands"]
    elif source.get("ligand_folder"):
        ligands = f"every file in folder {code_span(str(source['ligand_folder']))}"
    else:
        # Revisit (docs/plan.md, Future Work "The parameters summary lists every ligand file"): about
        # 30 KB of markdown per Docking Box keystroke with 1000 files. Trigger: typing
        # lags after a large Batch Processing drop (fix: the first few and "(+N more)").
        names = list(source.get("ligand_ids") or []) + [Path(p).name for p in source.get("ligand_files") or []]
        ligands = ", ".join(plain_text(str(name)) for name in names) or "—"

    def coord(keys: tuple) -> str:
        parts = [str(form.get(k, "")).strip() for k in keys]
        return " / ".join(p if p else "—" for p in parts)

    return (
        f"**Protein:** {protein}  \n"
        f"**Ligands:** {ligands}  \n"
        f"**Center:** {coord(BOX_FORM_KEYS[:3])}  \n"
        f"**Box:** {coord(BOX_FORM_KEYS[3:])}  \n"
        f"**Algorithm:** {docking_algorithm_label(selected_docking_algorithm(state))}"
    )
