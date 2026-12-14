"""`read_results`: the one reader of a Job's `workflow_results.json`."""

from __future__ import annotations

import json
import logging

import pytest

from common.file_io import CorruptJsonError
from services.llm_orchestrator.workflow_results import read_results, results_path

STORED = {
    "job_id": "job_20261214_120000_s14ex1",
    "status": "completed",
    "services_executed": ["get_input_files", "dock"],
    "results": {"dock": {"status": "ok", "results": [{"ligand_id": "MK1"}]}},
}


def _write(job_dir, text):
    job_dir.mkdir(exist_ok=True)
    results_path(job_dir).write_text(text, encoding="utf-8")


def test_the_fields_come_from_the_file(tmp_path):
    _write(tmp_path / "job", json.dumps(STORED))

    results = read_results(tmp_path / "job", strict=True)

    assert results.job_id == "job_20261214_120000_s14ex1"
    assert results.status == "completed"
    assert results.services_executed == ("get_input_files", "dock")


def test_a_steps_result_is_the_stored_one_and_none_for_a_step_not_run(tmp_path):
    _write(tmp_path / "job", json.dumps(STORED))

    results = read_results(tmp_path / "job", strict=True)

    assert results.step_result("dock") == {"status": "ok", "results": [{"ligand_id": "MK1"}]}
    assert results.step_result("visualize") is None


def test_a_file_with_no_results_has_no_step_result_and_no_steps(tmp_path):
    _write(tmp_path / "job", json.dumps({"status": "failed"}))

    results = read_results(tmp_path / "job", strict=True)

    assert results.step_result("dock") is None
    assert results.services_executed == ()
    assert results.job_id is None


def test_no_file_reads_as_none(tmp_path):
    assert read_results(tmp_path, strict=True) is None


def test_a_damaged_file_raises_when_strict(tmp_path):
    _write(tmp_path / "job", "{not json")

    with pytest.raises(CorruptJsonError):
        read_results(tmp_path / "job", strict=True)


def test_a_damaged_file_is_logged_with_its_error_and_read_as_none_when_not_strict(tmp_path, caplog):
    _write(tmp_path / "job", "{not json")

    with caplog.at_level(logging.WARNING, logger="services.llm_orchestrator.workflow_results"):
        assert read_results(tmp_path / "job", strict=False) is None

    assert len(caplog.records) == 1
    message = caplog.records[0].getMessage()
    assert message.startswith("Ignoring unusable JSON file ")
    assert "workflow_results.json" in message
