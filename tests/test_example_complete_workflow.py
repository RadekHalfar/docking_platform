"""`example_complete_workflow.require_success`: which Tool results let the workflow go on."""
import pytest

import example_complete_workflow as workflow


@pytest.mark.parametrize("status", ["ok", "partial"])
def test_an_ok_or_partial_result_is_returned_as_it_is(status):
    result = {"status": status, "prepared_ligands": []}

    assert workflow.require_success("prepare ligands", result) is result


def test_a_failed_result_names_the_step_status_and_errors():
    result = {"status": "failed", "errors": [{"ligand": "ATP", "error": "bad SDF"}]}

    with pytest.raises(workflow.WorkflowFailed) as caught:
        workflow.require_success("prepare ligands", result)

    assert str(caught.value) == "prepare ligands: status 'failed' ({'ligand': 'ATP', 'error': 'bad SDF'})"


def test_a_result_without_status_fails_without_an_error_list():
    with pytest.raises(workflow.WorkflowFailed) as caught:
        workflow.require_success("run docking", {})

    assert str(caught.value) == "run docking: status None"


def test_several_errors_are_joined_and_failed_ligands_count_as_errors():
    with pytest.raises(workflow.WorkflowFailed) as caught:
        workflow.require_success("run docking", {"status": "failed", "failed_ligands": ["ATP", "HEM"]})

    assert str(caught.value) == "run docking: status 'failed' (ATP; HEM)"


@pytest.mark.parametrize("raised, code", [
    (None, 0),
    (workflow.requests.exceptions.ConnectionError("refused"), 1),
    (workflow.WorkflowFailed("prepare ligands: status 'failed'"), 1),
    (RuntimeError("Tool execution failed"), 1),
])
def test_run_exits_0_only_when_main_completes(raised, code, monkeypatch, capsys):
    def main():
        if raised is not None:
            raise raised
    monkeypatch.setattr(workflow, "main", main)

    assert workflow.run() == code


def test_run_names_the_step_that_failed(monkeypatch, capsys):
    def main():
        raise workflow.WorkflowFailed("prepare ligands: status 'failed'")
    monkeypatch.setattr(workflow, "main", main)

    workflow.run()

    assert "Workflow failed at prepare ligands: status 'failed'" in capsys.readouterr().out


@pytest.mark.parametrize("raised, printed", [
    (workflow.requests.exceptions.ConnectionError("refused"),
     "\n❌ Error: Could not connect to MCP server\n"
     "   Start the stack (docker compose up -d), or set MCP_*_URL to where the services run.\n"),
    (RuntimeError("Tool execution failed"), "\n❌ Error: Tool execution failed\n"),
])
def test_run_says_why_it_failed(raised, printed, monkeypatch, capsys):
    def main():
        raise raised
    monkeypatch.setattr(workflow, "main", main)

    workflow.run()

    assert capsys.readouterr().out == printed


def test_convert_poses_sends_the_poses_and_returns_a_usable_result():
    calls = []

    def call(url, tool, arguments, secret):
        calls.append((url, tool, arguments, secret))
        return {"status": "partial", "converted": [], "errors": []}

    result = workflow.convert_poses(call, "http://lp", [{"ligand_id": "ATP"}], "/app/x/visualization", "s")

    assert result["status"] == "partial"
    assert calls == [("http://lp", "convert_docked_poses",
                      {"pose_results": [{"ligand_id": "ATP"}], "output_dir": "/app/x/visualization"}, "s")]


def test_a_failed_conversion_stops_the_workflow():
    def call(url, tool, arguments, secret):
        return {"status": "failed", "errors": [{"ligand_id": "ATP", "error": "no poses"}]}

    with pytest.raises(workflow.WorkflowFailed) as caught:
        workflow.convert_poses(call, "http://lp", [], "/out", "s")

    assert str(caught.value) == "convert docked poses: status 'failed' ({'ligand_id': 'ATP', 'error': 'no poses'})"
