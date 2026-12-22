"""The one reader of a Job's Workflow results (`docs/contracts/job-folder.md`).

`workflow_results.json` holds what the last runs of a Job produced: the Steps executed, each
Step's result and the run's status. Every module that reads or writes it names the file
through this module, and every reader calls :func:`read_results`.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Dict, FrozenSet, Mapping, Optional, Sequence, Tuple, Union

from common.file_io import FileLock, JsonFileError, atomic_write_json, load_json_dict

logger = logging.getLogger(__name__)

RESULTS_FILE = "workflow_results.json"


def results_path(job_dir: Union[Path, str]) -> Path:
    """Where a Job folder keeps its Workflow results."""
    return Path(job_dir) / RESULTS_FILE


def results_lock_path(job_dir: Union[Path, str]) -> Path:
    """The lock every read-modify-write of a Job's Workflow results holds (``common.file_io.FileLock``)."""
    return Path(job_dir) / ".workflow_results.lock"


@dataclass(frozen=True)
class WorkflowResults:
    """A read `workflow_results.json`. Unknown keys stay in `raw`; missing optional keys read as
    `None` or empty."""

    raw: Mapping[str, Any]
    job_id: Optional[str]
    status: Optional[str]
    services_executed: Tuple[str, ...]

    @classmethod
    def of(cls, data: Mapping[str, Any]) -> "WorkflowResults":
        return cls(raw=MappingProxyType(dict(data)), job_id=data.get("job_id"), status=data.get("status"),
                   services_executed=tuple(data.get("services_executed") or ()))

    def step_result(self, step: str) -> Optional[Mapping[str, Any]]:
        """The stored result of *step*, or `None` when the file holds none."""
        return (self.raw.get("results") or {}).get(step)


def read_results(job_dir: Union[Path, str], *, strict: bool) -> Optional[WorkflowResults]:
    """The Workflow results of the Job at *job_dir*; `None` when there are none yet.

    A damaged file raises `common.file_io`'s `CorruptJsonError` (or `UnreadableJsonError`) when
    *strict*; otherwise it is logged and read as `None`, like a missing one.
    """
    try:
        data = load_json_dict(results_path(job_dir))
    except JsonFileError as exc:
        if strict:
            raise
        logger.warning("Ignoring unusable JSON file %s", exc)
        return None
    return None if data is None else WorkflowResults.of(data)


def earlier_steps(job_dir: Union[Path, str]) -> FrozenSet[str]:
    """The Steps with a result already in the Job at *job_dir*. A missing, corrupt or unreadable
    results file holds none."""
    on_disk = read_results(job_dir, strict=False)
    steps = on_disk.raw.get("results") if on_disk else None
    return frozenset(steps) if isinstance(steps, Mapping) else frozenset()


def merge_results(job_dir: Union[Path, str], results: Dict[str, Any], services: Sequence[str],
                  step_names: Sequence[str]) -> Dict[str, Any]:
    """Write a run's *results* into the Job's results file, merged with what earlier runs left, and
    return what was written.

    A Step this run executed replaces its earlier result. A Step the run was asked for (*services*)
    but did not finish -- stopped, cancelled or failed part-way -- loses its earlier result unless
    the run recorded one of its own (a stopped dock's partial result). The other earlier results
    stay: the services list was checked before the run (``step_table.check_services_list``), so
    none of them depends on a Step this run reran. ``services_executed`` is ordered as
    *step_names*. Locked and atomic: two runs on one Job must not race the read-modify-write.

    Raises ``OSError`` when the file cannot be written.
    """
    with FileLock(results_lock_path(job_dir)):
        on_disk = read_results(job_dir, strict=False)
        existing = dict(on_disk.raw) if on_disk else None
        if existing:
            # Read as the readers do: a field of the wrong type holds nothing.
            earlier_results = existing.get("results")
            merged = dict(earlier_results) if isinstance(earlier_results, Mapping) else {}
            merged.update(results["results"])
            this_run = set(results["services_executed"])
            for step in set(services) - this_run:
                if step not in results["results"]:
                    merged.pop(step, None)
            earlier_executed = existing.get("services_executed")
            previously = (set(earlier_executed) if isinstance(earlier_executed, list) else set()) - set(services)
            results["results"] = merged
            results["services_executed"] = [s for s in step_names if s in this_run or s in previously]
            if not results.get("job_name") and existing.get("job_name"):
                results["job_name"] = existing["job_name"]
        atomic_write_json(results_path(job_dir), results)
    return results
