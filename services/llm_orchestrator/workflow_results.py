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
from typing import Any, Mapping, Optional, Tuple, Union

from common.file_io import JsonFileError, load_json_dict

logger = logging.getLogger(__name__)

RESULTS_FILE = "workflow_results.json"


def results_path(job_dir: Union[Path, str]) -> Path:
    """Where a Job folder keeps its Workflow results."""
    return Path(job_dir) / RESULTS_FILE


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
