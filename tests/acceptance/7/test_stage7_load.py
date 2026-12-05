"""Stage 7, Load view only (R0-32): EC10 at `ui/core`.

Hermetic: Job folders in a tmp `output_base`, as the Sessions listing hands them to Load.

    python3 -m pytest tests/acceptance/7/test_stage7_load.py -p no:cacheprovider
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from stage7_support import Factory, job_dirs, new_state, rcsb_form

from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager
from ui.core import run_control, sessions
from ui.core.state import GREETING_MESSAGE

pytestmark = pytest.mark.acceptance

ACTIVE_ID = "job_20261205_000001_active"
PREP_ID = "job_20261205_000002_prep02"
MIXED_CLI_ID = "job_20261205_000003_mixcli"
BOX = {"center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}


@pytest.fixture
def output_base(tmp_path):
    base = tmp_path / "out"
    base.mkdir()
    return base


def _job(output_base: Path, job_id: str) -> dict:
    return {"job_id": job_id, "job_dir": str(output_base / job_id), "job_name": ""}


def _write_results(output_base: Path, job_id: str) -> None:
    job_dir = output_base / job_id
    job_dir.mkdir(exist_ok=True)
    (job_dir / "workflow_results.json").write_text(json.dumps(
        {"status": "completed", "services_executed": ["get_input_files", "prepare_protein"], "results": {}}
    ))


def _with_parameters(output_base: Path, job_id: str, params: dict) -> None:
    WorkflowStateManager(output_base / job_id).save_parameters_checkpoint(params, source="initial_parse")
    _write_results(output_base, job_id)


def _folder_contents(folder: Path) -> dict:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def _state_on_an_active_session(output_base: Path):
    """A GUI on an active Session, with a form the user has edited since."""
    _with_parameters(output_base, ACTIVE_ID, {"protein_id": "6lu7", "ligand_ids": ["ATP"], **BOX})
    state = new_state()
    state.form["input_mode"] = "rcsb"
    sessions.resume_session(state, _job(output_base, ACTIVE_ID), output_base)
    assert state.job_id == ACTIVE_ID
    state.form["param_center_x"] = "42"
    return state


def _prep_job(output_base: Path) -> None:
    """A box-picker prep Job: results, no draft and no checkpoint."""
    _write_results(output_base, PREP_ID)


def _mixed_cli_job(output_base: Path) -> None:
    """A Job whose Parameters no input mode can show (a CLI Job with a Protein ID and a file)."""
    _with_parameters(output_base, MIXED_CLI_ID, {
        "protein_id": "6lu7", "protein_file": "/data/receptor.pdb", "ligand_ids": ["ATP"], **BOX,
    })


@pytest.mark.parametrize(("make", "job_id"), [(_prep_job, PREP_ID), (_mixed_cli_job, MIXED_CLI_ID)],
                         ids=["no-saved-parameters", "no-input-mode-fits"])
def test_a_job_without_showable_parameters_loads_view_only(output_base, make, job_id):
    """EC10: `resume_session` returns False; "The state is left as after New Session (`job_id`
    None, no active session, form unchanged), `viewed_job_id` is the loaded Job, and a reply says
    why it cannot be redocked"."""
    state = _state_on_an_active_session(output_base)
    make(output_base)
    form_before = copy.deepcopy(state.form)
    params_before = copy.deepcopy(state.params)

    loaded = sessions.resume_session(state, _job(output_base, job_id), output_base)

    assert loaded is False
    assert state.job_id is None
    assert not state.interactive_session.has_active_job()
    assert state.viewed_job_id == job_id
    assert state.form == form_before
    assert state.params == params_before
    assert state.bridge is None and state.pending_rerun is None
    last = state.messages[-1]
    assert last["role"] == "assistant" and last["content"] != GREETING_MESSAGE["content"]


@pytest.mark.parametrize(("make", "job_id"), [(_prep_job, PREP_ID), (_mixed_cli_job, MIXED_CLI_ID)],
                         ids=["no-saved-parameters", "no-input-mode-fits"])
def test_a_run_after_a_view_only_load_starts_a_new_job(output_base, make, job_id):
    """EC10: "A following Run starts a new Job and writes nothing into the loaded Job's folder"."""
    state = new_state()
    make(output_base)
    assert sessions.resume_session(state, _job(output_base, job_id), output_base) is False
    loaded_folder = output_base / job_id
    contents = _folder_contents(loaded_folder)
    factory = Factory()
    rcsb_form(state)

    outcome = run_control.run_docking(state, output_base, factory)

    assert outcome.error is None, outcome
    assert len(factory.started) == 1
    assert state.job_id not in (None, job_id)
    assert state.pending_rerun is None
    assert factory.started[0].started_with[0][1] == state.job_id  # start_workflow(workflow, job_id, ...)
    assert _folder_contents(loaded_folder) == contents
    assert job_id in job_dirs(output_base) and state.job_id in job_dirs(output_base)


def test_a_job_with_showable_parameters_still_resumes(output_base):
    """EC10 (edge): the view-only rule leaves an ordinary Load as it was: True, and active."""
    _with_parameters(output_base, ACTIVE_ID, {"protein_id": "6lu7", "ligand_ids": ["ATP"], **BOX})
    state = new_state()

    assert sessions.resume_session(state, _job(output_base, ACTIVE_ID), output_base) is True
    assert state.job_id == ACTIVE_ID
    assert state.interactive_session.has_active_job()
