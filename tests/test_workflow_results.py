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


# ---------------------------------------------------------------------------
# earlier_steps: the Steps with a result already in the Job
# ---------------------------------------------------------------------------

def test_the_earlier_steps_are_the_steps_holding_a_result(tmp_path):
    from services.llm_orchestrator.workflow_results import earlier_steps

    _write(tmp_path / "job", json.dumps(STORED))

    assert earlier_steps(tmp_path / "job") == {"dock"}


@pytest.mark.parametrize("content", [None, "{not json", "folder", json.dumps({"results": ["dock"]}),
                                     json.dumps({"status": "completed"})],
                         ids=["missing", "corrupt", "a_folder", "results_not_an_object", "no_results"])
def test_a_job_without_usable_results_has_no_earlier_steps(tmp_path, content):
    from services.llm_orchestrator.workflow_results import earlier_steps

    job = tmp_path / "job"
    job.mkdir()
    if content == "folder":
        results_path(job).mkdir()
    elif content is not None:
        _write(job, content)

    assert earlier_steps(job) == frozenset()


# ---------------------------------------------------------------------------
# merge_results: a run's results written over the Job's earlier ones
# ---------------------------------------------------------------------------

STEPS = ["get_input_files", "dock", "visualize"]


def _run(executed, results, job_name=""):
    return {"job_id": "job", "job_name": job_name, "status": "completed",
            "services_executed": list(executed), "results": dict(results), "errors": []}


def test_a_run_over_an_empty_job_is_written_as_it_is(tmp_path):
    from services.llm_orchestrator.workflow_results import merge_results

    (tmp_path / "job").mkdir()
    run = _run(["dock"], {"dock": {"n": 1}})

    written = merge_results(tmp_path / "job", run, ["dock"], STEPS)

    assert written == run
    assert json.loads(results_path(tmp_path / "job").read_text(encoding="utf-8")) == run


def test_the_runs_own_job_name_wins_over_the_earlier_one_and_an_empty_one_keeps_it(tmp_path):
    from services.llm_orchestrator.workflow_results import merge_results

    _write(tmp_path / "job", json.dumps(_run(["dock"], {"dock": {}}, job_name="old")))

    assert merge_results(tmp_path / "job", _run(["dock"], {"dock": {}}, job_name="new"), ["dock"], STEPS)["job_name"] == "new"
    assert merge_results(tmp_path / "job", _run(["dock"], {"dock": {}}), ["dock"], STEPS)["job_name"] == "new"


def test_an_earlier_file_without_results_merges_as_none(tmp_path):
    from services.llm_orchestrator.workflow_results import merge_results

    _write(tmp_path / "job", json.dumps({"job_id": "job", "services_executed": ["get_input_files"]}))

    written = merge_results(tmp_path / "job", _run(["dock"], {"dock": {"n": 2}}), ["dock"], STEPS)

    assert written["results"] == {"dock": {"n": 2}}
    assert written["services_executed"] == ["get_input_files", "dock"]



@pytest.mark.parametrize("earlier", [
    {"job_id": "job", "results": None, "services_executed": None},
    {"job_id": "job", "results": ["dock"], "services_executed": "dock"},
], ids=["nulls", "wrong-types"])
def test_an_earlier_file_of_the_wrong_shape_merges_as_none(tmp_path, earlier):
    """R9-17: the readers tolerate these shapes; the writer raised TypeError after every Step ran,
    leaving the run record at running."""
    from services.llm_orchestrator.workflow_results import merge_results

    _write(tmp_path / "job", json.dumps(earlier))

    written = merge_results(tmp_path / "job", _run(["dock"], {"dock": {"n": 2}}), ["dock"], STEPS)

    assert written["results"] == {"dock": {"n": 2}}
    assert written["services_executed"] == ["dock"]

def test_a_step_asked_for_but_not_finished_loses_its_earlier_result_and_needs_none(tmp_path):
    from services.llm_orchestrator.workflow_results import merge_results

    _write(tmp_path / "job", json.dumps(_run(["get_input_files", "dock"],
                                             {"get_input_files": {"n": 1}, "dock": {"n": 1}})))
    failed = {**_run([], {}), "status": "failed"}

    written = merge_results(tmp_path / "job", failed, ["dock", "visualize"], STEPS)

    assert written["results"] == {"get_input_files": {"n": 1}}
    assert written["services_executed"] == ["get_input_files"]
