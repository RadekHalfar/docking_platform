"""Exit criterion "Front ends": the GUI's Load (`ui.core.sessions.resume_session`) and the CLI's
`show history`/`undo` report a manifest they cannot trust and change nothing.

The NiceGUI half ("the Sessions tab shows 'Could not load <job id>: …'") is in
`test_stage6_gui_load.py`, which runs in the GUI tier.

    python3 -m pytest tests/acceptance/6/test_stage6_front_ends.py -p no:cacheprovider
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from stage6_support import CORRUPT_MANIFESTS, MANIFEST, diff_snapshots, make_job, snapshot

pytestmark = pytest.mark.acceptance

JOB_A = "job_20261204_000001_aaaaaa"
JOB_B = "job_20261204_000002_bbbbbb"


def _completed(job_dir: Path) -> dict:
    make_job(job_dir)
    (job_dir / "workflow_results.json").write_text(json.dumps(
        {"status": "completed", "job_name": job_dir.name[-6:], "services_executed": ["dock"]}))
    return {"job_id": job_dir.name, "job_dir": str(job_dir), "job_name": job_dir.name[-6:]}


def _gui_state():
    from ui.core.state import GuiSession
    from ui.worker_cap import WorkerCap

    return GuiSession(worker_cap=WorkerCap(10, "compose"))


def _observable(state) -> dict:
    session = state.interactive_session
    return {
        "viewed_job_id": state.viewed_job_id,
        "job_id": state.job_id,
        "job_name": state.job_name,
        "active_session_job": session.job_id,
        "active_state_manager": id(session.state_manager),
        "params": copy.deepcopy(state.params),
        "form": copy.deepcopy(state.form),
    }


# ---------------------------------------------------------------------------
# GUI Load
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("case", ["truncated_mid_object", "zero_bytes"])
def test_loading_a_job_with_a_corrupt_manifest_raises_and_keeps_the_gui_state(tmp_path, case):
    """EC "Front ends": "`ui.core.sessions.resume_session` on a Job with a corrupt manifest
    raises `CorruptJsonError` and leaves the GUI state unchanged (viewed Job, active Session,
    form Parameters)"; the Job folder is not written either."""
    from common.file_io import CorruptJsonError
    from ui.core import sessions

    state = _gui_state()
    job_a = _completed(tmp_path / JOB_A)
    sessions.resume_session(state, job_a, tmp_path)
    assert state.viewed_job_id == JOB_A and state.interactive_session.job_id == JOB_A

    job_b = _completed(tmp_path / JOB_B)
    (tmp_path / JOB_B / MANIFEST).write_bytes(CORRUPT_MANIFESTS[case])
    gui_before = _observable(state)
    folder_before = snapshot(tmp_path / JOB_B)

    with pytest.raises(CorruptJsonError) as caught:
        sessions.resume_session(state, job_b, tmp_path)

    assert MANIFEST in str(caught.value)
    assert _observable(state) == gui_before
    assert not diff_snapshots(folder_before, snapshot(tmp_path / JOB_B))


def test_the_load_error_is_one_the_sessions_tab_already_catches(tmp_path):
    """EC "Front ends": the Sessions tab reports a refused Load "through its existing handler",
    which catches `(OSError, ValueError)` — so every refusal must be one of those."""
    from services.llm_orchestrator.workflow_state_manager import ManifestMissingError
    from ui.core import sessions

    state = _gui_state()
    unreadable = _completed(tmp_path / JOB_A)
    (tmp_path / JOB_A / MANIFEST).unlink()
    (tmp_path / JOB_A / MANIFEST).mkdir()
    missing = _completed(tmp_path / JOB_B)
    (tmp_path / JOB_B / MANIFEST).unlink()

    with pytest.raises((OSError, ValueError)):
        sessions.resume_session(state, unreadable, tmp_path)
    with pytest.raises(ManifestMissingError):
        sessions.resume_session(state, missing, tmp_path)
    assert state.viewed_job_id is None and state.interactive_session.job_id is None


# ---------------------------------------------------------------------------
# CLI show history / undo
# ---------------------------------------------------------------------------

def _cli_session(job_dir: Path):
    from services.llm_orchestrator import InteractiveSession

    session = InteractiveSession()
    session.activate(job_dir.name, make_job(job_dir), last_results={"status": "completed"})
    return session


def _one_error_line(out: str, job_dir: Path) -> str:
    lines = [line for line in out.splitlines() if line.strip()]
    assert len(lines) == 1, f"expected one line, got: {lines}"
    line = lines[0]
    assert line.startswith("❌"), line
    assert MANIFEST in line and job_dir.name in line, f"the line does not name the manifest path: {line}"
    return line


@pytest.mark.parametrize("case", ["truncated_mid_object", "json_list"])
def test_show_history_on_a_corrupt_manifest_prints_one_error_line(tmp_path, capsys, case):
    """EC "Front ends": "The CLI's `show history` … on an active Job whose manifest is corrupt
    print[s] one line starting `❌` that names the manifest path, and write[s] nothing"."""
    import nlp_orchestrator as cli

    job_dir = tmp_path / JOB_A
    session = _cli_session(job_dir)
    (job_dir / MANIFEST).write_bytes(CORRUPT_MANIFESTS[case])
    before = snapshot(job_dir)
    capsys.readouterr()

    cli._handle_show_history(session)

    _one_error_line(capsys.readouterr().out, job_dir)
    assert not diff_snapshots(before, snapshot(job_dir))


@pytest.mark.parametrize("case", ["truncated_mid_object", "json_list"])
def test_undo_on_a_corrupt_manifest_prints_one_error_line_and_writes_nothing(tmp_path, capsys, case):
    """EC "Front ends": "… and `undo` on an active Job whose manifest is corrupt print one line
    starting `❌` that names the manifest path, and write nothing"; nothing is restored."""
    import nlp_orchestrator as cli

    job_dir = tmp_path / JOB_A
    session = _cli_session(job_dir)
    (job_dir / MANIFEST).write_bytes(CORRUPT_MANIFESTS[case])
    before = snapshot(job_dir)
    pending_before = set(session.pending_changed_params)
    capsys.readouterr()

    restored = cli._handle_undo_revision("1", session)

    assert restored is False
    _one_error_line(capsys.readouterr().out, job_dir)
    assert not diff_snapshots(before, snapshot(job_dir))
    assert session.pending_changed_params == pending_before


def test_show_history_and_undo_report_a_missing_manifest_beside_checkpoints(tmp_path, capsys):
    """Design ("Front ends"): the handlers also catch `ManifestMissingError` and print the
    same `❌ Cannot read the revision history: …` line."""
    import nlp_orchestrator as cli

    job_dir = tmp_path / JOB_A
    session = _cli_session(job_dir)
    (job_dir / MANIFEST).unlink()
    before = snapshot(job_dir)
    capsys.readouterr()

    cli._handle_show_history(session)
    history_lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert cli._handle_undo_revision("1", session) is False
    undo_lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]

    for lines in (history_lines, undo_lines):
        assert len(lines) == 1 and lines[0].startswith("❌ Cannot read the revision history"), lines
    assert not diff_snapshots(before, snapshot(job_dir))
