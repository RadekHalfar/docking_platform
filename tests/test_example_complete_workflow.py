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
