"""Shared helpers of the Stage 10 acceptance checks (not a test module).

The front-end drivers and file readers are the characterisation suite's
(`tests/characterization/10/char10_support.py`, on Stage 9's drivers).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Optional, Sequence

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "characterization" / "10"))

from char10_support import (  # noqa: E402,F401
    ALL_STEPS,
    DOCK,
    DRIVERS,
    JOB_ID,
    NEW_CENTER,
    PARAMS,
    PROTEIN_STEPS,
    CliDriver,
    GuiDriver,
    bundle,
    cli_new,
    events,
    files,
    read,
    start,
)

from services.llm_orchestrator import InteractiveSession, WorkflowStateManager  # noqa: E402

CODES = {
    "NO_JOB": "no_job",
    "RUNNING": "running",
    "PENDING_CHANGES": "pending_changes",
    "PARAMETERS_NOT_RUN": "parameters_not_run",
    "LAST_RUN_NOT_COMPLETED": "last_run_not_completed",
}


def run(sm: WorkflowStateManager, status: Optional[str] = "completed", steps: Sequence[str] = tuple(ALL_STEPS)) -> None:
    """One recorded run of *steps* on disk; *status* None leaves it running."""
    number = sm.begin_run(list(steps))
    for step in steps:
        sm.save_execution_state_checkpoint({f"{step}_output": "/out"}, step=step)
    if status is not None:
        sm.end_run(number, status, list(steps), {"receptor": 2, "ligand": 2})
        (Path(sm.job_dir) / "workflow_results.json").write_text(
            json.dumps({"status": status, "services_executed": list(steps), "results": {}}), encoding="utf-8")


def ran_session(tmp_path: Path, recorded: bool = True, **params: Any) -> InteractiveSession:
    """A Session on a Job whose first run, of every Step, completed. Not *recorded*: a Job from
    before the run record."""
    sm = WorkflowStateManager(tmp_path / JOB_ID)
    sm.save_parameters_checkpoint({**PARAMS, **params}, source="initial_parse")
    run(sm)
    if not recorded:
        (Path(sm.job_dir) / "run_record.json").unlink()
    session = InteractiveSession()
    session.activate(JOB_ID, sm, last_results=read(Path(sm.job_dir) / "workflow_results.json"))
    return session


def write_results(root: Path, name: str, ligands=(), proteins=(), affinity: float = -8.0) -> Path:
    """A Job folder with a completed `workflow_results.json` whose preparation Steps list these entries."""
    job = Path(root) / name
    job.mkdir(parents=True)
    results = {
        "prepare_protein": {"status": "ok", "preparation_version": 2, "prepared_proteins": list(proteins)},
        "prepare_ligands": {"status": "ok", "preparation_version": 2, "prepared_ligands": list(ligands)},
        "dock": {"status": "ok", "results": [{"ligand_id": "ATP", "best_affinity": affinity}]},
    }
    (job / "workflow_results.json").write_text(json.dumps({"status": "completed", "results": results}))
    return job


def ligand(ph: Any = 7.4, **fields: Any) -> dict:
    """A prepared-ligand entry as docs/contracts/ligand-preparer.md describes it."""
    return {"id": "ATP", "preparation_version": 2, "conversion_method": "meeko", "charges": "gasteiger",
            "ph_applied": True, "ph_method": "dimorphite-dl", "preparation_params": {"ph": ph}, **fields}


def protein(ph: Any = 7.4, **fields: Any) -> dict:
    """A prepared-receptor entry as docs/contracts/protein-preparer.md describes it."""
    return {"id": "6LU7", "preparation_version": 2, "conversion_method": "meeko_polymer", "charges": "amber",
            "ph_applied": True, "ph_method": "propka", "preparation_params": {"ph": ph}, **fields}
