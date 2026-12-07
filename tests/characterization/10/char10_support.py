"""Shared helpers of Stage 10's spec tests (not a test module).

The two front-end drivers are Stage 9's (`tests/characterization/9/session_driver.py`), used as
they are. This adds a CLI Job started by its own `new` command, and readers of the Job folder.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "characterization" / "9"))

from session_driver import (  # noqa: E402,F401
    ALL_STEPS,
    DRIVERS,
    JOB_ID,
    PARAMS,
    CliDriver,
    FakeTools,
    GuiDriver,
    ending,
)

import nlp_orchestrator as cli  # noqa: E402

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
