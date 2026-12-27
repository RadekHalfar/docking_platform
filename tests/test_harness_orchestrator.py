"""tests/harness's `orchestrator`: a Job in a test's folder keeps its own paths."""

from __future__ import annotations

from tests import harness


def test_a_job_keeps_its_paths_when_the_process_starts_in_the_tests_folder(tmp_path, monkeypatch):
    """The orchestrator maps paths under its workspace to the containers' `/app`. A test process
    started in its own temp folder must not make that folder the workspace: the fake Tool services
    would write to `/app`, outside the test's folder."""
    monkeypatch.chdir(tmp_path)
    built = harness.orchestrator(tmp_path / "out", harness.fake_tools())

    downloads = tmp_path / "out" / "job_x" / "downloads"

    assert built.normalize_path(str(downloads)) == downloads.resolve().as_posix()
