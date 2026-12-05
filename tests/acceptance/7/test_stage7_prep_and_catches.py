"""Stage 7, prep and catches (R0-69, R0-71): EC11 and EC12 at `ui/core`.

Hermetic: a plain `GuiSession`, recording bridges, a tmp `output_base`. A programming error in
validation is made by patching `WorkflowParser.validate_workflow` on the class, which reaches the
client's parser and any parser the prep makes for itself.

    python3 -m pytest tests/acceptance/7/test_stage7_prep_and_catches.py -p no:cacheprovider
"""

from __future__ import annotations

import copy
import logging

import pytest
from stage7_support import Factory, new_state, rcsb_form, run_parameters

from services.llm_orchestrator.workflow_definition import WORKFLOW_STEPS
from services.llm_orchestrator.workflow_parser import WorkflowParser
from ui.core import box_picker, chat, run_control, sessions

pytestmark = pytest.mark.acceptance


@pytest.fixture
def output_base(tmp_path):
    base = tmp_path / "out"
    base.mkdir()
    return base


@pytest.fixture
def factory():
    return Factory()


def _raising(exc):
    def validate_workflow(self, parsed):
        raise exc

    return validate_workflow


# ---------------------------------------------------------------------------
# EC11
# ---------------------------------------------------------------------------

def test_prep_leaves_the_parser_and_the_parameters_unchanged(output_base, factory):
    """EC11: "Starting the box picker's prep leaves `state.parser.parsed_workflow` and
    `state.params` unchanged, so a chat follow-up still reports a missing Docking box"."""
    state = new_state()
    state.form.update(input_mode="rcsb", param_protein_id="6lu7", param_ligand_ids_text="ATP")
    state.params.update(protein_id="6lu7", ligand_ids=["ATP"])
    # What a chat message left: a Workflow still missing its Docking box.
    state.parser.validate_workflow({"services": list(WORKFLOW_STEPS), "parameters": dict(state.params)})
    workflow = state.parser.parsed_workflow
    workflow_before = copy.deepcopy(workflow)
    assert {"center", "box_size"} <= set(workflow["missing_required"])
    params_before = copy.deepcopy(state.params)

    started, message, _severity = box_picker.start_box_picker_prep(state, output_base, factory)

    assert started is True, message
    assert run_parameters(factory.started[-1])["protein_id"] == "6lu7"
    assert state.parser.parsed_workflow is workflow
    assert workflow == workflow_before
    assert {"center", "box_size"} <= set(state.parser.parsed_workflow["missing_required"])
    assert state.params == params_before


@pytest.mark.parametrize(("key", "value"), [
    ("param_ph", "neutral"), ("param_ph", ""), ("param_center_y", ""), ("param_box_x", "big"),
    ("param_exhaustiveness", ""),
])
def test_prep_needs_only_a_protein_source(output_base, factory, key, value):
    """EC11: "Prep needs only a protein source: an invalid pH or Docking box field does not refuse
    it"."""
    state = new_state()
    rcsb_form(state, protein="6lu7")
    state.form[key] = value

    started, message, _severity = box_picker.start_box_picker_prep(state, output_base, factory)

    assert started is True, message
    assert len(factory.started) == 1


# ---------------------------------------------------------------------------
# EC12
# ---------------------------------------------------------------------------

def test_run_docking_reports_a_validation_value_error(monkeypatch, output_base, factory):
    """EC12: "a `ValueError` from validation shows "Validation error: …""."""
    monkeypatch.setattr(WorkflowParser, "validate_workflow", _raising(ValueError("bad workflow")))
    state = new_state()
    rcsb_form(state)

    outcome = run_control.run_docking(state, output_base, factory)

    assert outcome.error == "Validation error: bad workflow"
    assert factory.made == []


def test_run_docking_lets_a_programming_error_propagate(monkeypatch, output_base, factory):
    """EC12: "a programming error (for example a `TypeError`) propagates and is not reported as a
    validation error"."""
    monkeypatch.setattr(WorkflowParser, "validate_workflow", _raising(TypeError("a bug")))
    state = new_state()
    rcsb_form(state)

    with pytest.raises(TypeError, match="a bug"):
        run_control.run_docking(state, output_base, factory)
    assert factory.made == []


def test_prep_reports_a_validation_value_error(monkeypatch, output_base, factory):
    """EC12, `start_box_picker_prep`: a `ValueError` shows "Validation error: …"."""
    monkeypatch.setattr(WorkflowParser, "validate_workflow", _raising(ValueError("bad workflow")))
    state = new_state()
    rcsb_form(state)

    started, message, severity = box_picker.start_box_picker_prep(state, output_base, factory)

    assert started is False
    assert message == "Validation error: bad workflow"
    assert severity == "error"
    assert factory.made == []


def test_prep_lets_a_programming_error_propagate(monkeypatch, output_base, factory):
    """EC12, `start_box_picker_prep`: a `TypeError` propagates."""
    monkeypatch.setattr(WorkflowParser, "validate_workflow", _raising(TypeError("a bug")))
    state = new_state()
    rcsb_form(state)

    with pytest.raises(TypeError, match="a bug"):
        box_picker.start_box_picker_prep(state, output_base, factory)
    assert factory.made == []


@pytest.mark.parametrize("exc", [OSError("disk full"), ValueError("not a results file")])
def test_rename_reports_os_and_value_errors(monkeypatch, tmp_path, exc):
    """EC12: "In `rename_session_file`, an `OSError` or `ValueError` gives "Rename failed: …""."""
    def rename_job(job_dir, new_name):
        raise exc

    monkeypatch.setattr(sessions, "rename_job", rename_job)

    error = sessions.rename_session_file({"job_id": "j", "job_dir": str(tmp_path)}, "new")

    assert error == f"Rename failed: {exc}"


def test_rename_of_a_job_without_results_reports_it(tmp_path):
    """EC12 (edge): the real `rename_job`'s `FileNotFoundError` is an `OSError`: reported."""
    error = sessions.rename_session_file({"job_id": "j", "job_dir": str(tmp_path)}, "new")

    assert error is not None and error.startswith("Rename failed: ")


def test_rename_lets_any_other_exception_propagate(monkeypatch, tmp_path):
    """EC12: "… and any other exception propagates"."""
    def rename_job(job_dir, new_name):
        raise KeyError("a bug")

    monkeypatch.setattr(sessions, "rename_job", rename_job)

    with pytest.raises(KeyError):
        sessions.rename_session_file({"job_id": "j", "job_dir": str(tmp_path)}, "new")


@pytest.mark.parametrize("exc", [ValueError("no JSON in the reply"), TypeError("a bug")])
def test_parse_failed_logs_the_exception_with_its_traceback(caplog, exc):
    """EC12: "`chat.parse_failed` logs the exception with its traceback", and keeps its reply.
    Called inside the handler, as the chat drawer does."""
    caplog.set_level(logging.DEBUG, logger="ui.core.chat")
    state = new_state()

    try:
        raise exc
    except Exception as caught:
        chat.parse_failed(state, caught)

    records = [r for r in caplog.records if r.name == "ui.core.chat" and r.exc_info and r.exc_info[1] is exc]
    assert records
    assert records[0].levelno >= logging.WARNING
    assert records[0].exc_info[2] is not None  # the traceback
    assert state.messages[-1]["content"] == f"Sorry, I couldn't parse that: {exc}"
