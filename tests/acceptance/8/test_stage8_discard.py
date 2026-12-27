"""Stage 8, removing a Job folder no Step ran in (Stage 7's issue 01): EC5, and EC4's folder.

Hermetic: folders built under tmp by a real `WorkflowStateManager` plus the extra entries each
case names; `ui/core` with a plain `GuiSession` and in-process bridges for the GUI's start.

    python3 -m pytest tests/acceptance/8/test_stage8_discard.py -p no:cacheprovider
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Optional

import pytest
from stage8_support import PARAMS, folder_snapshot, job_dirs

from services.llm_orchestrator import WorkflowStateManager
from ui.core import run_control
from ui.core.form import BOX_FORM_KEYS
from ui.core.state import GuiSession
from ui.worker_cap import WorkerCap

pytestmark = pytest.mark.acceptance

JOB_ID = "job_20261205_000001_disc08"


def _discard(job_dir) -> bool:
    from services.llm_orchestrator.job_cleanup import discard_unstarted_job

    return discard_unstarted_job(job_dir)


def _fresh_job(tmp_path) -> Path:
    """A Job folder as a start leaves it before any Step: the first Parameters checkpoint."""
    sm = WorkflowStateManager(tmp_path / JOB_ID)
    sm.save_parameters_checkpoint(dict(PARAMS), source="initial_parse")
    return sm.job_dir


def test_the_folder_guard_is_re_exported():
    """Design, public interface: `discard_unstarted_job` is re-exported from the package."""
    import services.llm_orchestrator as pkg
    from services.llm_orchestrator.job_cleanup import discard_unstarted_job

    assert pkg.discard_unstarted_job is discard_unstarted_job


# ---------------------------------------------------------------------------
# The allow-list: a folder holding only these entries is removed
# ---------------------------------------------------------------------------

def _plain(job_dir: Path) -> None:
    pass


def _with_draft(job_dir: Path) -> None:
    WorkflowStateManager(job_dir).save_draft_parameters({**PARAMS, "ph": 6.5})


def _with_lock_files(job_dir: Path) -> None:
    (job_dir / ".workflow_manifest.lock").write_text("")
    (job_dir / ".workflow_results.lock").write_text("")


def _with_two_parameter_checkpoints(job_dir: Path) -> None:
    WorkflowStateManager(job_dir).save_parameters_checkpoint({**PARAMS, "ph": 6.5}, source="interactive_update")


ALLOWED = {
    "manifest, parameters, job.log, one rev_<n>_parameters.json": _plain,
    "with draft_parameters.json": _with_draft,
    "with .*.lock files": _with_lock_files,
    "with two rev_<n>_parameters.json": _with_two_parameter_checkpoints,
}


@pytest.mark.parametrize("case", list(ALLOWED))
def test_a_folder_no_step_ran_in_is_removed(tmp_path, case):
    """EC5: "`discard_unstarted_job(job_dir)` removes a Job folder only when every entry in it
    belongs to a Job no Step has run in: `workflow_manifest.json`, `workflow_parameters.json`,
    `draft_parameters.json`, `job.log`, lock files named `.*.lock`, and `checkpoints/` holding
    only `rev_<n>_parameters.json` files.\""""
    job_dir = _fresh_job(tmp_path)
    ALLOWED[case](job_dir)
    assert (job_dir / "workflow_manifest.json").is_file() and (job_dir / "job.log").is_file()

    assert _discard(job_dir) is True
    assert not job_dir.exists()


def test_the_folder_may_be_given_as_a_string(tmp_path):
    """EC5 at the boundary: callers hold the folder as `Path` or `str` (`str(state_manager.job_dir)`)."""
    job_dir = _fresh_job(tmp_path)

    assert _discard(Path(str(job_dir))) is True
    assert not job_dir.exists()


# ---------------------------------------------------------------------------
# Anything else: the folder is kept, unchanged
# ---------------------------------------------------------------------------

def _results(job_dir):
    (job_dir / "workflow_results.json").write_text('{"status": "failed"}')


def _state_checkpoint(job_dir):
    WorkflowStateManager(job_dir).save_execution_state_checkpoint({"protein_file": "/x.pdb"}, step="get_input_files")


def _state_checkpoint_file_only(job_dir):
    (job_dir / "checkpoints" / "rev_000002_state.json").write_text("{}")


def _local(job_dir):
    (job_dir / "local").mkdir()
    (job_dir / "local" / "receptor.pdb").write_text("ATOM\n")


def _docking_results(job_dir):
    (job_dir / "docking_results").mkdir()


def _unknown_file(job_dir):
    (job_dir / "notes.txt").write_text("mine")


def _unknown_file_in_checkpoints(job_dir):
    (job_dir / "checkpoints" / "readme.txt").write_text("mine")


def _folder_in_checkpoints(job_dir):
    (job_dir / "checkpoints" / "rev_000002_parameters.json").mkdir()  # a folder, not a file


def _saved_results(job_dir):
    (job_dir / "saved_results" / "trial").mkdir(parents=True)


def _not_a_lock(job_dir):
    (job_dir / "workflow.lock").write_text("")  # a lock file is named `.*.lock`


REFUSED = {
    "a workflow_results.json": _results,
    "a state checkpoint (written by a Step)": _state_checkpoint,
    "a rev_<n>_state.json alone": _state_checkpoint_file_only,
    "local/": _local,
    "docking_results/": _docking_results,
    "an unknown file": _unknown_file,
    "an unknown file in checkpoints/": _unknown_file_in_checkpoints,
    "a folder named like a parameters checkpoint": _folder_in_checkpoints,
    "saved_results/": _saved_results,
    "a lock-like name without the leading dot": _not_a_lock,
}


@pytest.mark.parametrize("case", list(REFUSED))
def test_a_folder_with_anything_else_is_kept_unchanged(tmp_path, case):
    """EC5: "Anything else (a `workflow_results.json`, a state checkpoint, `local/`,
    `docking_results/`, an unknown file) … returns False and changes nothing.\""""
    job_dir = _fresh_job(tmp_path)
    REFUSED[case](job_dir)
    before = folder_snapshot(job_dir)

    assert _discard(job_dir) is False
    assert folder_snapshot(job_dir) == before


def test_a_folder_that_does_not_exist_returns_false(tmp_path):
    """EC5: "… or a folder that does not exist, returns False and changes nothing.\""""
    missing = tmp_path / "job_20261205_000002_none08"

    assert _discard(missing) is False
    assert not missing.exists()
    assert list(tmp_path.iterdir()) == []


def test_a_file_in_place_of_the_folder_is_kept(tmp_path):
    """EC5, edge: a path that is a file, not a Job folder, is not removed."""
    not_a_folder = tmp_path / JOB_ID
    not_a_folder.write_text("x")

    assert _discard(not_a_folder) is False
    assert not_a_folder.read_text() == "x"


def test_an_oserror_while_removing_is_logged_and_returns_false(tmp_path, monkeypatch, caplog):
    """EC5: "An `OSError` while removing is logged and returns False." (`rmtree` patched, as the
    design's test seam says: a permission error on the shared volume.)"""
    from services.llm_orchestrator import job_cleanup

    job_dir = _fresh_job(tmp_path)

    def refuse(*_a, **_k):
        raise PermissionError(13, "Permission denied", str(job_dir))

    monkeypatch.setattr(shutil, "rmtree", refuse)
    if hasattr(job_cleanup, "rmtree"):
        monkeypatch.setattr(job_cleanup, "rmtree", refuse)
    caplog.set_level(logging.DEBUG)

    assert _discard(job_dir) is False
    assert any(r.levelno >= logging.WARNING for r in caplog.records)


# ---------------------------------------------------------------------------
# The GUI's run_docking: a failed start leaves no folder (Stage 7's issue 01)
# ---------------------------------------------------------------------------

class _Bridge:
    def __init__(self, start_error: Optional[BaseException]):
        self._start_error = start_error
        self.started_with = None

    def start_workflow(self, *args, **kwargs):
        if self._start_error is not None:
            raise self._start_error
        self.started_with = (args, kwargs)

    def is_running(self):
        return self.started_with is not None

    def request_stop(self):
        pass

    def stop_requested(self):
        return False

    def get_log_lines(self):
        return []

    def get_result(self):
        return None

    def get_error(self):
        return None


def _rcsb_form(state) -> None:
    state.form.update(input_mode="rcsb", param_protein_id="6LU7", param_ligand_ids_text="ATP")
    for key, value in zip(BOX_FORM_KEYS, ("1", "2", "3", "20", "20", "20"), strict=True):
        state.form[key] = value


@pytest.mark.parametrize("error", [RuntimeError("can't start new thread"), OSError("no space left")])
def test_a_gui_run_whose_start_fails_leaves_no_job_folder(tmp_path, error):
    """EC5: "The GUI's `run_docking` calls it when the start fails, so a failed GUI start leaves no
    folder; Stage 7's EC9 (the GUI state is as before) still holds." The
    defect this guards against (Stage 7's issue 01): the folder stays with its one checkpoint."""
    output_base = tmp_path / "out"
    output_base.mkdir()
    state = GuiSession(worker_cap=WorkerCap(10, "compose"))
    _rcsb_form(state)

    outcome = run_control.run_docking(state, output_base, lambda: _Bridge(error))

    assert outcome.error
    assert job_dirs(output_base) == []
    assert state.job_id is None and not state.interactive_session.has_active_job()


def test_a_gui_run_that_starts_keeps_its_job_folder(tmp_path):
    """EC5, the other side: a start that succeeds keeps the new Job folder."""
    output_base = tmp_path / "out"
    output_base.mkdir()
    state = GuiSession(worker_cap=WorkerCap(10, "compose"))
    _rcsb_form(state)

    outcome = run_control.run_docking(state, output_base, lambda: _Bridge(None))

    assert outcome.error is None
    assert job_dirs(output_base) == [state.job_id]
