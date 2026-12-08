"""Per-run docking files and the cross-container "stop docking now" signal.

The dock step is one blocking ``run_docking`` MCP call to ``moldina-runner``
that loops over every ligand, so the orchestrator's between-steps
``cancel_event`` can't interrupt it. The signal instead travels over the
shared ``orchestrator_output`` volume, as a flag file in the job's
``docking_results/`` directory (the ``output_dir`` the call already
receives).

Every docking run has a **Docking run id**, and each per-run file carries it
in its name (:func:`run_file_path`): ``center_<run_id>.txt``,
``parameters_<run_id>.txt``, ``docking_progress_<run_id>.json`` and the stop
flag ``STOP_REQUESTED_<run_id>``. Two runs into one folder therefore never
share a Docking box, a progress file or a stop flag.

- the orchestrator mints the id (:func:`new_run_id`), writes the pointer
  ``current_docking_run.json`` (:func:`write_current_run`) and passes the id
  to ``run_docking``;
- a stop request writes the flag (:func:`request_docking_stop`) -- from the
  GUI's ``OrchestratorBridge.request_stop()``, which finds the run through the
  pointer, from ``moldina-runner``'s tool timeout, and from the orchestrator
  when its own ``run_docking`` call fails;
- ``moldina-runner`` polls its own run's flag (:func:`docking_stop_requested`)
  while docking: no further ligands start, and running Moldina processes are
  killed. Nobody deletes a flag; a new run has a new id.

Revisit (R2-20, docs/reviews/R2-2026-12-04.md): this protocol is a file contract between
three deployed parts, documented only in the moldina-runner contract. R5 decides whether it
joins the job-folder contract.

Job folders written before run ids existed use fixed names
(``docking_progress.json``, ``center.txt``, ``STOP_REQUESTED``); readers fall
back to them when there is no pointer.

Each container sees the volume at its own mount path, so every function
takes the docking directory as *that process's* local path.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional, Union

from common.file_io import atomic_write_json

RUN_POINTER_NAME = "current_docking_run.json"
LEGACY_STOP_FLAG_NAME = "STOP_REQUESTED"
LEGACY_PROGRESS_NAME = "docking_progress.json"
LEGACY_CENTER_NAME = "center.txt"

_RUN_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_RUN_FILE_TEMPLATES = {
    "center": "center_{}.txt",
    "parameters": "parameters_{}.txt",
    "progress": "docking_progress_{}.json",
    "stop": LEGACY_STOP_FLAG_NAME + "_{}",
}

PathLike = Union[str, Path]


def new_run_id() -> str:
    """A fresh Docking run id."""
    return uuid.uuid4().hex[:12]


def validate_run_id(run_id: object) -> str:
    """Return *run_id* if it is safe in a file name, else raise ValueError."""
    if not isinstance(run_id, str) or not _RUN_ID_RE.fullmatch(run_id):
        raise ValueError(
            f"Invalid run_id {run_id!r}: expected 1-64 letters, digits, '_' or '-'"
        )
    return run_id


RunFileKind = Literal["center", "parameters", "progress", "stop"]


def run_file_path(docking_dir: PathLike, kind: RunFileKind, run_id: str) -> Path:
    """The path of one per-run file: *kind* is center, parameters, progress or stop."""
    if kind not in _RUN_FILE_TEMPLATES:
        raise ValueError(f"Unknown per-run file kind {kind!r}")
    return Path(docking_dir) / _RUN_FILE_TEMPLATES[kind].format(validate_run_id(run_id))


def run_id_of(name: str) -> Optional[str]:
    """The Docking run id in a per-run file's *name*, or None for any other
    file: the inverse of :func:`run_file_path`."""
    for template in _RUN_FILE_TEMPLATES.values():
        prefix, suffix = template.split("{}")
        match = re.fullmatch(f"{re.escape(prefix)}({_RUN_ID_RE.pattern}){re.escape(suffix)}", name)
        if match:
            return match.group(1)
    return None


def write_current_run(docking_dir: PathLike, run_id: str) -> None:
    """Point ``current_docking_run.json`` at *run_id*, atomically."""
    payload = {
        "run_id": validate_run_id(run_id),
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    # 0o644: the GUI and moldina-runner may run as other users.
    atomic_write_json(Path(docking_dir) / RUN_POINTER_NAME, payload, indent=None, mode=0o644)


def read_current_run(docking_dir: PathLike) -> Optional[str]:
    """The pointer's run id, or None when it is absent, unreadable or unsafe."""
    try:
        data = json.loads((Path(docking_dir) / RUN_POINTER_NAME).read_text(encoding="utf-8"))
        return validate_run_id(data["run_id"])
    except (OSError, ValueError, TypeError, KeyError):
        return None


_LEGACY_NAMES = {"progress": LEGACY_PROGRESS_NAME, "center": LEGACY_CENTER_NAME}


def current_run_file(docking_dir: PathLike, kind: Literal["center", "progress"]) -> Path:
    """The pointer's run's *kind* file (progress or center).

    Without a readable pointer this is the fixed pre-run-id name, so a job
    folder written before run ids existed still reads.
    """
    if kind not in _LEGACY_NAMES:
        raise ValueError(f"No fixed-name fallback for per-run file kind {kind!r}")
    run_id = read_current_run(docking_dir)
    if run_id is None:
        return Path(docking_dir) / _LEGACY_NAMES[kind]
    return run_file_path(docking_dir, kind, run_id)


def request_docking_stop(docking_dir: PathLike, run_id: Optional[str] = None) -> bool:
    """Write the stop flag of *run_id*. Returns True if written.

    Revisit (R2-22, docs/reviews/R2-2026-12-04.md): with no run id and no readable pointer
    this writes only the legacy flag, which no current run polls, and still returns True.
    Only runs started without the orchestrator meet it. Fix: fall back to moldina-runner's
    ``stop_live_run``. Trigger: a front end that starts runs without the pointer, or a Stop
    seen to do nothing.

    Without *run_id* the pointer's run is stopped; with neither, the legacy
    fixed ``STOP_REQUESTED`` is written, which is the only flag a run started
    before run ids existed polls.

    Only writes when *docking_dir* already exists: creating it here (as
    whichever user this process runs as) could leave a directory the
    non-root ``moldina-runner`` can't write its results into -- the
    orchestrator creates it with ``ensure_shared_directory()`` before the
    dock step. A stop requested before that point is caught by the
    orchestrator's own ``cancel_event`` check instead.
    """
    docking_dir = Path(docking_dir)
    if not docking_dir.is_dir():
        return False
    if run_id is None:
        run_id = read_current_run(docking_dir)
    if run_id is None:
        flag = docking_dir / LEGACY_STOP_FLAG_NAME
    else:
        flag = run_file_path(docking_dir, "stop", run_id)
    flag.touch()
    return True


def docking_stop_requested(docking_dir: PathLike, run_id: str) -> bool:
    """Return True if a stop has been requested for this docking run."""
    return run_file_path(docking_dir, "stop", run_id).exists()
