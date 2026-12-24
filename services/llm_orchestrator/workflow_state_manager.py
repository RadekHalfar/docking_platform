"""
Workflow state persistence utilities.

Hybrid model:
- "latest" files for fast runtime loads
- immutable revision checkpoints for audit/recovery
"""
import logging
import re
import shutil
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from common.file_io import (
    CorruptJsonError,
    FileLock,
    JsonFileError,
    UnreadableJsonError,
    atomic_write_json,
    load_json_dict,
    load_json_dict_or_none,
)
from common.job_log import append_job_log
from common.param_diff import changed_parameter_keys
from common.utils import ensure_shared_directory

from .workflow_definition import CORE_PARAMS, PARAM_INVALIDATION_MAP, WORKFLOW_STEPS, with_default_parameters

logger = logging.getLogger(__name__)


def describe_revision(revision: Dict[str, Any]) -> str:
    """A :meth:`WorkflowStateManager.list_revisions` entry's details and
    checkpoint flags as one string, e.g. ``source=initial_parse [params]``.
    Shared by the CLI's and the GUI's ``show history`` tables, which differ
    only in layout."""
    details = ", ".join(f"{k}={v}" for k, v in revision["details"].items())
    flags = [name for name, present in (("params", revision["has_parameters"]),
                                        ("state", revision["has_state"])) if present]
    if not flags:
        return details
    flag_text = f"[{', '.join(flags)}]"
    return f"{details} {flag_text}" if details else flag_text


class ManifestMissingError(ValueError):
    """A Job's manifest is gone although its checkpoints are there: starting
    a fresh manifest would number new Revisions from 1 over that history."""

    def __init__(self, job_dir: Path):
        self.job_dir = Path(job_dir)
        super().__init__(
            f"{self.job_dir / 'workflow_manifest.json'} is missing but {self.job_dir / 'checkpoints'} "
            "holds Revisions; restore the manifest instead of starting a new history"
        )


# What one Revision writes: its payload per checkpoint kind ("parameters",
# "state") and the job.log line.
_RevisionFiles = Tuple[Dict[str, Dict[str, Any]], str]
_CHECKPOINT_KINDS = ("parameters", "state")

# What a Job folder holds before any Step has run in it: the Parameters
# checkpoints and their manifest, the draft, job.log and lock files.
_UNSTARTED_FILES = frozenset(
    {"workflow_manifest.json", "workflow_parameters.json", "draft_parameters.json", "job.log"}
)
_LOCK_FILE_RE = re.compile(r"^\..+\.lock$")
_PARAMETERS_CHECKPOINT_RE = re.compile(r"^rev_\d+_parameters\.json$")


def _is_unstarted(job_dir: Path) -> bool:
    for entry in job_dir.iterdir():
        if entry.name == "checkpoints" and entry.is_dir():
            if not all(c.is_file() and _PARAMETERS_CHECKPOINT_RE.match(c.name) for c in entry.iterdir()):
                return False
        elif not (entry.is_file() and (entry.name in _UNSTARTED_FILES or _LOCK_FILE_RE.match(entry.name))):
            return False
    return True


class RunStatus(StrEnum):
    """How a run stands, in the run record and ``workflow_results.json``. A
    member equals its string, so the files read and write as before."""

    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


_RUN_STATUSES = frozenset(RunStatus)


def _is_run(entry: Any) -> bool:
    """Whether *entry* has the run record's fields its readers rely on.

    Revisit (R4-15, docs/reviews/R4-2026-12-08.md): damage no writer produces
    (JSON nested thousands deep, a manifest event that is no object) still
    raises at Load. Fix: catch RecursionError in ``load_json_dict`` and check
    the events. Trigger: a Job that cannot be loaded for it.
    """
    if not isinstance(entry, dict):
        return False
    revisions, services = entry.get("parameters_revisions"), entry.get("services")
    return (
        _is_int(entry.get("run"))
        and entry.get("status") in _RUN_STATUSES
        and _is_names(services)
        and _is_names(entry.get("services_executed", []))
        and isinstance(revisions, list)
        and all(_is_int(revision) for revision in revisions)
        and (entry["status"] == RunStatus.RUNNING or _is_int(entry.get("end_revision")))
    )


def _steps_run(run: Dict[str, Any]) -> List[str]:
    """The Steps whose files come from *run*: all it was asked for when it
    completed, else those it finished."""
    return run["services"] if run["status"] == RunStatus.COMPLETED else run.get("services_executed") or []


def _is_names(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(name, str) for name in value)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _box_as_floats(parameters: Dict[str, Any]) -> Dict[str, Any]:
    """*parameters* with each ``center``/``box_size`` made of numbers given as
    floats; any other value is left for the parser to name."""
    out = dict(parameters)
    for key in ("center", "box_size"):
        value = out.get(key)
        if isinstance(value, (list, tuple)) and value and all(
                isinstance(v, (int, float)) and not isinstance(v, bool) for v in value):
            out[key] = [float(v) for v in value]
    return out


class WorkflowStateManager:
    """Persists workflow parameters/state with revisioned checkpoints.

    Parameters are stored and returned with every default filled in
    (:func:`with_default_parameters`): saved full, and upgraded on read for
    a set written before a parameter existed. Every caller then sees the
    parameters as they run, and no diff mistakes a missing key for a change.

    The manifest and the checkpoints are the Revision history and are read
    strictly: a corrupt or unreadable one raises
    :class:`~common.file_io.CorruptJsonError` /
    :class:`~common.file_io.UnreadableJsonError`, and a missing manifest
    beside checkpoints raises :class:`ManifestMissingError`, so nothing is
    written over history that could not be read. The "latest" and draft
    files are derived copies and read tolerantly.
    """

    def __init__(self, job_dir: Path):
        self.job_dir = Path(job_dir)
        # Shared, not plain mkdir: different uids (the non-root GUI and
        # services, a root container) write a session.
        # Every write below is tmp + os.replace, which needs only write
        # permission on the directory, so this is enough for either uid to
        # update files the other created.
        ensure_shared_directory(self.job_dir)

        self.parameters_file = self.job_dir / "workflow_parameters.json"
        self.draft_parameters_file = self.job_dir / "draft_parameters.json"
        self.state_file = self.job_dir / "workflow_state.json"
        self.manifest_file = self.job_dir / "workflow_manifest.json"
        self.manifest_lock_file = self.job_dir / ".workflow_manifest.lock"
        self.checkpoints_dir = self.job_dir / "checkpoints"
        self.run_record_file = self.job_dir / "run_record.json"

        # Under the lock, so two managers opening a new Job cannot both
        # write a fresh manifest over the other's first Revision. The
        # manifest is checked before checkpoints/ is created, so a refused
        # Job is left exactly as it was found.
        with FileLock(self.manifest_lock_file):
            fresh = self._load_manifest() is None
            ensure_shared_directory(self.checkpoints_dir)
            if fresh:
                self._write_manifest({"current_revision": 0, "events": []})

    @classmethod
    def open_existing(cls, job_dir: "str | Path") -> "Optional[WorkflowStateManager]":
        """The manager of a Job that has a Revision history (a manifest or
        checkpoints); None, writing nothing, for a folder without one, where
        the constructor would start a history. Raises as the constructor."""
        job_dir = Path(job_dir)
        checkpoints = job_dir / "checkpoints"
        if (job_dir / "workflow_manifest.json").exists() or (checkpoints.is_dir() and any(checkpoints.iterdir())):
            return cls(job_dir)
        return None

    @staticmethod
    def discard_if_unstarted(job_dir: "str | Path") -> bool:
        """Remove a Job folder that no Step has run in; True when removed.

        For a start that failed (the CLI's ``new``, the GUI's Run Docking): the
        folder holds only the Parameters it was about to run. The folder is
        removed only when every entry in it is one a Step-less Job has (see
        ``_UNSTARTED_FILES``, lock files ``.*.lock``, and ``checkpoints/`` with
        only ``rev_<n>_parameters.json``); anything a run writes, or anything
        unknown, keeps it. A folder that doesn't exist, or an ``OSError``
        (logged), returns False.
        """
        job_dir = Path(job_dir)
        try:
            if not job_dir.is_dir() or not _is_unstarted(job_dir):
                return False
            shutil.rmtree(job_dir)
        except OSError as exc:
            logger.warning("Could not remove the unstarted Job folder %s: %s", job_dir, exc)
            return False
        return True

    @staticmethod
    def _timestamp() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _load_manifest(self) -> Optional[Dict[str, Any]]:
        """The manifest, checked; None when it is missing and no checkpoint
        exists (an empty history). A manifest without ``current_revision`` or
        ``events`` reads as an empty history only while no checkpoint exists:
        beside checkpoints it is damage, and reading it as empty would number
        the next Revision 1 over rev 1's checkpoint."""
        manifest = load_json_dict(self.manifest_file)
        if manifest is None:
            if self._available_revisions():
                raise ManifestMissingError(self.job_dir)
            return None
        absent = [key for key in ("current_revision", "events") if key not in manifest]
        if absent and self._available_revisions():
            raise CorruptJsonError(self.manifest_file, f"{' and '.join(absent)} missing beside checkpoints")
        manifest.setdefault("current_revision", 0)
        manifest.setdefault("events", [])
        current = manifest["current_revision"]
        if not isinstance(current, int) or isinstance(current, bool):
            raise CorruptJsonError(self.manifest_file, f"current_revision is {current!r}, not an integer")
        if not isinstance(manifest["events"], list):
            raise CorruptJsonError(self.manifest_file, "events is not a list")
        return manifest

    def _read_manifest(self) -> Dict[str, Any]:
        return self._load_manifest() or {"current_revision": 0, "events": []}

    def _write_manifest(self, manifest: Dict[str, Any]) -> None:
        atomic_write_json(self.manifest_file, manifest)

    def _checkpoint_path(self, revision: int, suffix: str) -> Path:
        """Return the canonical checkpoint file path for a given revision and type suffix."""
        return self.checkpoints_dir / f"rev_{revision:06d}_{suffix}.json"

    def _commit_revision(
        self, event_type: str, details: Dict[str, Any], build: Callable[[], _RevisionFiles]
    ) -> int:
        """Allocate the next Revision and write everything it consists of in
        one locked section, so concurrent writers (the GUI, the CLI, the
        orchestrator) can neither take the same number nor leave the
        "latest" files and the manifest disagreeing.

        *build* returns the Revision's payload bodies and the job.log line;
        each payload is stamped here with ``revision`` and ``timestamp``.
        *build* runs under the lock, so what it reads (the previous
        parameters for a diff, a checkpoint to restore) is current. Order:
        checkpoints, manifest, "latest" files, job.log.

        - A failure before the manifest is written records no Revision, so
          every Revision the manifest lists has its checkpoint. A checkpoint
          that failure orphaned is removed by the next commit, whatever kind
          that commit writes, so it never joins another Revision.
        - Once the manifest is written the Revision exists: a failure writing
          a "latest" copy or the job.log line is logged, not raised (a raise
          would make the caller record the same Revision again), and the
          ``load_latest_*`` readers fall back to the Revision's checkpoint
          while the copy lags.
        """
        with FileLock(self.manifest_lock_file):
            manifest = self._read_manifest()
            revision = manifest["current_revision"] + 1
            bodies, log_message = build()
            timestamp = self._timestamp()
            payloads = {
                kind: {"revision": revision, "timestamp": timestamp, **body}
                for kind, body in bodies.items()
            }

            for kind in _CHECKPOINT_KINDS:
                if kind not in payloads:
                    self._checkpoint_path(revision, kind).unlink(missing_ok=True)
            for kind, payload in payloads.items():
                atomic_write_json(self._checkpoint_path(revision, kind), payload)

            manifest["current_revision"] = revision
            manifest["events"].append({
                "revision": revision,
                "timestamp": timestamp,
                "event_type": event_type,
                "details": details,
            })
            self._write_manifest(manifest)

            for kind, payload in payloads.items():
                latest = self._latest_file(kind)
                try:
                    atomic_write_json(latest, payload)
                except OSError as exc:
                    logger.warning(f"Revision {revision} is recorded, but writing {latest} failed: {exc}")

            # job.log is the one place a session's whole timeline reads
            # end-to-end; written under the lock so its lines keep Revision order.
            try:
                append_job_log(self.job_dir, "INFO", log_message)
            except OSError as exc:
                logger.warning(f"Revision {revision} is recorded, but its job.log line was not written: {exc}")
        return revision

    def _latest_file(self, kind: str) -> Path:
        return self.parameters_file if kind == "parameters" else self.state_file

    def _latest_payload(self, kind: str) -> Optional[Dict[str, Any]]:
        """The "latest" copy of *kind*, or the checkpoint of the newest
        Revision that wrote *kind* when the copy is older or missing (its
        write failed after that Revision was recorded). An unreadable copy
        reads as None: the derived files keep their tolerant read."""
        latest = self._latest_file(kind)
        payload = load_json_dict_or_none(latest)
        if payload is None and latest.exists():
            return None
        copied = payload.get("revision") if payload else None
        if payload is not None and (not isinstance(copied, int) or isinstance(copied, bool)):
            return payload
        manifest = load_json_dict_or_none(self.manifest_file) or {}
        events = manifest.get("events")
        if not isinstance(events, list):
            return payload
        for event in reversed(events):
            revision = event.get("revision") if isinstance(event, dict) else None
            if not isinstance(revision, int) or isinstance(revision, bool):
                continue
            checkpoint = self._checkpoint_path(revision, kind)
            if not checkpoint.exists():
                continue
            if copied is None or copied < revision:
                return load_json_dict_or_none(checkpoint) or payload
            return payload
        return payload

    @staticmethod
    def _default_log_message(event_type: str, details: Dict[str, Any]) -> str:
        if event_type == "state_update":
            return f"State checkpoint saved (step={details.get('step', 'unknown')})"
        if event_type == "undo_restore":
            return f"Restored revision {details.get('restored_from_revision')} (recorded as a new revision)"
        return f"{event_type} recorded"

    @staticmethod
    def _format_parameters_diff(
        old_parameters: Optional[Dict[str, Any]], new_parameters: Dict[str, Any], source: str
    ) -> str:
        old_parameters = old_parameters or {}
        changed_keys = changed_parameter_keys(old_parameters, new_parameters)
        if not changed_keys:
            return f"Parameters checkpoint saved (source={source}); no changes"

        diff = "; ".join(
            f"{key}: {old_parameters.get(key)!r} -> {new_parameters.get(key)!r}" for key in changed_keys
        )
        return f"Parameters updated (source={source}): {diff}"

    def get_current_revision(self) -> int:
        manifest = self._read_manifest()
        return int(manifest.get("current_revision", 0))

    def save_parameters_checkpoint(self, parameters: Dict[str, Any], source: str = "unknown") -> int:
        """Persist latest parameters and snapshot a new immutable revision.

        A box of numbers is stored as floats, whichever front end or reader
        gave it, so the same box reads the same in every file."""
        parameters = _box_as_floats(with_default_parameters(parameters))

        def build() -> _RevisionFiles:
            # Under the lock: the diff is against the parameters the previous
            # Revision actually left, not ones another writer is replacing.
            diff_message = self._format_parameters_diff(self.load_latest_parameters(), parameters, source)
            return {"parameters": {"source": source, "parameters": parameters}}, diff_message

        revision = self._commit_revision("parameters_update", {"source": source}, build)
        logger.info(f"Saved parameter checkpoint revision={revision} source={source}")
        return revision

    def save_execution_state_checkpoint(self, runtime_state: Dict[str, Any], step: str) -> int:
        """Persist latest runtime state and snapshot a new immutable revision."""
        details = {"step": step}

        def build() -> _RevisionFiles:
            return (
                {"state": {"step": step, "state": runtime_state}},
                self._default_log_message("state_update", details),
            )

        revision = self._commit_revision("state_update", details, build)
        logger.info(f"Saved state checkpoint revision={revision} step={step}")
        return revision

    def load_latest_parameters(self) -> Optional[Dict[str, Any]]:
        """Load latest parameters (disk is source-of-truth when present)."""
        payload = self._latest_payload("parameters")
        if not payload:
            return None
        params = payload.get("parameters")
        if isinstance(params, dict):
            return with_default_parameters(params)
        return None

    def load_newest_parameters(self) -> Optional[Dict[str, Any]]:
        """:meth:`load_latest_parameters`, or the newest Parameters in the
        Revision history when the latest copy is damaged."""
        latest = self.load_latest_parameters()
        if latest is not None:
            return latest
        with_parameters = [r["revision"] for r in self.list_revisions() if r["has_parameters"]]
        return self.load_checkpoint(max(with_parameters))["parameters"] if with_parameters else None

    def get_parameters_revision(self) -> Optional[int]:
        """Revision the latest parameters were checkpointed (or restored) at.

        Differs from get_current_revision(), which also counts state_update
        events -- this is the revision whose parameters are current.
        """
        payload = self._latest_payload("parameters")
        if not payload or payload.get("revision") is None:
            return None
        return int(payload["revision"])

    def recorded_pending_parameters(self) -> Optional[Set[str]]:
        """The parameter keys whose latest values the outputs on disk do not
        come from, by the run record; None when the record cannot say.

        A key is pending when its latest value differs from the one in any
        Revision used by the last completed run, by the last run of a Step
        the key invalidates (a later run that reused that Step's files says
        nothing about the key), or by any run after either: a run that
        failed or was stopped replaced files too, so after it an undo to the
        completed run's Parameters is not yet "run".

        The record cannot say when it is missing or damaged, holds no
        completed run, names a Revision that cannot be read, or is stale (a
        Step ran after its last run ended: a build without the record).

        Revisit (R4-1, docs/reviews/R4-2026-12-08.md): a Step no recorded run
        ran is left out, so in a Job from before the record, a second open
        Session can still have a Rerun of later Steps count for a change it
        did not run. Fix: take the missing Steps from the manifest's events.
        Trigger: a report of such a Job saved with the wrong Parameters.
        """
        runs = self.list_runs()
        completed = [i for i, run in enumerate(runs) if run["status"] == RunStatus.COMPLETED]
        if not completed or self._run_record_stale(runs):
            return None
        last_run_of = {step: i for i, run in enumerate(runs) for step in _steps_run(run)}

        def first_run_that_counts(key: str) -> int:
            return min([completed[-1], *(last_run_of[s] for s in PARAM_INVALIDATION_MAP.get(key, ()) if s in last_run_of)])

        earliest = min(first_run_that_counts(key) for key in PARAM_INVALIDATION_MAP)
        # Each Revision with the last run that used it.
        used = {revision: i for i, run in enumerate(runs) if i >= earliest for revision in run["parameters_revisions"]}
        latest = self.load_latest_parameters()
        if latest is None:
            return None if used else set()
        pending: Set[str] = set()
        for revision, run_index in used.items():
            try:
                ran_with = self.load_checkpoint(revision)["parameters"]
            except (OSError, ValueError) as exc:
                logger.warning("Revision %s of the run record cannot be read: %s", revision, exc)
                return None
            if ran_with is None:
                return None
            pending.update(
                key for key in changed_parameter_keys(ran_with, latest) if run_index >= first_run_that_counts(key)
            )
        return pending

    def _run_record_stale(self, runs: List[Dict[str, Any]]) -> bool:
        if runs[-1]["status"] == RunStatus.RUNNING:
            return False  # its own Steps are the newest
        return self._step_after(max(run["end_revision"] for run in runs if run["status"] != RunStatus.RUNNING))

    def _step_after(self, revision: int) -> bool:
        """Whether a Step finished after *revision*."""
        return any(
            event.get("event_type") == "state_update" and int(event.get("revision", 0)) > revision
            for event in self._read_manifest().get("events", [])
        )

    def pending_parameters(self) -> Set[str]:
        """The parameter keys a Rerun must treat as changed.

        :meth:`recorded_pending_parameters`, or when the record cannot say:
        ``CORE_PARAMS`` (every Step) if no Step ran after the latest
        Parameters were checkpointed or restored, else nothing. A latest
        Parameters copy that exists but cannot be read names no Revision, so
        what ran cannot be told: every Step is pending (the save gate fails
        closed) until a change or an undo writes the copy again.
        """
        recorded = self.recorded_pending_parameters()
        if recorded is not None:
            return recorded
        revision = self.get_parameters_revision()
        if revision is None:
            unreadable = self.parameters_file.exists() and load_json_dict_or_none(self.parameters_file) is None
            return set(CORE_PARAMS) if unreadable else set()
        if self._step_after(revision):
            return set()
        return set(CORE_PARAMS)

    def parameters_ran(self) -> bool:
        """Whether the outputs on disk can come from the latest Parameters.
        It does not say that the last run completed; callers check that too."""
        return not self.pending_parameters()

    # ------------------------------------------------------------------
    # Run record (docs/contracts/job-folder.md)
    # ------------------------------------------------------------------

    def _read_runs(self, *, or_raise: bool = False) -> Optional[List[Dict[str, Any]]]:
        """The record's runs, oldest first: ``[]`` without a record, None
        when the record is damaged or cannot be read (logged). *or_raise*
        raises ``UnreadableJsonError`` for the latter."""
        try:
            record = load_json_dict(self.run_record_file)
        except JsonFileError as exc:
            if or_raise and isinstance(exc, UnreadableJsonError):
                raise
            logger.warning("Ignoring the damaged run record %s", exc)
            return None
        if record is None:
            return []
        runs = record.get("runs")
        if not isinstance(runs, list) or not all(_is_run(run) for run in runs):
            logger.warning("Ignoring the damaged run record %s: not a list of runs", self.run_record_file)
            return None
        return runs

    def _write_runs(self, runs: List[Dict[str, Any]]) -> None:
        atomic_write_json(self.run_record_file, {"version": 1, "job_id": self.job_dir.name, "runs": runs})

    def _update_run(self, run: int, update: Callable[[Dict[str, Any]], bool]) -> None:
        """Apply *update* to the recorded *run* under the manifest's lock and
        write the record if it returns True. A run no longer in the record
        (the file was removed or damaged meanwhile) is logged and left out."""
        with FileLock(self.manifest_lock_file):
            runs = self._read_runs() or []
            entry = next((r for r in runs if r["run"] == run), None)
            if entry is None:
                logger.warning("run %s is not in %s", run, self.run_record_file)
            elif update(entry):
                self._write_runs(runs)

    def begin_run(self, services: List[str]) -> int:
        """Record that a run of *services* starts now with the latest
        Parameters; returns its number. A damaged record is replaced; one
        that cannot be read may be whole, and raises ``UnreadableJsonError``.

        The run stays ``running`` until :meth:`end_run`, so one that is
        interrupted never looks completed."""
        with FileLock(self.manifest_lock_file):
            runs = self._read_runs(or_raise=True) or []
            run = max((r["run"] for r in runs), default=0) + 1
            revision = self.get_parameters_revision()
            runs.append({
                "run": run,
                "status": RunStatus.RUNNING,
                "started_at": self._timestamp(),
                "ended_at": None,
                "services": list(services),
                "services_executed": [],
                "parameters_revisions": [] if revision is None else [revision],
                "end_revision": None,
                "preparation_version": None,
            })
            self._write_runs(runs)
        return run

    def note_run_parameters(self, run: int) -> None:
        """Add the latest Parameters' Revision to *run* when they changed
        since it last read them."""
        revision = self.get_parameters_revision()

        def update(entry: Dict[str, Any]) -> bool:
            if revision is None or revision in entry["parameters_revisions"]:
                return False
            entry["parameters_revisions"].append(revision)
            return True

        self._update_run(run, update)

    def end_run(
        self, run: int, status: str, services_executed: List[str], preparation_version: Dict[str, Optional[int]]
    ) -> None:
        """Record how *run* ended (``completed``, ``failed``, ``cancelled``)
        and the Steps it ran itself."""

        def update(entry: Dict[str, Any]) -> bool:
            entry.update(
                status=status,
                ended_at=self._timestamp(),
                services_executed=list(services_executed),
                end_revision=self.get_current_revision(),
                preparation_version=dict(preparation_version),
            )
            return True

        self._update_run(run, update)

    def list_runs(self) -> List[Dict[str, Any]]:
        """The recorded runs, oldest first; ``[]`` without a usable record."""
        return self._read_runs() or []

    def unended_run(self) -> Optional[Dict[str, Any]]:
        """The latest run while it has not ended (going, or interrupted)."""
        runs = self.list_runs()
        return runs[-1] if runs and runs[-1]["status"] == RunStatus.RUNNING else None

    def run_record_damaged(self) -> bool:
        """Whether there is a run record that cannot be used."""
        return self._read_runs() is None

    def steps_to_redo(self) -> List[str]:
        """The Steps a Rerun must include whatever changed: those of a run
        that has not ended, or every Step when the record is damaged and
        cannot tell."""
        if self.run_record_damaged():
            return list(WORKFLOW_STEPS)
        unended = self.unended_run()
        return list(unended["services"]) if unended else []

    def save_draft_parameters(self, parameters: Dict[str, Any]) -> None:
        """Persist in-progress parameter edits that haven't been run/checkpointed
        yet. Unlike save_parameters_checkpoint, this is overwritten in place --
        no new revision, no job.log entry -- so it never affects the redock diff
        baseline (load_latest_parameters()) or the audit history."""
        atomic_write_json(self.draft_parameters_file, {
            "timestamp": self._timestamp(),
            "parameters": with_default_parameters(parameters),
        })

    def load_draft_parameters(self) -> Optional[Dict[str, Any]]:
        """Load the draft saved by save_draft_parameters(), if any."""
        payload = load_json_dict_or_none(self.draft_parameters_file)
        if not payload:
            return None
        params = payload.get("parameters")
        return with_default_parameters(params) if isinstance(params, dict) else None

    def clear_draft_parameters(self) -> None:
        """Remove the draft once its edits are captured in a real checkpoint."""
        self.draft_parameters_file.unlink(missing_ok=True)

    def load_latest_state(self) -> Optional[Dict[str, Any]]:
        """Load latest runtime state snapshot."""
        payload = self._latest_payload("state")
        if not payload:
            return None
        state = payload.get("state")
        if isinstance(state, dict):
            return state
        return None

    # ------------------------------------------------------------------
    # Revision history and undo/restore
    # ------------------------------------------------------------------

    def list_revisions(self) -> List[Dict[str, Any]]:
        """Return a list of all recorded revision events, oldest first.

        Each entry is a dict with keys:
          ``revision`` (int), ``timestamp`` (str), ``event_type`` (str),
          ``details`` (dict), ``has_parameters`` (bool), ``has_state`` (bool).
        """
        manifest = self._read_manifest()
        events: List[Dict[str, Any]] = manifest.get("events", [])

        enriched = []
        for event in events:
            rev = int(event.get("revision", 0))
            enriched.append(
                {
                    "revision": rev,
                    "timestamp": event.get("timestamp", ""),
                    "event_type": event.get("event_type", ""),
                    "details": event.get("details", {}),
                    "has_parameters": self._checkpoint_path(rev, "parameters").exists(),
                    "has_state": self._checkpoint_path(rev, "state").exists(),
                }
            )
        return enriched

    def load_checkpoint(self, revision: int) -> Dict[str, Any]:
        """Load both the parameters and state checkpoint for *revision*.

        Returns a dict with keys:
          ``revision`` (int), ``parameters`` (dict or None),
          ``runtime_state`` (dict or None).

        Raises ``ValueError`` when no checkpoint files exist for that revision.
        """
        params_file = self._checkpoint_path(revision, "parameters")
        state_file = self._checkpoint_path(revision, "state")

        if not params_file.exists() and not state_file.exists():
            raise ValueError(
                f"No checkpoint files found for revision {revision}. "
                f"Available revisions: {self._available_revisions()}"
            )

        # Strict: a corrupt checkpoint raises CorruptJsonError rather than
        # reading as "nothing at this Revision", which a restore would report
        # as success.
        parameters: Optional[Dict[str, Any]] = None
        payload = load_json_dict(params_file)
        if payload and isinstance(payload.get("parameters"), dict):
            parameters = with_default_parameters(payload["parameters"])

        runtime_state: Optional[Dict[str, Any]] = None
        payload = load_json_dict(state_file)
        if payload:
            runtime_state = payload.get("state")

        return {
            "revision": revision,
            "parameters": parameters,
            "runtime_state": runtime_state,
        }

    def restore_revision(self, revision: int) -> Dict[str, Any]:
        """Promote checkpoint *revision* to the "latest" files and record an undo event.

        Only components that have a checkpoint at *revision* are restored:
        - if a parameters checkpoint exists, it overwrites ``workflow_parameters.json``
        - if a state checkpoint exists, it overwrites ``workflow_state.json``

        A new revision is recorded so the restore itself is auditable.

        Returns the same dict as :meth:`load_checkpoint`.
        """
        restored: Dict[str, Any] = {}
        details = {"restored_from_revision": revision}

        def build() -> _RevisionFiles:
            # Raises ValueError for an unknown Revision and CorruptJsonError
            # for a damaged one, before anything is written. Only a Revision
            # the history lists: a checkpoint file it does not (an orphan, one
            # copied in) never became one.
            checkpoint = self.load_checkpoint(revision)
            listed = {e.get("revision") for e in self._read_manifest()["events"] if isinstance(e, dict)}
            if revision not in listed:
                raise ValueError(f"Revision {revision} is not in the Job's history.")
            restored.update(checkpoint)
            payloads: Dict[str, Dict[str, Any]] = {}
            if restored["parameters"] is not None:
                payloads["parameters"] = {
                    "source": f"undo_restore_from_rev_{revision}",
                    "parameters": restored["parameters"],
                }
            if restored["runtime_state"] is not None:
                payloads["state"] = {
                    "step": f"undo_restore_from_rev_{revision}",
                    "state": restored["runtime_state"],
                }
            return payloads, self._default_log_message("undo_restore", details)

        new_revision = self._commit_revision("undo_restore", details, build)
        logger.info(
            f"Restored revision={revision} → promoted to new revision={new_revision}"
        )
        return restored

    def _available_revisions(self) -> List[int]:
        """Return sorted list of revision numbers that have at least one checkpoint file."""
        revisions: set = set()
        for f in self.checkpoints_dir.glob("rev_*_*.json"):
            try:
                revisions.add(int(f.stem.split("_")[1]))
            except (IndexError, ValueError):
                pass
        return sorted(revisions)
