"""Shared stand-ins for the Stage 7 acceptance checks (not a test module).

The seam is the one the stage design names ("Test seams"): `ui/core` with a plain `GuiSession`,
in-process bridges that never start a thread, and a tmp `output_base`. Uploaded files live in a
tmp folder of their own (the validator checks that they exist and have a molecule extension), so
`output_base` holds Job folders only and "no Job was started" is visible as an empty
`output_base`.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any, List, Optional

from ui.core.form import BOX_FORM_KEYS
from ui.core.state import GuiSession
from ui.worker_cap import WorkerCap

CAP = WorkerCap(10, "compose")
BOX_VALUES = ("1", "2", "3", "20", "20", "20")


class Bridge:
    """A finished bridge that records how it was started; ``start_error`` makes the start fail."""

    def __init__(self, result=None, error=None, start_error: Optional[BaseException] = None):
        self._result = result
        self._error = error
        self._start_error = start_error
        self.started_with = None

    def start_workflow(self, *args, **kwargs):
        if self._start_error is not None:
            raise self._start_error
        self.started_with = (args, kwargs)

    def is_running(self):
        return False

    def request_stop(self):
        pass

    def stop_requested(self):
        return False

    def get_log_lines(self):
        return []

    def get_result(self):
        return self._result

    def get_error(self):
        return self._error


class Factory:
    """``bridge_factory``: every bridge made is kept in ``made``; ``start_error`` fails the next starts."""

    def __init__(self):
        self.made: List[Bridge] = []
        self.start_error: Optional[BaseException] = None

    def __call__(self) -> Bridge:
        bridge = Bridge(result={"status": "completed", "results": {}}, start_error=self.start_error)
        self.made.append(bridge)
        return bridge

    @property
    def started(self) -> List[Bridge]:
        return [b for b in self.made if b.started_with is not None]


def new_state() -> GuiSession:
    return GuiSession(worker_cap=CAP)


def fill_box(state, values=BOX_VALUES) -> None:
    for key, value in zip(BOX_FORM_KEYS, values, strict=True):
        state.form[key] = value


def rcsb_form(state, protein: str = "6LU7", ligands: str = "ATP") -> None:
    """A runnable RCSB IDs form: the two ID fields and a full Docking box."""
    state.form.update(input_mode="rcsb", param_protein_id=protein, param_ligand_ids_text=ligands)
    fill_box(state)


def upload_file(folder: Path, name: str, text: str = "X\n") -> Path:
    """A file as a protein or ligand upload leaves it: in a folder of its own."""
    target = folder / f"upload_{name}" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    return target


def run_parameters(bridge: Bridge) -> dict:
    """The Parameters a started bridge was given (the validated workflow's ``parameters``)."""
    args, _kwargs = bridge.started_with
    return args[0]["parameters"]


def source_keys(params: dict) -> set:
    return {k for k in ("protein_id", "protein_file", "ligand_ids", "ligand_files", "ligand_folder")
            if params.get(k)}


def job_dirs(output_base: Path) -> list:
    return sorted(p.name for p in Path(output_base).iterdir() if p.is_dir())


def snapshot(state) -> dict:
    """A deep copy of ``state.params``, for "left unchanged"."""
    return copy.deepcopy(state.params)


def summary_line(summary: str, label: str) -> str:
    """The text after ``**<label>:**`` in a ``params_summary`` markdown."""
    match = re.search(rf"\*\*{label}:\*\*\s*(.*?)\s*$", summary, re.MULTILINE)
    assert match, f"no {label} line in {summary!r}"
    return match.group(1)


def last_reply(state) -> str:
    message = state.messages[-1]
    assert message["role"] == "assistant", message
    return message["content"]


def active_session(state, output_base: Path, factory: Factory) -> Any:
    """Start a Job from a runnable RCSB IDs form, so a Session is active; returns its state manager."""
    from ui.core import run_control

    rcsb_form(state)
    outcome = run_control.run_docking(state, output_base, factory)
    assert outcome.error is None, outcome
    assert state.interactive_session.has_active_job()
    return state.interactive_session.state_manager
