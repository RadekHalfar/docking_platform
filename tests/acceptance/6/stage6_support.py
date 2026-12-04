"""Shared helpers for the Stage 6 acceptance checks (not a test module).

The seams are the ones the stage design names ("Test seams"): real files in ``tmp_path`` for
``common.file_io`` and ``WorkflowStateManager``; faults injected at the standard-library level
(``builtins.open``/``io.open``, ``os.replace``, ``os.rename``, ``os.unlink``, ``os.open``,
``os.stat``), never inside the code under test, so the checks hold whatever the private
structure of the implementation.
"""

from __future__ import annotations

import builtins
import io
import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List

MANIFEST = "workflow_manifest.json"
PARAMETERS = "workflow_parameters.json"
STATE = "workflow_state.json"

PARAMS_A = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0],
            "box_size": [20.0, 20.0, 20.0]}
PARAMS_B = {**PARAMS_A, "center": [5.0, 6.0, 7.0]}

_TWO_EVENTS = [
    {"revision": 1, "timestamp": "2026-12-01T00:00:00+00:00", "event_type": "parameters_update",
     "details": {"source": "initial_parse"}},
    {"revision": 2, "timestamp": "2026-12-01T00:00:01+00:00", "event_type": "state_update",
     "details": {"step": "dock"}},
]

#: The five corrupt-manifest cases of exit criterion "Corrupt manifest", as the bytes written
#: over ``workflow_manifest.json``.
CORRUPT_MANIFESTS: Dict[str, bytes] = {
    "zero_bytes": b"",
    "truncated_mid_object": b'{\n  "current_revision": 2,\n  "events": [\n    {"revision": 1, "times',
    "json_list": json.dumps(_TWO_EVENTS).encode(),
    "current_revision_not_int": json.dumps({"current_revision": "2", "events": _TWO_EVENTS}).encode(),
    "events_not_list": json.dumps({"current_revision": 2, "events": {"1": _TWO_EVENTS[0]}}).encode(),
}


def make_job(job_dir: Path):
    """A Job folder with history: Revision 1 (parameters), 2 (parameters), 3 (state).

    Returns the ``WorkflowStateManager`` that wrote it (built before any corruption)."""
    from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager

    sm = WorkflowStateManager(job_dir)
    sm.save_parameters_checkpoint(dict(PARAMS_A), source="initial_parse")
    sm.save_parameters_checkpoint(dict(PARAMS_B), source="interactive_update")
    sm.save_execution_state_checkpoint({"protein_file": "/x/6lu7.pdbqt"}, step="dock")
    return sm


def snapshot(folder: Path) -> Dict[str, Any]:
    """Every file under *folder* (relative path -> bytes) and every directory (-> "<dir>")."""
    found: Dict[str, Any] = {}
    for root, dirs, files in os.walk(folder):
        for name in dirs:
            found[os.path.relpath(os.path.join(root, name), folder)] = "<dir>"
        for name in files:
            path = os.path.join(root, name)
            with open(path, "rb") as handle:
                found[os.path.relpath(path, folder)] = handle.read()
    return found


def diff_snapshots(before: Dict[str, Any], after: Dict[str, Any]) -> List[str]:
    """Human-readable list of what changed between two snapshots (empty when identical)."""
    changes = []
    for key in sorted(set(before) | set(after)):
        if key not in after:
            changes.append(f"removed: {key}")
        elif key not in before:
            changes.append(f"appeared: {key}")
        elif before[key] != after[key]:
            changes.append(f"changed: {key}")
    return changes


def tmp_files(folder: Path) -> List[str]:
    """Every ``*.tmp`` file under *folder* (dot-files included)."""
    return sorted(
        os.path.relpath(os.path.join(root, name), folder)
        for root, _dirs, files in os.walk(folder)
        for name in files
        if name.endswith(".tmp")
    )


def same_path(a: Any, b: Path) -> bool:
    try:
        return os.path.normcase(os.path.abspath(os.fspath(a))) == os.path.normcase(os.path.abspath(os.fspath(b)))
    except TypeError:
        return False


def deny_open(monkeypatch, targets: Iterable[Path]) -> None:
    """Make every ``open()`` of one of *targets* raise ``PermissionError`` (both
    ``builtins.open`` and ``io.open``, which ``Path.open`` uses)."""
    targets = list(targets)
    real_open = builtins.open

    def guarded(file, *args, **kwargs):
        if isinstance(file, (str, bytes, os.PathLike)) and any(same_path(file, t) for t in targets):
            raise PermissionError(13, "Permission denied (injected by the Stage 6 check)", os.fspath(file))
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", guarded)
    monkeypatch.setattr(io, "open", guarded)


def open_fd_count() -> int:
    """Open descriptors of this process where the platform exposes them, else -1."""
    for folder in ("/proc/self/fd", "/dev/fd"):
        if os.path.isdir(folder):
            return len(os.listdir(folder))
    return -1
