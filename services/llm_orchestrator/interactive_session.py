"""The Session module: every rule of a Session, for both front ends.

The CLI (``nlp_orchestrator.py``) and the GUI (``ui/core``) ask the user,
word the answers and start the runs; what may run, what is pending, what may
be saved and what is written into the Job folder is decided here. Nothing in
this module prints or asks.
"""
from __future__ import annotations

import logging
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import AbstractSet, Any, Dict, List, Mapping, Optional, Set, cast

from common.docking_bounds import APPLIED_PARAMS
from common.docking_stop import read_current_run, run_id_of
from common.file_io import JsonFileError, atomic_write_json, load_json_dict, retry_while_busy
from common.job_log import append_job_log
from common.param_diff import changed_parameter_keys
from common.docking_box import box_size_issue, center_issue
from common.utils import ensure_shared_directory, generate_job_id, is_finite_number, sanitize_filename
from .job_cleanup import discard_unstarted_job
from .job_comparator import preparation_of_job
from .rerun_planner import compute_rerun_steps, missing_required_params
from .run_sources import replace_sources, resolve_sources
from .workflow_parser import LOCAL_FILE_EXTENSIONS, WorkflowParser, validate_local_file, validate_local_folder
from .workflow_definition import (
    STEP_LABELS,
    WORKFLOW_STEPS,
    get_ligand_display_names,
    get_protein_display_name,
    with_default_parameters,
)
from .workflow_results import read_results
from .workflow_state_manager import RunStatus, WorkflowStateManager

logger = logging.getLogger(__name__)


def compute_changed_params(old: Optional[Dict[str, Any]], new: Dict[str, Any]) -> Set[str]:
    """Return the set of parameter keys that changed between two snapshots.

    Both sides get the defaults filled in (:func:`with_default_parameters`),
    so a key one side lacks -- a form without energy_range, a checkpoint
    from before docking_algorithm existed -- isn't a change. With no prior
    parameters (*old* is None) every key in *new* still counts as changed.
    """
    if old is None:
        return set(changed_parameter_keys(None, new))
    return set(changed_parameter_keys(with_default_parameters(old), with_default_parameters(new)))


def receptor_is_of(entry: Dict[str, Any], protein_id: Optional[str], protein_file: Optional[str]) -> bool:
    """Whether a ``prepared_proteins`` entry was prepared from this protein
    source. The preparer records the source it read as ``id`` (the file's
    stem) and ``input_path``; a local file keeps its name when it is copied
    into the job folder, so both sources are matched by name."""
    wanted = protein_id or (Path(protein_file).name if protein_file else None)
    if not wanted:
        return True
    stem = Path(str(wanted)).stem.casefold()
    names = {
        str(entry[key]).strip() for key in ("id", "input_path") if entry.get(key)
    }
    return any(Path(name).stem.casefold() == stem for name in names)


def resolve_prepared_protein_pdb_path(
    last_results: Optional[Dict[str, Any]],
    *,
    protein_id: Optional[str] = None,
    protein_file: Optional[str] = None,
) -> Optional[str]:
    """Return the prepared receptor PDB path from a workflow results dict.

    With *protein_id* or *protein_file* given, a receptor prepared from
    another protein is refused (None), so a geometry command cannot read
    the previous protein's receptor after the protein changed. A receptor
    whose own source the result does not record is refused too: it cannot
    be shown to be of the protein asked for.

    *last_results* is the ``workflow_results.json``-shaped dict
    (``InteractiveSession.last_results`` / a GUI bridge's ``get_result()``):
    ``{"results": {"prepare_protein": {"prepared_proteins": [...]}}, ...}``.
    Used by both the GUI chat (``ui/core/box_picker.py``) and the CLI's interactive
    session (``nlp_orchestrator.py``) to find the file to read atom
    coordinates from for the "set box center as protein center" / "look
    across all protein" commands -- one definition of "where is the
    prepared protein" instead of two independently-maintained dict-walks.
    Returns ``None`` on any missing/empty step along the way rather than
    raising, since "no protein prepared yet" is an expected, common state.
    """
    if not last_results:
        return None
    prepared = last_results.get("results", {}).get("prepare_protein", {})
    proteins = prepared.get("prepared_proteins") or []
    if not proteins:
        return None
    entry = proteins[0]
    if (protein_id or protein_file) and not receptor_is_of(entry, protein_id, protein_file):
        return None
    return entry.get("pdb_path")


# ---------------------------------------------------------------------------
# Bundle name validation
# ---------------------------------------------------------------------------

SAVED_RESULTS_DIRNAME = "saved_results"
_MAX_BUNDLE_NAME_LEN = 64
_VALID_BUNDLE_NAME_RE = re.compile(rf"^[A-Za-z0-9][A-Za-z0-9._-]{{0,{_MAX_BUNDLE_NAME_LEN - 1}}}$")
_RESERVED_NAMES: frozenset = frozenset(
    {"checkpoints", "latest", "downloads", "local", "prepared", "docking_results", "visualization"}
)


def validate_bundle_name(name: str) -> Optional[str]:
    """Return a human-readable error string if *name* is invalid, else ``None``."""
    if not name or not name.strip():
        return "Bundle name cannot be empty."
    if ".." in name or "/" in name or "\\" in name:
        return "Bundle name must not contain path separators or '..'."
    if not _VALID_BUNDLE_NAME_RE.match(name):
        return (
            "Bundle name must start with a letter or digit and contain only "
            f"letters, digits, '.', '-', '_' (max {_MAX_BUNDLE_NAME_LEN} characters)."
        )
    if name.lower() in _RESERVED_NAMES:
        return f"'{name}' is a reserved directory name. Please choose another name."
    return None


def timestamped_bundle_name(job_dir: Path, name: str) -> str:
    """Return a free ``<name>_HHMMSS`` bundle name for *job_dir*.

    The fallback when *name* already exists (CLI and GUI). *name* is cut
    short so the result still passes :func:`validate_bundle_name`'s length
    limit, and ``_2``, ``_3``, ... is appended while the name is taken (two
    saves within the same second would otherwise collide).
    """
    suffix = datetime.now(timezone.utc).strftime("%H%M%S")
    saved = Path(job_dir) / SAVED_RESULTS_DIRNAME
    counter = 1
    while True:
        tail = f"_{suffix}" if counter == 1 else f"_{suffix}_{counter}"
        candidate = name[: _MAX_BUNDLE_NAME_LEN - len(tail)] + tail
        if not (saved / candidate).exists():
            return candidate
        counter += 1


# ---------------------------------------------------------------------------
# Bundle materialisation
# ---------------------------------------------------------------------------

def save_results_bundle(
    job_dir: Path,
    name: str,
    scope: str,
    revision: int,
    parameters: Dict[str, Any],
    *,
    overwrite: bool = False,
) -> Dict[str, Any]:
    """Copy current docking/visualization artifacts into a named saved-results bundle.

    Args:
        job_dir:    The active job directory (e.g. ``orchestrator_output/job_<id>``).
        name:       User-supplied bundle name (validated before use).
        scope:      One of ``"docking"``, ``"visualization"``, or ``"all"``.
        revision:   Current parameter revision number (captured in metadata).
        parameters: Active workflow parameters snapshot.
        overwrite:  When *True*, replace an existing bundle with the same name
                    (as a whole, not merged into).

    Returns:
        A dict with keys:

        * ``success`` (bool)
        * ``bundle_path`` (str | None)
        * ``artifacts`` (list[str]) — names of sub-directories/files copied
        * ``error`` (str | None) — human-readable reason when ``success`` is
          False; exactly ``"exists"`` when the name is taken and *overwrite*
          is False (:func:`timestamped_bundle_name` gives the fallback name).
          A filesystem error while writing is reported here too, with the
          partial bundle removed.
    """
    job_dir = Path(job_dir)

    err = validate_bundle_name(name)
    if err:
        append_job_log(job_dir, "ERROR", f"save_results_bundle '{name}' rejected: {err}")
        return {"success": False, "bundle_path": None, "artifacts": [], "error": err}

    bundle_dir = job_dir / SAVED_RESULTS_DIRNAME / name

    if bundle_dir.exists() and not overwrite:
        append_job_log(job_dir, "ERROR", f"save_results_bundle '{name}' failed: bundle already exists")
        return {
            "success": False,
            "bundle_path": str(bundle_dir),
            "artifacts": [],
            "error": "exists",
        }

    # The bundle is written next to its final place and only then swapped in,
    # so a failed overwrite (disk full) keeps the old bundle instead of
    # destroying it. Valid bundle names can't
    # start with '.', so these never collide with a real bundle.
    staging_dir = bundle_dir.with_name(f".{name}.partial")
    replaced_dir = bundle_dir.with_name(f".{name}.replaced")
    try:
        for leftover in (staging_dir, replaced_dir):
            shutil.rmtree(leftover, ignore_errors=True)
        # Shared: other uids (the services, a root container) may write
        # into the same session directory.
        ensure_shared_directory(bundle_dir.parent)
        staging_dir.mkdir()
        included = _write_bundle_contents(job_dir, staging_dir, name, scope, revision, parameters)
        # The bundle's own directories too: replacing a bundle deletes its
        # files, which needs write access to every directory in it. Without
        # this, a bundle another uid saved (0o755 copytree dirs) can't be
        # overwritten, and the failed cleanup then blocks every later
        # overwrite of that name.
        for directory in (staging_dir, *(d for d in staging_dir.rglob("*") if d.is_dir())):
            ensure_shared_directory(directory)
        # Overwrite replaces the whole bundle: merging would keep e.g. an
        # older "all" save's visualization/ under metadata that now says
        # scope=docking.
        # Windows refuses a folder rename while another process (an indexer,
        # a virus scanner) holds a handle in it: wait that out.
        if bundle_dir.exists():
            retry_while_busy(lambda: bundle_dir.rename(replaced_dir))
        retry_while_busy(lambda: staging_dir.rename(bundle_dir))
    except OSError as exc:
        # Filesystem boundary (disk full, permissions): report a failed save
        # instead of crashing the caller, leave no half-written bundle
        # behind, and put a replaced bundle back.
        shutil.rmtree(staging_dir, ignore_errors=True)
        error = f"Could not write bundle: {exc}"
        if replaced_dir.exists() and not bundle_dir.exists():
            try:
                replaced_dir.rename(bundle_dir)
            except OSError as restore_exc:
                # The previous bundle is still whole under its hidden name;
                # say where, rather than raising out of the error path.
                logger.warning(
                    "save_results_bundle '%s': could not put the replaced bundle back from %s: %s",
                    name, replaced_dir, restore_exc,
                )
                error += f"; the previous bundle could not be restored and is kept at {replaced_dir}: {restore_exc}"
        append_job_log(job_dir, "ERROR", f"save_results_bundle '{name}' failed: {error}")
        return {"success": False, "bundle_path": None, "artifacts": [], "error": error}
    shutil.rmtree(replaced_dir, ignore_errors=True)

    append_job_log(
        job_dir, "INFO",
        f"save_results_bundle '{name}' saved (scope={scope}, revision={revision}): {', '.join(included) or 'nothing to copy'}",
    )

    return {
        "success": True,
        "bundle_path": str(bundle_dir),
        "artifacts": included,
        "steps_saved": steps_saved(job_dir, scope),
        "error": None,
    }


# Files a dock or pose conversion writes per ligand, as "<ligand_id><suffix>".
_LIGAND_FILE_SUFFIXES = ("_out.pdbqt", "_out.log", "_moldina_output.log")
_POSE_FILE_RE = re.compile(r"^(?P<ligand>.+)_poses\.[A-Za-z0-9]+$")


def _ligands_listed(job_dir: Path, step: str, key: str) -> Optional[Set[str]]:
    """The ligands that list *key* of *step*'s result names in
    ``workflow_results.json``; None when there is no such list."""
    on_disk = read_results(job_dir, strict=False)
    steps = (on_disk.raw if on_disk else {}).get("results")
    result = steps.get(step) if isinstance(steps, dict) else None
    entries = result.get(key) if isinstance(result, dict) else None
    if not isinstance(entries, list):
        return None
    return {e["ligand_id"] for e in entries if isinstance(e, dict) and isinstance(e.get("ligand_id"), str)}


def _applied_parameters(job_dir: Path, parameters: Dict[str, Any]) -> Dict[str, Any]:
    """*parameters* with the search numbers the dock really ran with (its result's ``applied``)
    in place of the ones that were asked for, so a bundle never records a value that was
    clamped away. A run that reported none leaves the Parameters as they are.

    Only the four search numbers are taken, each only as a finite number: the result file sits
    in a Job folder other uids can write, and nothing else in it may rewrite the record."""
    on_disk = read_results(job_dir, strict=False)
    steps = (on_disk.raw if on_disk else {}).get("results")
    dock = steps.get("dock") if isinstance(steps, dict) else None
    applied = dock.get("applied") if isinstance(dock, dict) else None
    if not isinstance(applied, Mapping):
        return parameters
    return {**parameters, **{name: value for name, value in applied.items()
                             if name in APPLIED_PARAMS and is_finite_number(value)}}


def _docked_seed(job_dir: Path) -> Optional[int]:
    """The seed the last run's dock Step reported, or None when it reported none (a run from
    before the seed was recorded).

    Only a whole number above 0 counts, for the reason ``_applied_parameters`` gives: the result
    file sits in a Job folder other uids can write, and a bundle claims no seed rather than one
    nothing docked with."""
    on_disk = read_results(job_dir, strict=False)
    steps = (on_disk.raw if on_disk else {}).get("results")
    dock = steps.get("dock") if isinstance(steps, dict) else None
    seed = dock.get("seed") if isinstance(dock, dict) else None
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 1:
        return None
    return seed


def _docked_ligand_ids(job_dir: Path) -> Optional[Set[str]]:
    """The ligands the last run's dock Step lists in ``workflow_results.json``,
    or None when the file is missing or unreadable (the save gate refuses that
    case, so only a direct call reaches it)."""
    if read_results(job_dir, strict=False) is None:
        return None
    return _ligands_listed(job_dir, "dock", "results") or set()


def _converted_ligand_ids(job_dir: Path, docked: Optional[Set[str]]) -> Optional[Set[str]]:
    """Of the *docked* ligands, those whose Poses the last run converted: a
    conversion that fails leaves an earlier run's files in place."""
    converted = _ligands_listed(job_dir, "visualize", "converted")
    return docked if docked is None or converted is None else docked & converted


def _ligand_of(name: str) -> Optional[str]:
    """The ligand a per-ligand output file belongs to, or None for any other file."""
    for suffix in _LIGAND_FILE_SUFFIXES:
        if name.endswith(suffix) and len(name) > len(suffix):
            return name[: -len(suffix)]
    match = _POSE_FILE_RE.match(name)
    return match.group("ligand") if match else None


def _copy_run_outputs(src: Path, dst: Path, ligands: Optional[Set[str]]) -> bool:
    """Copy *src* into *dst*, leaving out per-ligand files of ligands the last
    run did not produce, and per-run files of runs other than the one
    ``current_docking_run.json`` names: the folder keeps every earlier run's
    output, and a bundle must hold only what its Parameters produced.
    *ligands* None copies all.
    Returns whether anything was copied."""
    if ligands is None:
        shutil.copytree(src, dst)
        return True
    allowed = ligands | {sanitize_filename(lid) for lid in ligands}
    current_run = read_current_run(src)
    kept = [
        p for p in src.iterdir()
        if (_ligand_of(p.name) is None or _ligand_of(p.name) in allowed)
        and (current_run is None or run_id_of(p.name) in (None, current_run))
    ]
    if not kept:
        return False
    dst.mkdir()
    for path in kept:
        if path.is_dir():
            shutil.copytree(path, dst / path.name)
        else:
            shutil.copy2(path, dst / path.name)
    return True


#: The Steps whose results each save scope keeps.
SCOPE_STEPS: Dict[str, frozenset] = {
    "all": frozenset(WORKFLOW_STEPS),
    "docking": frozenset(WORKFLOW_STEPS) - {"visualize"},
    "visualization": frozenset({"visualize"}),
}


def steps_saved(job_dir: Path, scope: str) -> List[str]:
    """The Steps a bundle of *scope* saves, in Workflow order: those whose results the Job's
    ``workflow_results.json`` holds (``services_executed``, merged over its runs) and the scope
    keeps. A Job that never visualized saves no visualization, whatever the scope says."""
    on_disk = read_results(job_dir, strict=False)
    executed = (on_disk.raw if on_disk else {}).get("services_executed")
    ran = set(executed) if isinstance(executed, list) else set()
    return [step for step in WORKFLOW_STEPS if step in ran and step in SCOPE_STEPS.get(scope, frozenset())]


def describe_steps_saved(steps: List[str]) -> str:
    """The line both front ends print after a save: the Steps it saved, by their labels."""
    if not steps:
        return "Steps saved: none (the job has no step results yet)."
    return "Steps saved: " + ", ".join(STEP_LABELS[step] for step in steps) + "."


def _write_bundle_contents(
    job_dir: Path,
    bundle_dir: Path,
    name: str,
    scope: str,
    revision: int,
    parameters: Dict[str, Any],
) -> List[str]:
    """Copy the scoped artifacts plus docking_box.json/metadata.json into the
    (freshly created) *bundle_dir*; return the names of what was included."""
    included: List[str] = []
    include_docking = scope in ("docking", "all")
    include_viz = scope in ("visualization", "all")
    ligands = _docked_ligand_ids(job_dir)

    if include_docking:
        src = job_dir / "docking_results"
        if src.exists() and _copy_run_outputs(src, bundle_dir / "docking_results", ligands):
            included.append("docking_results")
        else:
            logger.debug("save_results_bundle: no docking results found in %s", src)

    if include_viz:
        src = job_dir / "visualization"
        if src.exists() and _copy_run_outputs(
            src, bundle_dir / "visualization", _converted_ligand_ids(job_dir, ligands)
        ):
            included.append("visualization")
        else:
            logger.debug("save_results_bundle: no visualization artifacts found in %s", src)

    # Write docking_box.json from current parameters — always authoritative.
    # This guarantees the bundle reflects the box that was actually used for
    # docking: a docking_box.json in the Job folder (only older Jobs have one)
    # may predate a change of center/box_size.
    _center = parameters.get("center")
    _box_size = parameters.get("box_size")
    if _center and _box_size:
        box_payload: Dict[str, Any] = {
            "job_id": job_dir.name,
            "center": _center,
            "box_size": _box_size,
            "source": "parameters_snapshot",
        }
        # Preserve original source tag if the disk file is present and both
        # center/box_size values match (i.e. nothing was changed manually).
        try:
            _disk = load_json_dict(job_dir / "docking_box.json")
        except JsonFileError as exc:
            # The Parameters hold the box anyway; only the source tag is lost.
            logger.warning("save_results_bundle: ignoring damaged docking_box.json: %s", exc)
            _disk = None
        if _disk and _disk.get("center") == list(_center) and _disk.get("box_size") == list(_box_size):
            box_payload["source"] = _disk.get("source", "parameters_snapshot")
        atomic_write_json(bundle_dir / "docking_box.json", box_payload)
        included.append("docking_box.json")
    else:
        # No box params in current parameters — fall back to copying from disk.
        _disk_box_file = job_dir / "docking_box.json"
        if _disk_box_file.exists():
            shutil.copy2(_disk_box_file, bundle_dir / "docking_box.json")
            included.append("docking_box.json")

    preparation = preparation_of_job(job_dir)
    # The numbers the dock applied, not the ones it was asked for: `exhaustiveness: 1000`
    # cannot be recorded for a dock that ran at 64.
    applied = _applied_parameters(job_dir, parameters)
    metadata: Dict[str, Any] = {
        "name": name,
        "job_id": job_dir.name,
        "source_revision": revision,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "scope": scope,
        "artifacts": included,
        "steps_saved": steps_saved(job_dir, scope),
        "parameters": applied,
        # The search numbers the dock ran with, as its result reported them.
        "applied": {name: value for name, value in applied.items()
                    if name in APPLIED_PARAMS},
        # Which receptor pipeline produced the affinities in this bundle (None for a run
        # that predates versioning), and the full receptor and ligand provenance beside
        # it: the two pipelines are versioned separately, and a reader compares bundles
        # only when both sides match.
        "preparation_version": (preparation or {}).get("version"),
        "preparation": preparation,
    }
    # The seed the dock ran with, so the bundle's poses can be produced again; a bundle of a run
    # that recorded none claims none.
    seed = _docked_seed(job_dir)
    if seed is not None:
        metadata["seed"] = seed
    atomic_write_json(bundle_dir / "metadata.json", metadata)
    return included


class NoParametersError(ValueError):
    """An undo to a Revision that has no Parameters to restore."""


class ParameterRefused(ValueError):
    """A Parameter change the parser's rules refuse, before anything is
    written. *reasons* maps each refused Parameter to why."""

    def __init__(self, reasons: Dict[str, str]):
        self.reasons = dict(reasons)
        super().__init__("; ".join(f"{key}: {why}" for key, why in self.reasons.items()))


#: The Parameters whose own value the parser's rules judge (whether a local
#: file or folder exists is :func:`local_input_problems`' concern), and the
#: words for a value they call invalid when the rule has none of its own.
_JUDGED = ("protein_id", "docking_algorithm", "center", "box_size")
_ISSUE_WORDS = {
    "center": center_issue,
    "box_size": box_size_issue,
}


def refused_parameters(parameters: Dict[str, Any], keys: AbstractSet[str]) -> Dict[str, str]:
    """Why each of *keys* has a value in *parameters* that the parser's rules
    call invalid (a box of zero size, a protein id that is no PDB id), as the
    GUI form refuses it. A missing value is not refused: a Rerun names it."""
    parser = WorkflowParser()
    parser.parsed_workflow = {"services": [], "parameters": parameters}
    reasons: Dict[str, str] = {}
    for key in _JUDGED:
        # A key the change removed (a source it replaced) has no value to judge.
        if key == "protein_id" and parameters.get("protein_file"):
            continue  # the protein comes from its file
        if key in keys and key in parameters and parser.get_parameter_issue(key) == "invalid":
            words = _ISSUE_WORDS.get(key)
            reasons[key] = (words(parameters[key]) if words else None) or f"{parameters[key]!r} is not valid"
    return reasons


@dataclass(frozen=True)
class InputProblem:
    """A local input Parameter that names no usable file or folder."""

    key: str
    path: str
    reason: str


def local_input_problems(parameters: Dict[str, Any]) -> List[InputProblem]:
    """One per ``protein_file``, ``ligand_files`` path and ``ligand_folder``
    in *parameters* that names no usable input (the parser's own rules)."""
    problems: List[InputProblem] = []
    protein_file = parameters.get("protein_file")
    if protein_file is not None and validate_local_file(protein_file, "protein"):
        allowed = "/".join(sorted(LOCAL_FILE_EXTENSIONS["protein"]))
        problems.append(InputProblem("protein_file", str(protein_file), f"not an existing {allowed} file."))
    for path in parameters.get("ligand_files") or []:
        if validate_local_file(path, "ligand"):
            allowed = "/".join(sorted(LOCAL_FILE_EXTENSIONS["ligand"]))
            problems.append(InputProblem("ligand_files", str(path), f"not an existing {allowed} file."))
    folder = parameters.get("ligand_folder")
    if folder is not None and validate_local_folder(folder):
        problems.append(InputProblem("ligand_folder", str(folder), "not an existing folder."))
    return problems


class EmptyPlan(StrEnum):
    """Why a Rerun plan holds no Step. Each front end words every reason."""

    NOTHING_CHANGED = "nothing_changed"
    NO_STEP_AFFECTED = "no_step_affected"


@dataclass(frozen=True)
class RerunPlan:
    """What a Rerun would do: ``steps`` in Workflow order (none: nothing to
    run) and the required Parameters they are ``missing``, as
    :func:`missing_required_params` words them. An empty plan says why
    (``reason``); one with Steps has none."""

    steps: List[str]
    missing: List[str]
    reason: Optional[EmptyPlan] = None


def save_session_results(
    state_manager: WorkflowStateManager, name: str, scope: str, *, overwrite: bool = False, recheck: bool = False
) -> Dict[str, Any]:
    """:func:`save_results_bundle` of that Job with its current Revision and
    latest Parameters. The caller has passed the save gate (:func:`save_block`);
    with *recheck*, what the gate reads from the Job folder is checked again
    here, for a caller that waited for an answer or a worker since, while
    another Session may have changed or run the Job."""
    if recheck and _job_save_block(state_manager) is not None:
        return {
            "success": False,
            "bundle_path": None,
            "artifacts": [],
            "error": "the session's parameters or results changed while the save was waiting; try again.",
        }
    parameters = state_manager.load_latest_parameters()
    if parameters is None:
        # A bundle without its Parameters would label its Poses with nothing.
        return {
            "success": False,
            "bundle_path": None,
            "artifacts": [],
            "error": "the job's current parameters cannot be read; undo to a revision or change a parameter, then run again.",
        }
    return save_results_bundle(
        state_manager.job_dir,
        name,
        scope,
        state_manager.get_current_revision(),
        parameters,
        overwrite=overwrite,
    )


def _pending_by_record(sm: WorkflowStateManager) -> Optional[Set[str]]:
    """What a Session counts as pending, by the run record: the record's
    pending keys less those a run that has not ended took over (it started
    with the key's latest value and was asked for every Step the key
    invalidates). Rerun planning redoes that run's Steps, so the change is
    planned again through them, not as a pending change; the record itself
    keeps the key pending until a run of it ends. None when the record
    cannot say."""
    recorded = sm.recorded_pending_parameters()
    unended = sm.unended_run()
    if not recorded or unended is None or not unended["parameters_revisions"]:
        return recorded
    try:
        started_with = sm.load_checkpoint(unended["parameters_revisions"][-1])["parameters"] or {}
    except (OSError, ValueError) as exc:
        logger.warning("The un-ended run's Revision cannot be read: %s", exc)
        return recorded
    latest = sm.load_latest_parameters() or {}
    completed = [run for run in sm.list_runs() if run["status"] == RunStatus.COMPLETED]
    original = list(completed[-1]["services"]) if completed else list(WORKFLOW_STEPS)
    asked = set(unended["services"])
    return {
        key for key in recorded
        if latest.get(key) != started_with.get(key)
        or not set(compute_rerun_steps({key}, original_services=original)) <= asked
    }


@dataclass
class InteractiveSession:
    """One front end's Session: the active Job and what of it has not run.
    The methods below the first few need an active Job."""

    job_id: Optional[str] = None
    state_manager: Optional[WorkflowStateManager] = None
    last_results: Optional[Dict[str, Any]] = None
    session_active: bool = True
    pending_changed_params: Set[str] = field(default_factory=set)

    def has_active_job(self) -> bool:
        """Return True when a job is currently attached to this session."""
        return bool(self.job_id and self.state_manager)

    def activate(self, job_id: str, state_manager: WorkflowStateManager, last_results: Optional[Dict[str, Any]] = None) -> None:
        """Attach a job/state manager as the active session context.

        Resets ``pending_changed_params``: changes pending against the
        previously attached job say nothing about this one (the GUI reuses
        one session object across sidebar Loads).
        """
        self.job_id = job_id
        self.state_manager = state_manager
        self.last_results = last_results
        self.pending_changed_params = set()

    def clear(self) -> None:
        """Clear active job context."""
        self.job_id = None
        self.state_manager = None
        self.last_results = None
        self.pending_changed_params = set()

    def refresh_pending(self, changed: Optional[Set[str]] = None) -> None:
        """Set ``pending_changed_params`` to what the active Job's run record
        says has not run. When the record cannot say, add *changed* (the keys
        just changed), or without it the Job's own estimate
        (``WorkflowStateManager.pending_parameters``)."""
        sm = cast(WorkflowStateManager, self.state_manager)
        recorded = _pending_by_record(sm)
        if recorded is not None:
            self.pending_changed_params = recorded
        else:
            self.pending_changed_params |= sm.pending_parameters() if changed is None else changed

    def changed_by(self, parameters: Dict[str, Any]) -> Set[str]:
        """The keys of these full *parameters* that differ from the latest
        checkpoint, with the defaults filled in on both sides."""
        latest = cast(WorkflowStateManager, self.state_manager).load_latest_parameters()
        return compute_changed_params(latest or {}, parameters)

    def change_parameters(
        self, updates: Dict[str, Any], source: str = "interactive_update", *, replace: bool = False
    ) -> Set[str]:
        """Merge *updates* onto the latest Parameters, or with *replace* make
        them the full Parameters (a key left out is removed); returns the
        changed keys, which are then pending. A merged source replaces the
        one it contradicts; sources that cannot be docked together raise
        SourceError, and a changed value the parser's rules call invalid
        raises :class:`ParameterRefused`, before anything is written.

        A change is one new Revision, and a GUI draft older than it is
        dropped: a Load prefers the draft and would hide the change. Nothing
        changed writes nothing: a new Revision would mark the Parameters as
        not run and the save gate would refuse until a full Rerun.

        Revisit (R4-12, docs/reviews/R4-2026-12-08.md): the read, the merge
        and the write are not one locked step, so of two Sessions changing
        the same Job at the same moment one loses its change. Fix: merge
        inside ``_commit_revision``'s build. Trigger: a lost change reported.
        """
        sm = cast(WorkflowStateManager, self.state_manager)
        parameters = dict(updates) if replace else replace_sources(sm.load_newest_parameters() or {}, updates)
        resolve_sources(parameters)
        changed = self.changed_by(parameters)
        refused = refused_parameters(parameters, changed)
        if refused:
            raise ParameterRefused(refused)
        if changed:
            sm.save_parameters_checkpoint(parameters, source=source)
            sm.clear_draft_parameters()
            self.refresh_pending(changed)
        return changed

    def undo(self, revision: int) -> Dict[str, Any]:
        """Restore *revision*'s Parameters and return what
        ``WorkflowStateManager.restore_revision`` returns; what the results on
        disk do not come from is then pending, and a GUI draft is dropped.

        Raises :class:`NoParametersError`, before writing, for a Revision that
        has only runtime state: restoring that alone would roll it back under
        Parameters it no longer matches, with nothing marked to rerun.
        """
        sm = cast(WorkflowStateManager, self.state_manager)
        if sm.load_checkpoint(revision)["parameters"] is None:
            raise NoParametersError(f"Revision {revision} has no parameter checkpoint.")
        restored = sm.restore_revision(revision)
        sm.clear_draft_parameters()
        self.refresh_pending()
        return restored

    def plan_rerun(
        self, changed: AbstractSet[str] = frozenset(), parameters: Optional[Dict[str, Any]] = None
    ) -> RerunPlan:
        """The Rerun for *changed* keys and what is already pending, checked
        against *parameters* (default: the latest). Writes nothing. Pending is
        this Session's own set and the run record's: another Session on the
        same Job may have changed or run something since.

        Steps the last run was asked for and did not finish run again whatever
        changed: they have no output to reuse (a failed run resumes from the
        Step that failed). What a run that did not complete was asked for is
        its recorded plan, else the run record's latest run, else every Step;
        a Job that never ran was asked for every Step. A Step the Job was
        never asked for is never added.

        When the run record can say what is pending, it decides, and this
        Session's own set is brought in line with it: a change another
        Session has run since is not planned again. An empty plan carries
        its ``reason``.
        """
        sm = cast(WorkflowStateManager, self.state_manager)
        last = self._last_run()
        executed = list(last.get("services_executed") or [])
        unfinished = set(self._asked(last, sm)) - set(executed)
        # An interrupted run left no result to see here; its Steps run again too.
        unfinished |= set(sm.steps_to_redo())
        recorded = _pending_by_record(sm)
        if recorded is not None:
            self.pending_changed_params = set(recorded)
        wanted = set(changed) | self.pending_changed_params
        invalidated = compute_rerun_steps(wanted, original_services=executed)
        steps = [s for s in WORKFLOW_STEPS if s in unfinished or s in invalidated]
        if parameters is None:
            parameters = sm.load_latest_parameters() or {}
        reason = None
        if not steps:
            reason = EmptyPlan.NO_STEP_AFFECTED if wanted else EmptyPlan.NOTHING_CHANGED
        return RerunPlan(steps=steps, missing=missing_required_params(steps, parameters), reason=reason)

    def _last_run(self) -> Dict[str, Any]:
        """The last run's result: this Session's own, else the Job's
        ``workflow_results.json`` (merged over its runs, so what every Step
        ran from), else the run record's latest run (a first run that has not
        ended); ``{}`` for a Job that never ran."""
        if self.last_results:
            return self.last_results
        sm = cast(WorkflowStateManager, self.state_manager)
        on_disk = read_results(sm.job_dir, strict=False)
        if on_disk:
            return dict(on_disk.raw)
        runs = sm.list_runs()
        if not runs:
            return {}
        latest = runs[-1]
        return {"status": latest["status"], "services_executed": latest["services_executed"],
                "services_planned": latest["services"]}

    @staticmethod
    def _asked(last: Dict[str, Any], sm: WorkflowStateManager) -> List[str]:
        """What the last run was asked for: nothing left after a completed
        one; else its plan, the run record's latest run, or every Step."""
        if last.get("status") == RunStatus.COMPLETED:
            return list(last.get("services_planned") or [])
        if last.get("services_planned"):
            return list(last["services_planned"])
        runs = sm.list_runs()
        return list(runs[-1]["services"]) if runs else list(WORKFLOW_STEPS)

    def record_run(self, results: Dict[str, Any]) -> None:
        """Record a run's end: *results*, the merged result ``execute_workflow``
        returned, is now the last one (what the Job was asked to run stays
        known). Only a completed run makes the pending changes count as run;
        after any other the outputs on disk still predate them."""
        planned = (self.last_results or {}).get("services_planned")
        self.last_results = {"services_planned": planned, **results} if planned else results
        if results.get("status") == RunStatus.COMPLETED:
            self.pending_changed_params = set()

    def state_snapshot(self) -> Dict[str, Any]:
        """Return disk-backed current snapshot for active job."""
        if not self.has_active_job():
            return {
                "active": False,
                "job_id": None,
                "revision": None,
                "parameters": {},
                "runtime_state": {},
                "last_status": None,
            }

        sm = cast(WorkflowStateManager, self.state_manager)
        return {
            "active": True,
            "job_id": self.job_id,
            "revision": sm.get_current_revision(),
            "parameters": sm.load_latest_parameters() or {},
            "runtime_state": sm.load_latest_state() or {},
            "last_status": "parameters_changed" if self.pending_changed_params else (self.last_results or {}).get("status"),
        }

    def format_state_summary(self) -> str:
        """Return a human-friendly summary of current interactive session state."""
        snapshot = self.state_snapshot()
        if not snapshot["active"]:
            return "No active job in this session yet."

        lines = [
            "Session State:",
            f"  Job ID: {snapshot['job_id']}",
            f"  Revision: {snapshot['revision']}",
            f"  Last Status: {snapshot['last_status'] or 'unknown'}",
        ]

        params = snapshot["parameters"]
        if params:
            lines.append("  Parameters:")
            protein_display = get_protein_display_name(params)
            if protein_display:
                lines.append(f"    protein_id: {protein_display}")
            ligand_display = get_ligand_display_names(params)
            if ligand_display:
                lines.append(f"    ligand_ids: {ligand_display}")
            if "center" in params:
                lines.append(f"    center: {params['center']}")
            if "box_size" in params:
                lines.append(f"    box_size: {params['box_size']}")

        runtime_state = snapshot["runtime_state"]
        if runtime_state:
            lines.append("  Runtime State Keys: " + ", ".join(sorted(runtime_state.keys())))

        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Starting a Job
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class NewJob:
    """A Job :func:`start_job` made and no Step has run in yet: its front end
    either activates it or discards it."""

    job_id: str
    state_manager: WorkflowStateManager

    def save_parameters(self, parameters: Dict[str, Any], source: str) -> int:
        """Write *parameters* as this Job's next Revision, tagged *source*
        (what gave them: a clarification answer, a ligand search); returns
        the Revision number. The run reads the latest one."""
        return self.state_manager.save_parameters_checkpoint(parameters, source=source)

    def activate(self, session: InteractiveSession, last_results: Optional[Dict[str, Any]] = None) -> None:
        """Put *session* on this Job."""
        session.activate(self.job_id, self.state_manager, last_results=last_results)

    def activate_declined(self, session: InteractiveSession) -> None:
        """Put *session* on this Job after its run was declined at the
        confirmation: nothing ran, so a later Rerun plans every Step."""
        self.activate(session, last_results={"status": RunStatus.CANCELLED, "services_executed": [], "results": {}})

    def activate_ran(self, session: InteractiveSession, results: Optional[Dict[str, Any]] = None) -> None:
        """Put *session* on this Job once its run started: *results* is what
        the run returned (or, when it raised, what it left in the Job's
        ``workflow_results.json``); None or empty reads as a failed run that
        ran nothing."""
        results = results or {"status": RunStatus.FAILED, "services_executed": [], "results": {}}
        self.activate(session)
        session.record_run(results)

    def discard(self, session: Optional[InteractiveSession] = None) -> None:
        """Remove the Job folder if no Step ran in it, and leave a given
        *session* on no Job."""
        discard_unstarted_job(self.state_manager.job_dir)
        if session is not None:
            session.clear()


def start_job(output_base: "str | Path", parameters: Dict[str, Any]) -> NewJob:
    """A new Job folder under *output_base* with *parameters* as its first
    Revision. A folder whose Revision could not be written is removed."""
    job_id = generate_job_id()
    job = NewJob(job_id, WorkflowStateManager(Path(output_base) / job_id))
    written = False
    try:
        job.state_manager.save_parameters_checkpoint(parameters, source="initial_parse")
        written = True
    finally:
        if not written:
            job.discard()
    return job


# ---------------------------------------------------------------------------
# Save gate
# ---------------------------------------------------------------------------

class SaveBlockCode(StrEnum):
    """Why a save is refused. Each front end words every code (``SAVE_REFUSALS``)."""

    NO_JOB = "no_job"
    RUNNING = "running"
    PENDING_CHANGES = "pending_changes"
    PARAMETERS_NOT_RUN = "parameters_not_run"
    LAST_RUN_NOT_COMPLETED = "last_run_not_completed"


SAVE_BLOCK_CODES = tuple(code.value for code in SaveBlockCode)


@dataclass(frozen=True)
class SaveBlock:
    """Why a Session's results can't be saved; each front end words it itself.

    ``changed`` holds the sorted
    pending keys (``pending_changes``), ``revision`` the Parameters' Revision
    (``parameters_not_run``), ``status`` the last run's status on disk
    (``running`` while it has not ended), or None when there is no readable
    ``workflow_results.json`` or the run record is damaged
    (``last_run_not_completed``).
    """

    code: SaveBlockCode
    changed: tuple = ()
    revision: Optional[int] = None
    status: Optional[str] = None


def save_block(session: InteractiveSession, *, running: bool = False) -> Optional[SaveBlock]:
    """The save gate both front ends share: None when the active Job's
    results may be saved, else the first reason they can't.

    *running* says a run of this Session is still going (the GUI's bridge;
    the CLI runs in the foreground and passes False). The last run's status
    is read from the Job folder's ``workflow_results.json``, which both
    front ends see, not from the in-memory result.

    ``workflow_results.json`` is written only when a run ends, so the run
    record decides first: a latest run that has not ended -- going in any
    front end, or interrupted, which look the same -- is refused with status
    ``running``, and a damaged record with none.
    """
    if not session.has_active_job():
        return SaveBlock(SaveBlockCode.NO_JOB)
    if running:
        return SaveBlock(SaveBlockCode.RUNNING)
    sm = cast(WorkflowStateManager, session.state_manager)
    return _run_block(sm) or _pending_block(session) or _results_block(sm)


def _pending_block(session: InteractiveSession) -> Optional[SaveBlock]:
    if session.pending_changed_params:
        return SaveBlock(SaveBlockCode.PENDING_CHANGES, changed=tuple(sorted(session.pending_changed_params)))
    return None


def _job_save_block(sm: WorkflowStateManager) -> Optional[SaveBlock]:
    """The part of the save gate that the Job folder alone decides."""
    return _run_block(sm) or _results_block(sm)


def _run_block(sm: WorkflowStateManager) -> Optional[SaveBlock]:
    if sm.run_record_damaged():
        return SaveBlock(SaveBlockCode.LAST_RUN_NOT_COMPLETED)
    if sm.unended_run() is not None:
        return SaveBlock(SaveBlockCode.LAST_RUN_NOT_COMPLETED, status=RunStatus.RUNNING)
    return None


def _results_block(sm: WorkflowStateManager) -> Optional[SaveBlock]:
    if not sm.parameters_ran():
        return SaveBlock(SaveBlockCode.PARAMETERS_NOT_RUN, revision=sm.get_parameters_revision())
    results = read_results(sm.job_dir, strict=False)
    status = results.status if results else None
    if status != RunStatus.COMPLETED:
        return SaveBlock(SaveBlockCode.LAST_RUN_NOT_COMPLETED, status=status if isinstance(status, str) else None)
    return None
