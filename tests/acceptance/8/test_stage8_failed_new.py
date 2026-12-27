"""Stage 8, a failed `new` Workflow (R0-33): EC3 and EC4.

Hermetic: real Job folders under tmp, an in-process orchestrator whose Workflow runs are scripted
(`stage8_support.FakeOrchestrator`, built through `tests/harness/`), a faked LLM parse, scripted
`input()`. The interactive loop is driven in-process to read the prompt it shows.

    python3 -m pytest tests/acceptance/8/test_stage8_failed_new.py -p no:cacheprovider
"""

from __future__ import annotations

import os
from unittest.mock import Mock

import pytest
from stage8_support import (
    PROMPT_NO_JOB,
    FakeOrchestrator,
    completed_job,
    dispatch,
    folder_snapshot,
    full_request,
    job_dirs,
    parse_as,
    prompt_for,
    script,
    updates_client,
)

import nlp_orchestrator as cli
from services.llm_orchestrator import WorkflowParser
from tests import harness

pytestmark = pytest.mark.acceptance

PREVIOUS = "job_20261205_000001_prev08"
NEW_REQUEST = "new Download 6lu7 and ATP, prepare and dock"


@pytest.fixture
def output_base(tmp_path):
    base = tmp_path / "out"
    base.mkdir()
    return base


def _new_job_id(output_base, *known):
    new = [name for name in job_dirs(output_base) if name not in known]
    assert len(new) == 1, job_dirs(output_base)
    return new[0]


# ---------------------------------------------------------------------------
# EC3: a run that ends with errors activates the new Job with that result
# ---------------------------------------------------------------------------

# How the started run ends: (the orchestrator's ending, the status, the CLI's save refusal line).
# With no Step executed the Parameters never ran, so the gate's earlier check refuses (EC2 order).
ENDED = {
    "failed after one Step": (("failed", 1), "failed",
                              "❌ Cannot save: the last run did not complete (status: failed)."),
    "failed with no Step executed": ("failed", "failed", "have not been run yet."),
    "cancelled (a stopped dock)": ("cancelled", "cancelled",
                                   "❌ Cannot save: the last run did not complete (status: cancelled)."),
}


@pytest.mark.parametrize("how", list(ENDED))
def test_a_new_run_that_ends_with_errors_activates_the_new_job(monkeypatch, output_base, capsys, how):
    """EC3: "A `new` whose run was started (`execute_workflow` returned) and ended `failed` or
    `cancelled` activates the new Job with that result, whether or not a Step completed … and the
    `new_workflow` dispatch returns False." The new Job's folder stays. The defect
    this guards against (R0-33): the Session stays on the previous Job and the dispatch returns
    True."""
    ending, status, _line = ENDED[how]
    session, _sm, orchestrator = completed_job(output_base, PREVIOUS)
    orchestrator.endings.append(ending)
    parse_as(monkeypatch, {"Download 6lu7": full_request()})
    script(monkeypatch, "y")

    ok = dispatch({"intent": "new_workflow", "name": None}, NEW_REQUEST, session, orchestrator)

    assert ok is False
    assert len(orchestrator.runs) == 2  # the previous Job's run and this one: it was started
    new_job = _new_job_id(output_base, PREVIOUS)
    assert session.has_active_job() and session.job_id == new_job
    assert session.state_manager.job_dir.name == new_job
    assert session.last_results["status"] == status
    assert (output_base / new_job / "workflow_results.json").is_file()


@pytest.mark.parametrize("how", list(ENDED))
def test_save_is_refused_on_the_new_job_whose_run_ended_with_errors(monkeypatch, output_base, capsys, how):
    """EC3: "`save results` is refused (EC2)": with the gate's message for the Job's state (the
    last run's status, or Parameters not run when no Step executed), asking nothing, and no bundle
    folder in either Job."""
    ending, _status, line = ENDED[how]
    session, _sm, orchestrator = completed_job(output_base, PREVIOUS)
    orchestrator.endings.append(ending)
    parse_as(monkeypatch, {"Download 6lu7": full_request()})
    script(monkeypatch, "y")
    dispatch({"intent": "new_workflow", "name": None}, NEW_REQUEST, session, orchestrator)
    capsys.readouterr()
    script(monkeypatch)

    ok = dispatch({"intent": "save_results", "name": "trial", "scope": "all"}, "save results as trial",
                  session, orchestrator)

    assert ok is False
    out = capsys.readouterr().out
    assert "❌ Cannot save:" in out and line in out
    for job in job_dirs(output_base):
        assert not (output_base / job / "saved_results").exists()


@pytest.mark.parametrize("ending", [("failed", 1), "failed"], ids=["one Step ran", "no Step executed"])
def test_the_prompt_shows_the_new_job_after_its_run_failed(monkeypatch, output_base, capsys, llm_client, ending):
    """EC3: "the prompt shows its job id": in the interactive loop, a first Job completes, a
    `new` one is started and fails, and the next prompt names the new Job."""
    orchestrator = FakeOrchestrator(output_base, "completed", ending)
    parse_as(monkeypatch, {"Download 6lu7": full_request(), "Download 1abc": full_request(protein_id="1abc")})
    prompts = script(monkeypatch, "new Download 6lu7 and ATP", "y", "new Download 1abc and ATP", "y", "end")

    cli._run_interactive_loop(llm_client, orchestrator, WorkflowParser(), cli.CLARIFICATION_MODE_HYBRID)

    first, second = orchestrator.runs[0]["job_id"], orchestrator.runs[1]["job_id"]
    assert first != second
    assert prompts[-1] == prompt_for(second)


def test_a_single_command_run_that_fails_still_exits_1(monkeypatch, output_base, capsys):
    """EC3: "A single-command run still exits 1." Through `main()`, the orchestrator faked; the
    run is started and fails with no Step executed. `main()` builds its tool services through
    `harness.cli_tools` (no secret or service URL needed), then gets the scripted orchestrator."""
    orchestrator = FakeOrchestrator(output_base, "failed")
    harness.cli_tools(monkeypatch, orchestrator.tools)
    monkeypatch.setattr(cli, "WorkflowOrchestrator", lambda *a, **k: orchestrator)
    monkeypatch.setattr(cli, "create_llm_client", Mock(return_value=Mock()))
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_MODEL", "gemma3:4b")
    monkeypatch.delenv("CLARIFICATION_MODE", raising=False)
    parse_as(monkeypatch, {"Download 6lu7": full_request()})
    script(monkeypatch, "y")
    monkeypatch.setattr("sys.argv", ["nlp_orchestrator.py", "--output-dir", str(output_base),
                                     "Download 6lu7 and ATP, prepare and dock"])

    assert cli.main() == 1
    assert len(orchestrator.runs) == 1


# ---------------------------------------------------------------------------
# EC4: a `new` that fails before its run was started leaves the Session on no Job
# ---------------------------------------------------------------------------

def _unresolved_clarification(monkeypatch, llm_client):
    """Hybrid clarification that never gets a value: the Docking box stays missing."""
    parse_as(monkeypatch, {"Download 6lu7": {"services": ["get_input_files", "prepare_ligands",
                                                          "prepare_protein", "dock", "visualize"],
                                             "parameters": {"protein_id": "6lu7", "ligand_ids": ["ATP"]}}})
    llm_client.generate.return_value = '{"parameter_updates": {}}'
    script(monkeypatch, *(["not sure"] * 40))


def _ligand_selection_cancelled(monkeypatch, llm_client):
    parse_as(monkeypatch, {"Download 6lu7": full_request(ligand_ids=["aspirin"])})
    script(monkeypatch, "")  # blank at "Choose ligand by index or component ID"


def _exception_before_execution(monkeypatch, llm_client):
    parse_as(monkeypatch, {"Download 6lu7": full_request()})
    script(monkeypatch, RuntimeError("the terminal went away"))  # at "Execute this workflow?"


NOTHING_RAN = {
    "clarification unresolved": _unresolved_clarification,
    "ligand selection cancelled": _ligand_selection_cancelled,
    "an exception before execution": _exception_before_execution,
}


@pytest.mark.parametrize("how", list(NOTHING_RAN))
def test_a_new_that_fails_before_any_step_ran_leaves_no_job(monkeypatch, output_base, capsys, llm_client, how):
    """EC4: "A `new` that fails before its run was started (clarification unresolved, ligand
    selection cancelled, or an exception before `execute_workflow` is called, such as one raised
    at "Execute this workflow?") leaves the Session on no Job …, makes the dispatch return False,
    and removes the Job folder it created.\""""
    session, _sm, orchestrator = completed_job(output_base, PREVIOUS)
    orchestrator.candidates = {"aspirin": [{"component_id": "AIN", "name": "ACETYLSALICYLIC ACID"}]}
    NOTHING_RAN[how](monkeypatch, llm_client)

    ok = dispatch({"intent": "new_workflow", "name": None}, NEW_REQUEST, session, orchestrator,
                  llm_client=llm_client)

    assert ok is False
    assert not session.has_active_job()
    assert session.job_id is None and session.state_manager is None
    assert len(orchestrator.runs) == 1  # only the previous Job's run
    assert job_dirs(output_base) == [PREVIOUS]


@pytest.mark.parametrize("how", list(NOTHING_RAN))
def test_after_a_new_that_ran_nothing_no_command_touches_the_previous_job(
    monkeypatch, output_base, capsys, llm_client, how
):
    """EC4: "A following `set`/`rerun`/`save`/`undo` answers "No active job" and changes no Job
    folder: the previous Job's folder is byte-identical before and after." The defect
    this guards against (R0-33): they act on the previous Job."""
    session, sm, orchestrator = completed_job(output_base, PREVIOUS)
    orchestrator.candidates = {"aspirin": [{"component_id": "AIN", "name": "ACETYLSALICYLIC ACID"}]}
    before = folder_snapshot(sm.job_dir)
    NOTHING_RAN[how](monkeypatch, llm_client)
    dispatch({"intent": "new_workflow", "name": None}, NEW_REQUEST, session, orchestrator, llm_client=llm_client)
    # A scripted change, ready for the `set` below: with no Job it must never be read (the CLI's
    # reader of a parameter change is the Session module's, so no check here names it).
    change = updates_client(protein_id="1abc")
    script(monkeypatch, "y", "y", "y", "trial", "1")  # whatever is asked: nothing may act on a Job
    capsys.readouterr()

    for intent, text in [
        ({"intent": "update_parameters", "name": None}, "set protein to 1abc"),
        ({"intent": "rerun_steps", "name": None}, "rerun"),
        ({"intent": "save_results", "name": "trial", "scope": "all"}, "save results as trial"),
        ({"intent": "undo_revision", "name": "1"}, "undo 1"),
    ]:
        assert dispatch(intent, text, session, orchestrator, llm_client=change) is False, text
        assert "No active job" in capsys.readouterr().out, text

    assert change.calls == []  # the refusal comes before the change is read
    assert folder_snapshot(sm.job_dir) == before
    assert job_dirs(output_base) == [PREVIOUS]


def test_the_prompt_shows_no_job_after_a_new_that_ran_nothing(monkeypatch, output_base, capsys, llm_client):
    """EC4: "leaves the Session on no Job (prompt `🧬 > `)": in the interactive loop, a first Job
    completes, then a `new` whose ligand selection is cancelled; the next prompt names no Job."""
    orchestrator = FakeOrchestrator(
        output_base, "completed",
        candidates={"aspirin": [{"component_id": "AIN", "name": "ACETYLSALICYLIC ACID"}]},
    )
    parse_as(monkeypatch, {"Download 6lu7": full_request(), "Download 1abc": full_request(ligand_ids=["aspirin"])})
    prompts = script(monkeypatch, "new Download 6lu7 and ATP", "y", "new Download 1abc and aspirin", "", "end")

    cli._run_interactive_loop(llm_client, orchestrator, WorkflowParser(), cli.CLARIFICATION_MODE_HYBRID)

    first = orchestrator.runs[0]["job_id"]
    assert prompt_for(first) in prompts
    assert prompts[-1] == PROMPT_NO_JOB
    assert job_dirs(output_base) == [first]


def test_a_new_cancelled_at_the_confirmation_behaves_as_today(monkeypatch, output_base, capsys):
    """EC4: "A `new` cancelled at "Execute this workflow?" behaves as today: it activates the new
    Job with status `cancelled` and returns True." Its folder stays."""
    session, _sm, orchestrator = completed_job(output_base, PREVIOUS)
    parse_as(monkeypatch, {"Download 6lu7": full_request()})
    script(monkeypatch, "n")

    ok = dispatch({"intent": "new_workflow", "name": None}, NEW_REQUEST, session, orchestrator)

    assert ok is True
    new_job = _new_job_id(output_base, PREVIOUS)
    assert session.job_id == new_job
    assert session.last_results["status"] == "cancelled"
    assert os.path.isdir(output_base / new_job)
    assert len(orchestrator.runs) == 1  # only the previous Job's run


def test_a_completed_new_activates_its_job_and_returns_true(monkeypatch, output_base, capsys):
    """EC3/EC4 boundary: a `new` whose run completes activates the new Job and the dispatch
    returns True (process_workflow's 0)."""
    session, _sm, orchestrator = completed_job(output_base, PREVIOUS)
    orchestrator.endings.append("completed")
    parse_as(monkeypatch, {"Download 6lu7": full_request()})
    script(monkeypatch, "y")

    assert dispatch({"intent": "new_workflow", "name": None}, NEW_REQUEST, session, orchestrator) is True
    assert session.job_id == _new_job_id(output_base, PREVIOUS)
    assert session.last_results["status"] == "completed"
