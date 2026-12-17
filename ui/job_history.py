"""List completed/failed docking jobs for the Sessions tab and its comparison picker.

No GUI framework dependency -- kept pure so it can be unit tested directly.
"""
from __future__ import annotations

import logging
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common.file_io import FileLock, JsonFileError, atomic_write_json
from services.llm_orchestrator.workflow_results import RESULTS_FILE, read_results, results_lock_path, results_path

logger = logging.getLogger(__name__)

_MD_SPECIAL_RE = re.compile(r'([\\`*_\[\]#])')


# A session name's length limit: every name field, and what is saved.
JOB_NAME_MAX_CHARS = 60


def escape_markdown(text: str) -> str:
    """Escape characters the GUI's markdown renderer treats specially.

    Used for user-supplied job names interpolated into markdown-rendered
    labels/captions, so e.g. a name containing "**" can't visually break
    the surrounding bold/formatting; ``<`` becomes ``&lt;``, so no HTML tag
    or ``<…>`` autolink opens either.
    """
    return _MD_SPECIAL_RE.sub(r'\\\1', text).replace("<", "&lt;")


def plain_text(text: str) -> str:
    """Text from outside (a provider's or tool service's error), so that a
    chat reply shows it as it is: no Markdown link or image, and no HTML."""
    return escape_markdown(text)


def code_span(text: str) -> str:
    """*text* as a markdown code span, shown as typed (markup and HTML inside it are not
    interpreted): fenced with one backtick more than its longest run of backticks, and padded
    with a space where it starts or ends with one. For a name whose characters must stay
    readable in the markdown source too (a folder, a Session's id)."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * (longest + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


# A cancelled run (stopped via the GUI's "Stop" button) is listed alongside
# genuine failures -- both are "not completed", and share the same
# Load/Rename/Delete affordances.
_FAILED_STATUSES = {"failed", "cancelled"}

# Parsed listing entries by results file, with the (mtime_ns, size) they
# were parsed at. Parsing every session's file is the slow part of a
# listing (4-6 s for ~190 sessions on a Docker Desktop bind mount), so a re-list re-reads only the files that changed. Shared
# by every client; the scans run on worker threads, hence the lock.
_entry_cache: Dict[str, Tuple[Tuple[int, int], Optional[Tuple[str, Dict[str, Any]]]]] = {}
_entry_cache_lock = threading.Lock()


def _ligands_docked(dock_results: Any) -> int:
    """How many ligands a finished run docked: a co-docked assembly entry stands for every
    copy in it, so it counts its ``ligand_ids``, not itself."""
    if not isinstance(dock_results, list):
        return 0
    total = 0
    for entry in dock_results:
        copies = entry.get("ligand_ids") if isinstance(entry, dict) else None
        total += len(copies) if isinstance(copies, list) and copies else 1
    return total


def _object(value: Any) -> Dict[str, Any]:
    """*value* when it is a JSON object, else ``{}`` (a null or mistyped field reads as empty)."""
    return value if isinstance(value, dict) else {}


def _listing_entry(results_file: Path) -> Optional[Tuple[str, Dict[str, Any]]]:
    """``("completed" | "failed", job)`` for one session's results file, or
    None if it is neither (running, or gone since the scan).

    A damaged file -- not UTF-8 JSON holding an object, or unreadable -- is
    listed among the failed, with ``damaged: True`` and the reason, so one bad
    file neither breaks the listing nor hides its Session. Every nested field
    is type-checked, so ``null`` or a mistyped value reads as absent.
    """
    job = {"job_id": results_file.parent.name, "job_dir": str(results_file.parent)}
    try:
        results = read_results(results_file.parent, strict=True)
    except JsonFileError as exc:
        logger.warning("Sessions listing: %s", exc)
        return "failed", {
            **job, "job_name": "", "protein_id": "?", "damaged": True,
            "first_error": f"Results file is damaged: {exc.reason}",
        }
    if results is None:
        return None
    data = results.raw
    steps = _object(data.get("results"))
    status = data.get("status")
    if status == "completed":
        kind = "completed"
        dock_results = _object(steps.get("dock")).get("results")
        extra: Dict[str, Any] = {"ligand_count": _ligands_docked(dock_results)}
    elif status in _FAILED_STATUSES:
        kind = "failed"
        errors = data.get("errors")
        first = errors[0] if isinstance(errors, list) and errors else None
        extra = {"first_error": str(first) if first is not None else "Unknown error"}
    else:
        return None
    protein_path = _object(steps.get("get_input_files")).get("protein_path")
    job_name = data.get("job_name")
    return kind, {
        **job,
        "job_name": job_name if isinstance(job_name, str) else "",
        "protein_id": Path(protein_path).stem if isinstance(protein_path, str) and protein_path else "?",
        **extra,
    }


def list_completed_and_failed_jobs(output_base: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Scan output_base for completed jobs and for failed or user-cancelled
    ones.

    Returns two lists, each sorted newest first (job IDs are
    timestamp-prefixed, e.g. job_20260701_...): completed jobs as
    {job_id, job_dir, job_name, protein_id, ligand_count} dicts, failed ones
    as {job_id, job_dir, job_name, protein_id, first_error} dicts. Each call
    returns fresh dicts; only files changed since the last scan are parsed.
    """
    completed: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    base = Path(output_base)
    if not base.exists():
        return completed, failed

    seen: Dict[str, Tuple[Tuple[int, int], Optional[Tuple[str, Dict[str, Any]]]]] = {}
    for results_file in base.glob(f"*/{RESULTS_FILE}"):
        try:
            st = results_file.stat()
        except OSError:
            continue
        key, stamp = str(results_file), (st.st_mtime_ns, st.st_size)
        with _entry_cache_lock:
            cached = _entry_cache.get(key)
        entry = cached[1] if cached is not None and cached[0] == stamp else _listing_entry(results_file)
        seen[key] = (stamp, entry)
        if entry is not None:
            kind, job = entry
            (completed if kind == "completed" else failed).append(dict(job))

    with _entry_cache_lock:
        # Drop entries of this base's sessions that are gone (deleted).
        prefix = str(base)
        for key in [k for k in _entry_cache if k.startswith(prefix) and k not in seen]:
            del _entry_cache[key]
        _entry_cache.update(seen)

    def newest_first(jobs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return sorted(jobs, key=lambda j: j["job_id"], reverse=True)

    return newest_first(completed), newest_first(failed)


def rename_job(job_dir: str, new_name: str) -> None:
    """Update the job_name field of a job's workflow_results.json in place.

    Locked and atomic to match the orchestrator's own read-merge-write of
    this same file (``workflow_results.merge_results``, the same
    ``results_lock_path``) -- without this, renaming a session
    while it's actively being redocked could race that write and clobber
    the redock's freshly-merged results with this function's stale read.

    Raises FileNotFoundError when the Session has no results file, and
    :class:`~common.file_io.JsonFileError` naming the file when it is damaged
    (the file is then left as it was).
    """
    results_file = results_path(job_dir)
    with FileLock(results_lock_path(job_dir)):
        results = read_results(job_dir, strict=True)
        if results is None:
            raise FileNotFoundError(f"No results file in {job_dir}")
        data = dict(results.raw)
        data["job_name"] = new_name.strip()[:JOB_NAME_MAX_CHARS]
        atomic_write_json(results_file, data)
