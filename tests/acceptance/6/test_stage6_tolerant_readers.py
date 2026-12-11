"""Exit criterion: "The five tolerant readers (`orchestrator` results merge,
`ui/core/sessions.load_workflow_results`, `ui/core/results_view`, `ui/job_history`,
`ui/settings`) behave as before on a corrupt file (`None`, now with a logged warning)."

The orchestrator is built by `harness.orchestrator` on a Tool fake (`harness.fake_tools`), so
its download call reaches the fake instead of a service.

    python3 -m pytest tests/acceptance/6/test_stage6_tolerant_readers.py -p no:cacheprovider
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from tests import harness

pytestmark = pytest.mark.acceptance

CORRUPT = b'{"status": "completed", "results": {'
JOB_ID = "job_20261204_000003_cccccc"


def _warned_about(caplog, path: Path) -> bool:
    return any(r.levelno == logging.WARNING and path.name in r.getMessage() for r in caplog.records)


def test_the_results_merge_ignores_a_corrupt_results_file_and_warns(tmp_path, caplog):
    """The orchestrator's merge treats a corrupt `workflow_results.json` as nothing to merge:
    the run's own results are written, nothing raises, and a warning names the file."""
    job_dir = tmp_path / JOB_ID
    job_dir.mkdir()
    results_file = job_dir / "workflow_results.json"
    results_file.write_bytes(CORRUPT)
    tools = harness.fake_tools({"download_structures": lambda arguments: {
        "protein_path": "/app/6lu7.pdb", "ligand_paths": ["/app/ATP.sdf"]}})
    orchestrator = harness.orchestrator(tmp_path, tools)
    workflow = {"services": ["get_input_files"],
                "parameters": {"protein_id": "6lu7", "ligand_ids": ["ATP"],
                               "formats": {"protein": "pdb", "ligand": "sdf"}}}

    with caplog.at_level(logging.WARNING):
        results = orchestrator.execute_workflow(workflow, job_id=JOB_ID)

    saved = json.loads(results_file.read_text())
    assert saved["services_executed"] == ["get_input_files"] == results["services_executed"]
    assert saved["results"]["get_input_files"]["protein_path"] == "/app/6lu7.pdb"
    assert _warned_about(caplog, results_file)


def test_load_workflow_results_returns_none_for_a_corrupt_file_and_warns(tmp_path, caplog):
    from ui.core.sessions import load_workflow_results

    (tmp_path / JOB_ID).mkdir()
    results_file = tmp_path / JOB_ID / "workflow_results.json"
    results_file.write_bytes(CORRUPT)

    with caplog.at_level(logging.WARNING):
        assert load_workflow_results(tmp_path, JOB_ID) is None
    assert _warned_about(caplog, results_file)
    assert load_workflow_results(tmp_path, "job_missing") is None


def test_read_docking_progress_returns_none_for_a_corrupt_file_and_warns(tmp_path, caplog):
    from ui.core.results_view import read_docking_progress

    docking = tmp_path / JOB_ID / "docking_results"
    docking.mkdir(parents=True)
    progress = docking / "docking_progress.json"  # a Job folder from before run ids
    progress.write_bytes(CORRUPT)

    with caplog.at_level(logging.WARNING):
        assert read_docking_progress(tmp_path, JOB_ID) is None
    assert _warned_about(caplog, progress)


def test_the_session_listing_never_lists_a_corrupt_results_file_as_completed_and_warns(tmp_path, caplog):
    """The listing does not raise, keeps the good Session, never counts the corrupt one as
    completed, and warns naming the file. The corrupt Session may be left out or listed among
    the failed (Stage 6b EC7: `damaged: True`, so the owner can see and delete it)."""
    from ui.job_history import list_completed_and_failed_jobs

    good = tmp_path / "job_20261204_000004_dddddd"
    good.mkdir()
    (good / "workflow_results.json").write_text(json.dumps({"status": "completed", "results": {}}))
    bad = tmp_path / JOB_ID
    bad.mkdir()
    (bad / "workflow_results.json").write_bytes(CORRUPT)

    with caplog.at_level(logging.WARNING):
        completed, failed = list_completed_and_failed_jobs(str(tmp_path))

    assert [job["job_id"] for job in completed] == [good.name]
    for job in failed:  # only the corrupt Session, and only when marked damaged
        assert job["job_id"] == bad.name
        assert job.get("damaged") is True
    assert _warned_about(caplog, bad / "workflow_results.json")


def test_load_settings_falls_back_to_the_defaults_for_a_corrupt_file_and_warns(tmp_path, caplog, monkeypatch):
    import ui.settings as settings

    for name in ("LLM_PROVIDER", "LLM_MODEL", "LLM_ENDPOINT", "LLM_API_KEY", "LLM_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    good = tmp_path / "good_settings.json"
    monkeypatch.setattr(settings, "SETTINGS_FILE", good)
    defaults = settings.load_settings()  # no file: the defaults
    corrupt = tmp_path / "settings.json"
    corrupt.write_bytes(b'{"provider": "openai", "model": ')
    monkeypatch.setattr(settings, "SETTINGS_FILE", corrupt)

    with caplog.at_level(logging.WARNING):
        loaded = settings.load_settings()

    assert loaded == defaults
    assert _warned_about(caplog, corrupt)
