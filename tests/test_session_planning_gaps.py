"""What a Session plans and refuses from a Job's own files, with no result of its own to go by."""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from services.llm_orchestrator import WorkflowStateManager, workflow_llm_parser
from services.llm_orchestrator.interactive_session import InteractiveSession, refused_parameters
from services.llm_orchestrator.llm_fake import FakeLLMClient
from services.llm_orchestrator.workflow_definition import WORKFLOW_STEPS
from services.llm_orchestrator.workflow_llm_parser import (
    classify_intent_with_llm,
    extract_updates_from_command_with_llm,
    extract_updates_with_llm,
    generate_llm_follow_up_question,
    parse_followup_with_llm,
    parse_workflow_with_llm,
    read_change,
)
from services.llm_orchestrator.workflow_parser import WorkflowParser

PARAMS = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0],
          "box_size": [20.0, 20.0, 20.0], "exhaustiveness": 8}
NO_PREPARATION = {"receptor": None, "ligand": None}


@pytest.fixture
def job(tmp_path):
    manager = WorkflowStateManager(tmp_path / "job_x")
    manager.save_parameters_checkpoint(PARAMS, source="initial_parse")
    return manager


def _session(job) -> InteractiveSession:
    session = InteractiveSession()
    session.activate("job_x", job)
    return session


def test_a_going_run_takes_over_a_change_when_it_covers_every_step_the_job_ever_ran(job):
    """The Job never ran visualize, so a dock covers all that the change invalidates here."""
    asked = [step for step in WORKFLOW_STEPS if step != "visualize"]
    job.end_run(job.begin_run(asked), "completed", asked, NO_PREPARATION)
    job.save_parameters_checkpoint({**PARAMS, "exhaustiveness": 16}, source="followup")
    job.begin_run(["dock"])
    session = _session(job)

    session.refresh_pending()

    assert session.pending_changed_params == set()


def test_a_going_run_does_not_take_over_a_change_when_it_leaves_a_step_out(job):
    job.end_run(job.begin_run(list(WORKFLOW_STEPS)), "completed", list(WORKFLOW_STEPS), NO_PREPARATION)
    job.save_parameters_checkpoint({**PARAMS, "exhaustiveness": 16}, source="followup")
    job.begin_run(["dock"])
    session = _session(job)

    session.refresh_pending()

    assert session.pending_changed_params == {"exhaustiveness"}


def _write_results(job, text: str) -> None:
    (job.job_dir / "workflow_results.json").write_text(text, encoding="utf-8")


def test_a_job_without_a_run_record_is_planned_from_its_results_file(job):
    steps = list(WORKFLOW_STEPS)
    _write_results(job, json.dumps({"status": "completed", "services_executed": steps, "results": {}}))

    assert _session(job).plan_rerun({"exhaustiveness"}).steps == ["dock", "visualize"]


def test_a_damaged_results_file_leaves_every_step_to_plan(job):
    _write_results(job, "{not json")

    assert _session(job).plan_rerun().steps == list(WORKFLOW_STEPS)


def test_a_protein_file_excuses_only_the_protein_id():
    parameters = {"protein_id": "nonsense", "protein_file": "receptor.pdb", "box_size": [0, 20, 20]}

    assert set(refused_parameters(parameters, set(parameters))) == {"box_size"}


def test_an_invalid_protein_id_without_a_file_is_refused():
    assert set(refused_parameters({"protein_id": "nonsense"}, {"protein_id"})) == {"protein_id"}


def test_an_unknown_algorithm_is_refused_by_its_own_value():
    assert "'quantum'" in refused_parameters({"docking_algorithm": "quantum"}, {"docking_algorithm"})["docking_algorithm"]


def test_the_follow_up_question_tells_the_llm_what_is_wrong_with_the_value():
    parser = WorkflowParser()
    parser.parsed_workflow = {"services": [], "parameters": {"box_size": [0, 20, 20]}, "missing_required": ["center"]}
    llm = FakeLLMClient(replies=["What size?"])

    assert generate_llm_follow_up_question(llm, parser, "box_size") == "What size?"

    prompt = llm.calls[-1][0]
    assert "Issue type: invalid" in prompt
    assert "Missing required: ['center']" in prompt
    assert "[0, 20, 20]" in prompt


def test_a_change_is_read_from_the_users_own_words_and_the_current_values():
    llm = FakeLLMClient(replies=['{"parameter_updates": {}}'])

    read_change("make it twice as thorough", llm=llm, current={"exhaustiveness": 8, "protein_file": Path("r.pdb")})

    prompt = llm.calls[-1][0]
    assert "make it twice as thorough" in prompt
    assert '"exhaustiveness": 8' in prompt and "r.pdb" in prompt


@pytest.mark.parametrize("broken, expected, unexpected", [
    ({"protein_id": None, "protein_file": "gone.pdb"}, "local protein file 'gone.pdb' is invalid or not found", "protein PDB ID"),
    ({"protein_id": "nonsense"}, "protein PDB ID is invalid", "local protein file"),
    ({"protein_id": None}, "Please provide the protein PDB ID", "is invalid"),
    ({"ligand_ids": None, "ligand_folder": "gone"}, "ligand folder 'gone' is invalid or not found", "ligand IDs"),
    ({"ligand_ids": None, "ligand_files": ["gone.sdf"]}, "local ligand files are invalid or not found", "ligand IDs"),
    ({"ligand_ids": None}, "Please provide ligand IDs", "is invalid"),
    ({"center": [1, 2, "x"]}, "center is invalid", "Please provide docking box center"),
    ({"center": None}, "Please provide docking box center", "is invalid"),
    ({"box_size": [0, 20, 20]}, "box size is invalid", "Please provide docking box size"),
    ({"box_size": None}, "Please provide docking box size", "is invalid"),
    ({"exhaustiveness": 9999}, "exhaustiveness must be between 1 and 64 (got 9999).", "is invalid"),
])
def test_the_missing_prompt_says_what_is_wrong_with_the_one_value(broken, expected, unexpected):
    parser = WorkflowParser()
    parser.validate_workflow({"services": list(WORKFLOW_STEPS), "parameters": {**PARAMS, **broken}})

    header, *lines = parser.format_missing_prompt().splitlines()

    assert len(lines) == 1, lines
    assert expected in lines[0] and unexpected not in lines[0]


def _missing(**changes):
    return WorkflowParser().validate_workflow(
        {"services": list(WORKFLOW_STEPS), "parameters": {**PARAMS, **changes}})["missing_required"]


def test_a_search_number_outside_its_bounds_is_asked_for_again():
    assert _missing(exhaustiveness=5000) == ["exhaustiveness"]
    assert _missing() == []


@pytest.mark.parametrize("change, asked", [
    ({"protein_id": 5}, ["protein_id"]),
    ({"protein_id": "  "}, ["protein_id"]),
    ({"ligand_ids": 5}, ["ligand_ids"]),
    ({"ligand_ids": []}, ["ligand_ids"]),
])
def test_a_source_of_the_wrong_shape_is_asked_for_again(change, asked):
    assert _missing(**change) == asked


def _asking_parser() -> WorkflowParser:
    parser = WorkflowParser()
    parser.parsed_workflow = {"services": ["dock"], "parameters": {"exhaustiveness": 8}, "missing_required": ["center"]}
    return parser


@pytest.mark.parametrize("ask", [
    lambda llm: parse_workflow_with_llm(llm, "dock ATP"),
    lambda llm: parse_followup_with_llm(llm, "add HEM", {}, []),
    lambda llm: generate_llm_follow_up_question(llm, _asking_parser(), "center"),
    lambda llm: extract_updates_with_llm(llm, _asking_parser(), "10,20,30", "center"),
    lambda llm: classify_intent_with_llm(llm, "stop"),
    lambda llm: extract_updates_from_command_with_llm(llm, "use 16"),
], ids=["workflow", "follow-up", "question", "answer", "intent", "command"])
def test_every_llm_request_carries_the_policys_temperature_and_a_system_prompt(monkeypatch, ask):
    configured = dataclasses.replace(workflow_llm_parser.policy(), temperature=0.7)
    monkeypatch.setattr(workflow_llm_parser, "policy", lambda: configured)
    llm = FakeLLMClient(replies=['{"services": ["dock"], "parameters": {}}'])

    ask(llm)

    ((_prompt, system, temperature),) = llm.calls
    assert temperature == 0.7
    assert system


def test_reading_an_answer_shows_the_llm_the_workflow_so_far():
    llm = FakeLLMClient(replies=['{"parameter_updates": {}}'])

    extract_updates_with_llm(llm, _asking_parser(), "10,20,30", "center")

    prompt = llm.calls[-1][0]
    for line in ("Current services: ['dock']", "Current parameters: {'exhaustiveness': 8}",
                 "Missing required: ['center']", "Target parameter: center", "User answer: 10,20,30"):
        assert line in prompt
