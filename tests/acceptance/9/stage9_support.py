"""Shared helpers of the Stage 9 acceptance checks (not a test module).

The front-end drivers and the fake tool services are the characterisation suite's
(`tests/characterization/9/session_driver.py`), so both suites drive a Session the same way;
their orchestrators come from `harness.orchestrator`.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "characterization" / "9"))

from session_driver import (  # noqa: E402,F401
    ALL_STEPS,
    DRIVERS,
    JOB_ID,
    PARAMS,
    RECORD,
    CliDriver,
    FakeTools,
    GuiDriver,
    ending,
    make_orchestrator,
)

from services.llm_orchestrator import WorkflowStateManager  # noqa: E402

NEW_CENTER = [4.0, 5.0, 6.0]
DOCK = ["dock", "visualize"]
PROTEIN_STEPS = ["get_input_files", "prepare_protein", "dock", "visualize"]
NOTHING_TO_REDOCK = "No parameter changes detected — nothing to redock."

# What "unreadable or malformed" (EC10) covers: the file's bytes.
DAMAGED: Dict[str, bytes] = {
    "empty": b"",
    "not JSON": b"{not json",
    "not UTF-8": b"\xff\xfe\x00",
    "a JSON list": b"[]",
    "no runs": b'{"version": 1, "job_id": "j"}',
    "runs is not a list": b'{"version": 1, "job_id": "j", "runs": {"1": {}}}',
    "a run that is not an object": b'{"version": 1, "job_id": "j", "runs": [1]}',
    "a run without its fields": b'{"version": 1, "job_id": "j", "runs": [{"run": 1}]}',
}


def new_job(tmp_path: Path, **params: Any) -> WorkflowStateManager:
    """A Job with its first Parameters checkpointed (Revision 1) and nothing run."""
    sm = WorkflowStateManager(tmp_path / JOB_ID)
    sm.save_parameters_checkpoint({**PARAMS, **params}, source="initial_parse")
    return sm


def change(sm: WorkflowStateManager, **updates: Any) -> int:
    return sm.save_parameters_checkpoint({**sm.load_latest_parameters(), **updates}, source="interactive_update")


def steps_ran(sm: WorkflowStateManager, steps: Sequence[str]) -> None:
    for step in steps:
        sm.save_execution_state_checkpoint({f"{step}_output": "/out"}, step=step)


def run(sm: WorkflowStateManager, status: Optional[str] = "completed", steps: Sequence[str] = tuple(ALL_STEPS)) -> int:
    """One recorded run in which *steps* ran; *status* None leaves it running."""
    number = sm.begin_run(list(steps))
    steps_ran(sm, steps)
    if status is not None:
        sm.end_run(number, status, list(steps), {"receptor": 2, "ligand": 2})
    return number
