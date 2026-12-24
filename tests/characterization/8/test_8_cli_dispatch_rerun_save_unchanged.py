"""What the CLI's intent dispatch, Rerun and save paths do today, pinned for Stage 8 (EC11).

Left out on purpose (the stage changes them): the pending changes after a Rerun that did not
complete and the `rerun` dispatch's value then (R0-8), a save after a run that did not complete
(R0-8/EC2), the `new_workflow` dispatch's value and the Session after a failed `new` (R0-33),
the ligand search's answers (R0-35), the clarification's box defaults (R0-48). Every Rerun that
runs here completes, and every save is on a Job whose last run completed.

Amended for Stage 23's one rerun rule (`/amend-acceptance 8`, owner 2026-12-24): a bare `rerun`
with nothing changed runs nothing instead of every Step, the CLI's "No previous workflow
execution" refusal goes with the `CORE_PARAMS` fallback, and a parameter change is read from a
scripted LLM reply instead of a replaced reader. Those rows pin the agreed rule, so they fail
until Stage 23 is built.

Hermetic: real Job folders under tmp, an in-process orchestrator that completes every run (the
real one from `tests/harness/` with its Workflow runs played in memory), scripted `input()`.

    python3 -m pytest tests/characterization/8 -p no:cacheprovider
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import List
from unittest.mock import Mock

import pytest

import nlp_orchestrator as cli
from services.llm_orchestrator import InteractiveSession, WorkflowParser, WorkflowStateManager
from services.llm_orchestrator.llm_fake import FakeLLMClient
from services.llm_orchestrator.workflow_definition import CORE_PARAMS, WORKFLOW_STEPS
from tests import harness

JOB_ID = "job_20261205_000001_char08"
PARAMS = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}
#: What a front end says when a Rerun would run nothing (the GUI's words today, the CLI's from
#: Stage 23 on: one rerun rule, R10-12/R10-16).
NOTHING = re.compile(r"nothing to re(run|dock)", re.IGNORECASE)


def _updates_client(**updates) -> FakeLLMClient:
    """An LLM whose one reply holds *updates*: the change is read by whichever reader the CLI uses
    (Stage 23 retargets `extract_updates_from_command_with_llm` to `read_change`), so no row here
    names it. The numbers a row asks for are typed in its command, as the reply rule needs."""
    return FakeLLMClient([json.dumps({"parameter_updates": dict(updates)})])


class _OutOfAnswers(BaseException):
    pass


def _script(monkeypatch, *answers) -> List[str]:
    pending, prompts = list(answers), []

    def fake_input(prompt=""):
        prompts.append(prompt)
        if not pending:
            raise _OutOfAnswers(prompt)
        return pending.pop(0)

    monkeypatch.setattr("builtins.input", fake_input)
    return prompts


class _Orchestrator:
    """Completes every run: a state checkpoint per Step, `workflow_results.json` written.

    Everything but `execute_workflow` and the attributes set here is the real orchestrator's,
    built by `harness.orchestrator` on a Tool fake with no Tools (`harness.fake_tools()`): no path
    pinned here calls a Tool."""

    def __init__(self, output_base):
        self.output_base = Path(output_base)
        self.runs = []
        self._real = harness.orchestrator(self.output_base, harness.fake_tools())

    def __getattr__(self, name):
        if name == "_real":  # not built yet
            raise AttributeError(name)
        return getattr(self._real, name)

    def execute_workflow(self, workflow, job_id=None, state_manager=None):
        steps = [s for s in WORKFLOW_STEPS if s in workflow["services"]]
        self.runs.append({"services": steps, "parameters": dict(workflow["parameters"])})
        for step in steps:
            state_manager.save_execution_state_checkpoint({f"{step}_output": "/out"}, step=step)
        result = {"job_id": job_id, "status": "completed", "services_executed": list(steps),
                  "results": {s: {"success": True} for s in steps}, "errors": []}
        results_file = Path(state_manager.job_dir) / "workflow_results.json"
        if results_file.exists():
            existing = json.loads(results_file.read_text(encoding="utf-8"))
            merged = dict(existing.get("results", {}))
            merged.update(result["results"])
            result["results"] = merged
            ran = set(existing.get("services_executed", [])) | set(steps)
            result["services_executed"] = [s for s in WORKFLOW_STEPS if s in ran]
        results_file.write_text(json.dumps(result), encoding="utf-8")
        return dict(result)


def _completed_job(tmp_path):
    sm = WorkflowStateManager(tmp_path / JOB_ID)
    validated = WorkflowParser().validate_workflow({"services": list(WORKFLOW_STEPS), "parameters": dict(PARAMS)})
    sm.save_parameters_checkpoint(validated["parameters"], source="initial_parse")
    orchestrator = _Orchestrator(tmp_path)
    results = orchestrator.execute_workflow({"services": list(WORKFLOW_STEPS),
                                             "parameters": validated["parameters"]},
                                            job_id=JOB_ID, state_manager=sm)
    orchestrator.runs.clear()
    session = InteractiveSession()
    session.activate(JOB_ID, sm, last_results=results)
    return session, sm, orchestrator


def _dispatch(intent, text, session, orchestrator, llm_client=None):
    return cli._dispatch_intent(intent, text, llm_client or Mock(), orchestrator, WorkflowParser(), session,
                                cli.CLARIFICATION_MODE_HYBRID, None, None, None)


def _saved(sm):
    saved = Path(sm.job_dir) / "saved_results"
    return sorted(p.name for p in saved.iterdir()) if saved.exists() else []


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

def test_help_prints_the_commands_and_returns_true(tmp_path, capsys):
    assert _dispatch({"intent": "help"}, "help", InteractiveSession(), _Orchestrator(tmp_path)) is True
    out = capsys.readouterr().out
    assert "Supported commands:" in out and "save results as <name>" in out


def test_state_shows_the_active_job_and_its_last_status(tmp_path, capsys):
    session, _sm, orchestrator = _completed_job(tmp_path)

    assert _dispatch({"intent": "show_state"}, "state", session, orchestrator) is True
    out = capsys.readouterr().out
    assert f"Job ID: {JOB_ID}" in out and "Last Status: completed" in out


def test_state_without_a_job_says_so(tmp_path, capsys):
    assert _dispatch({"intent": "show_state"}, "state", InteractiveSession(), _Orchestrator(tmp_path)) is True
    assert "No active job in this session yet." in capsys.readouterr().out


def test_history_lists_the_revisions(tmp_path, capsys):
    session, _sm, orchestrator = _completed_job(tmp_path)

    assert _dispatch({"intent": "show_history"}, "history", session, orchestrator) is True
    assert f"Revision history for job {JOB_ID}:" in capsys.readouterr().out


def test_end_closes_the_session(tmp_path, capsys):
    session, _sm, orchestrator = _completed_job(tmp_path)

    assert _dispatch({"intent": "end_session"}, "end", session, orchestrator) is True
    assert session.session_active is False
    assert "Goodbye!" in capsys.readouterr().out


def test_a_parameter_update_is_checkpointed_marked_pending_and_hinted(tmp_path, capsys):
    session, sm, orchestrator = _completed_job(tmp_path)

    assert _dispatch({"intent": "update_parameters"}, "set center to 4,5,6", session, orchestrator,
                     _updates_client(center=[4.0, 5.0, 6.0])) is True
    assert sm.load_latest_parameters()["center"] == [4.0, 5.0, 6.0]
    assert session.pending_changed_params == {"center"}
    assert "Parameters updated. Type 'rerun' or 'dock' to re-execute affected steps." in capsys.readouterr().out


def test_a_parameter_update_that_changes_nothing_marks_nothing(tmp_path, capsys):
    session, _sm, orchestrator = _completed_job(tmp_path)

    assert _dispatch({"intent": "update_parameters"}, "set center to 1,2,3", session, orchestrator,
                     _updates_client(center=[1.0, 2.0, 3.0])) is True
    assert session.pending_changed_params == set()
    assert "Type 'rerun'" not in capsys.readouterr().out


@pytest.mark.parametrize("intent, text", [
    ({"intent": "update_parameters"}, "set center to 1,2,3"),
    ({"intent": "rerun_steps"}, "rerun"),
    ({"intent": "save_results", "name": "trial", "scope": "all"}, "save results as trial"),
    ({"intent": "undo_revision", "name": "1"}, "undo 1"),
])
def test_job_commands_without_a_job_ask_for_a_workflow_first(tmp_path, capsys, intent, text):
    assert _dispatch(intent, text, InteractiveSession(), _Orchestrator(tmp_path)) is False
    assert "No active job yet. Start a workflow first." in capsys.readouterr().out


def test_an_unknown_command_with_a_job_is_not_understood(tmp_path, capsys):
    session, _sm, orchestrator = _completed_job(tmp_path)

    assert _dispatch({"intent": "unknown"}, "make me a sandwich", session, orchestrator) is False
    assert "I didn't understand that command. Type 'help' to see supported commands." in capsys.readouterr().out


def test_undo_restores_and_marks_every_core_parameter_pending(tmp_path, capsys):
    session, sm, orchestrator = _completed_job(tmp_path)
    sm.save_parameters_checkpoint({**PARAMS, "center": [9.0, 9.0, 9.0]}, source="interactive_update")

    assert _dispatch({"intent": "undo_revision", "name": "1"}, "undo 1", session, orchestrator) is True
    assert sm.load_latest_parameters()["center"] == [1.0, 2.0, 3.0]
    assert session.pending_changed_params == set(CORE_PARAMS)
    assert "✅ Revision 1 restored." in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Rerun (one rerun rule: a Rerun either runs and completes, or runs nothing and says so)
# ---------------------------------------------------------------------------

def test_a_completed_rerun_runs_the_affected_steps_and_clears_pending(monkeypatch, tmp_path, capsys):
    session, sm, orchestrator = _completed_job(tmp_path)
    _dispatch({"intent": "update_parameters"}, "set center to 4,5,6", session, orchestrator,
              _updates_client(center=[4.0, 5.0, 6.0]))
    prompts = _script(monkeypatch, "y")

    assert _dispatch({"intent": "rerun_steps"}, "rerun", session, orchestrator) is True

    assert prompts == ["Execute partial rerun? [Y/n]: "]
    assert [run["services"] for run in orchestrator.runs] == [["dock", "visualize"]]
    assert orchestrator.runs[0]["parameters"]["center"] == [4.0, 5.0, 6.0]
    assert session.pending_changed_params == set()
    assert session.last_results["status"] == "completed"
    assert session.last_results["services_executed"] == list(WORKFLOW_STEPS)
    assert "✅ Partial rerun completed successfully!" in capsys.readouterr().out


def test_a_bare_rerun_with_nothing_changed_runs_nothing(monkeypatch, tmp_path, capsys):
    """One rerun rule (R10-12/R10-16, owner 2026-12-24): nothing has changed since the run that
    completed, so the CLI answers that there is nothing to rerun and runs no Step. Before Stage 23
    it passed `CORE_PARAMS` and ran every Step again."""
    session, _sm, orchestrator = _completed_job(tmp_path)
    _script(monkeypatch, "y")

    assert _dispatch({"intent": "rerun_steps"}, "rerun", session, orchestrator) is False
    assert orchestrator.runs == []
    out = capsys.readouterr().out
    assert NOTHING.search(out), out


def test_a_rerun_of_a_job_whose_results_name_no_step_runs_nothing(monkeypatch, tmp_path, capsys):
    """One rerun rule: the CLI's own "No previous workflow execution to rerun" refusal goes with
    the fallback it guarded (R10-12, R10-21), so a Job whose completed results name no Step is the
    "nothing to rerun" answer too: no Step runs and no question is asked."""
    session, _sm, orchestrator = _completed_job(tmp_path)
    session.last_results = {"status": "completed", "services_executed": [], "results": {}}
    _script(monkeypatch)  # no answers: a question fails the test

    assert _dispatch({"intent": "rerun_steps"}, "rerun", session, orchestrator) is False
    out = capsys.readouterr().out
    assert NOTHING.search(out), out
    assert orchestrator.runs == []


def test_a_rerun_with_a_missing_required_parameter_is_refused_before_any_question(monkeypatch, tmp_path, capsys):
    session, sm, orchestrator = _completed_job(tmp_path)
    params = sm.load_latest_parameters()
    params.pop("protein_id")
    sm.save_parameters_checkpoint(params, source="interactive_update")
    session.pending_changed_params = {"protein_id"}
    _script(monkeypatch)

    assert _dispatch({"intent": "rerun_steps"}, "rerun", session, orchestrator) is False
    out = capsys.readouterr().out
    assert "❌ Cannot rerun — required parameters are missing:" in out and "protein_id" in out
    assert orchestrator.runs == []


def test_a_rerun_after_a_workflow_cancelled_at_confirmation_runs_every_planned_step(monkeypatch, tmp_path, capsys):
    """One rerun rule: a run that did not complete resumes from the first Step that did not
    complete, so a Job cancelled before any Step ran plans them all. The Steps come from the Job's
    record, not from a `services_planned` the caller writes by hand (R9-8, R10-21)."""
    session, _sm, orchestrator = _completed_job(tmp_path)
    session.last_results = {"status": "cancelled", "services_executed": [], "results": {}}
    _script(monkeypatch, "y")

    assert _dispatch({"intent": "rerun_steps"}, "rerun", session, orchestrator) is True
    assert [run["services"] for run in orchestrator.runs] == [list(WORKFLOW_STEPS)]


# ---------------------------------------------------------------------------
# Save (every Job here last completed)
# ---------------------------------------------------------------------------

def test_a_save_with_a_name_writes_the_bundle(monkeypatch, tmp_path, capsys):
    session, sm, orchestrator = _completed_job(tmp_path)
    _script(monkeypatch)

    assert _dispatch({"intent": "save_results", "name": "trial", "scope": "all"}, "save results as trial",
                     session, orchestrator) is True
    assert _saved(sm) == ["trial"]
    assert "✅ Saved bundle 'trial' (scope: all)" in capsys.readouterr().out


def test_a_docking_scope_save_names_its_scope(monkeypatch, tmp_path, capsys):
    session, sm, _o = _completed_job(tmp_path)
    _script(monkeypatch)

    assert cli._handle_save_results({"name": "d1", "scope": "docking"}, session) is True
    assert "✅ Saved bundle 'd1' (scope: docking)" in capsys.readouterr().out


def test_a_save_without_a_name_asks_for_one(monkeypatch, tmp_path, capsys):
    session, sm, _o = _completed_job(tmp_path)
    prompts = _script(monkeypatch, "trial")

    assert cli._handle_save_results({"name": None, "scope": "all"}, session) is True
    assert prompts == ["Enter a name for this result bundle: "]
    assert _saved(sm) == ["trial"]


def test_a_blank_name_cancels_the_save(monkeypatch, tmp_path, capsys):
    session, sm, _o = _completed_job(tmp_path)
    _script(monkeypatch, "")

    assert cli._handle_save_results({"name": None, "scope": "all"}, session) is False
    assert "No name provided. Save cancelled." in capsys.readouterr().out
    assert _saved(sm) == []


def test_an_invalid_name_is_refused(tmp_path, capsys):
    session, sm, _o = _completed_job(tmp_path)

    assert cli._handle_save_results({"name": "../escape", "scope": "all"}, session) is False
    assert "❌ Invalid bundle name: Bundle name must not contain path separators or '..'." in capsys.readouterr().out
    assert _saved(sm) == []


def test_an_existing_name_can_be_overwritten(monkeypatch, tmp_path, capsys):
    session, sm, _o = _completed_job(tmp_path)
    (Path(sm.job_dir) / "saved_results" / "trial").mkdir(parents=True)
    prompts = _script(monkeypatch, "y")

    assert cli._handle_save_results({"name": "trial", "scope": "all"}, session) is True
    out = capsys.readouterr().out
    assert "A bundle named 'trial' already exists." in out and prompts == ["Overwrite? [y/N]: "]
    assert "✅ Saved bundle 'trial' (scope: all)" in out
    assert _saved(sm) == ["trial"]


def test_a_save_without_a_job_is_refused(tmp_path, capsys):
    assert cli._handle_save_results({"name": "trial", "scope": "all"}, InteractiveSession()) is False
    assert "No active job state manager — cannot save results." in capsys.readouterr().out


def test_a_save_with_pending_changes_is_refused_naming_them(tmp_path, capsys):
    session, sm, _o = _completed_job(tmp_path)
    session.pending_changed_params = {"ph", "center"}

    assert cli._handle_save_results({"name": "trial", "scope": "all"}, session) is False
    out = capsys.readouterr().out.splitlines()
    assert "❌ Cannot save: parameters changed since last docking (center, ph)." in out
    assert "   Run 'rerun' first, or 'undo' to revert parameters." in out
    assert _saved(sm) == []


def test_a_save_of_parameters_that_never_ran_is_refused_naming_their_revision(tmp_path, capsys):
    session, sm, _o = _completed_job(tmp_path)
    revision = sm.save_parameters_checkpoint({**PARAMS, "ph": 6.5}, source="interactive_update")

    assert cli._handle_save_results({"name": "trial", "scope": "all"}, session) is False
    out = capsys.readouterr().out.splitlines()
    assert f"❌ Cannot save: the parameters (revision {revision}) have not been run yet." in out
    assert "   Run 'rerun' first, or 'undo' to the revision the results came from." in out
    assert _saved(sm) == []


def test_a_chain_of_state_and_save_runs_both(monkeypatch, tmp_path, capsys, llm_client):
    session, sm, orchestrator = _completed_job(tmp_path)
    _script(monkeypatch, "y")

    cli._run_command_chain(["state", "save results as trial"], llm_client, orchestrator, WorkflowParser(),
                           session, cli.CLARIFICATION_MODE_HYBRID, None, None, None)

    assert "Multi-step command summary: 2/2 steps completed." in capsys.readouterr().out
    assert _saved(sm) == ["trial"]
