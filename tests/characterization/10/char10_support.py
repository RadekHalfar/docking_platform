"""Shared helpers of Stage 10's spec tests (not a test module).

The two front-end drivers are Stage 9's (`tests/characterization/9/session_driver.py`), used as
they are. This adds a CLI Job started by its own `new` command, a Job written straight to disk, the
CLI's reader of a parameter change, and readers of the Job folder.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, Sequence

# No assignment above the imports below: ruff allows only a `sys.path` change before an import (E402).
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "9"))

from session_driver import (
    ALL_STEPS,
    DRIVERS,
    JOB_ID,
    PARAMS,
    CliDriver,
    FakeTools,
    GuiDriver,
    ending,
)

import nlp_orchestrator as cli
from services.llm_orchestrator import WorkflowStateManager

__all__ = [
    "ALL_STEPS",
    "DOCK",
    "DRIVERS",
    "JOB_ID",
    "NEW_CENTER",
    "PARAMS",
    "PROTEIN_STEPS",
    "CliDriver",
    "FakeTools",
    "GuiDriver",
    "bundle",
    "cli_new",
    "dock_reports",
    "ending",
    "events",
    "files",
    "job_ran",
    "parse_as",
    "read",
    "read_change_as",
    "start",
]

NEW_CENTER = [4.0, 5.0, 6.0]
DOCK = ["dock", "visualize"]
PROTEIN_STEPS = ["get_input_files", "prepare_protein", "dock", "visualize"]


def parse_as(monkeypatch, services=tuple(ALL_STEPS), **params: Any) -> None:
    """The LLM's parse of every request: *services* with `PARAMS` and *params*."""
    monkeypatch.setattr(cli, "parse_workflow_with_llm",
                        lambda _llm, _text: {"services": list(services), "parameters": {**PARAMS, **params}})


def cli_new(front: CliDriver, how: str = "completed", answer: str = "y", services=tuple(ALL_STEPS)):
    """`new <request>` in the CLI: ``(the dispatch's value, what it printed)``."""
    parse_as(front.monkeypatch, services)
    with ending(front.tools, how):
        return front.dispatch({"intent": "new_workflow", "name": None}, "new dock it", answer)


def job_ran(root: Path, steps: Sequence[str], status: str = "completed", **params: Any) -> Path:
    """A Job folder under *root* whose only run was asked for *steps* and ended *status*, written as
    the state manager writes it; its path, for a front end to `open`.

    The CLI's `new` plans every Step, so a Job of fewer Steps is one its own command cannot start."""
    sm = WorkflowStateManager(Path(root) / JOB_ID)
    sm.save_parameters_checkpoint({**PARAMS, **params}, source="initial_parse")
    number = sm.begin_run(list(steps))
    for step in steps:
        sm.save_execution_state_checkpoint({f"{step}_output": "/out"}, step=step)
    sm.end_run(number, status, list(steps), {"receptor": 2, "ligand": 2})
    (Path(sm.job_dir) / "workflow_results.json").write_text(
        json.dumps({"status": status, "services_executed": list(steps), "results": {}}), encoding="utf-8")
    return Path(sm.job_dir)


def read_change_as(front: CliDriver, user_input: str, **updates: Any) -> None:
    """Make the CLI read *updates* as the parameter change of its next command.

    The CLI reads a change with `read_change(user_input, *, llm, current) -> ParameterChange`. The
    change handed to it is the real reader's own, built from a fake LLM reply, so no field of
    `ParameterChange` is pinned here; *user_input* must hold any box number in *updates*, because
    the reader drops a box number the user's text does not hold."""
    from services.llm_orchestrator.llm_fake import FakeLLMClient

    try:
        from services.llm_orchestrator.workflow_llm_parser import read_change
    except ImportError as exc:  # fail with what is missing, not with an import error
        raise AssertionError(f"the one reader of a parameter change is not there yet: {exc}") from exc

    change = read_change(user_input, llm=FakeLLMClient([json.dumps({"parameter_updates": updates})]),
                         current=front.sm.load_latest_parameters())
    front.monkeypatch.setattr(cli, "read_change", lambda *_args, **_kwargs: change)


def start(front, how: str = "completed") -> None:
    """The front end's own command that starts a Job: `new` (CLI), Run Docking (GUI)."""
    if front.name == "cli":
        cli_new(front, how)
    else:
        front.start(how)


def files(folder: Path) -> Dict[str, bytes]:
    """Every file under *folder* with its bytes, lock files aside."""
    folder = Path(folder)
    return {p.relative_to(folder).as_posix(): p.read_bytes()
            for p in folder.rglob("*") if p.is_file() and not p.name.endswith(".lock")}


def read(path: Path) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def bundle(front, name: str = "trial") -> Path:
    return front.job_dir / "saved_results" / name


def events(sm) -> list:
    """The Revision history as ``(event, its source, Step or restored Revision)``."""
    return [(r["event_type"], next(iter(r["details"].values()))) for r in sm.list_revisions()]


def dock_reports(front, **fields: Any) -> None:
    """The fake dock's result gets *fields* on top."""
    real = front.tools._run_docking
    front.tools._run_docking = lambda a: {**real(a), **fields}
