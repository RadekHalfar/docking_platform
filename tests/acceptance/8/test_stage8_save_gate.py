"""Stage 8, the save gate (R0-8): EC1 and EC2.

Hermetic: real Job folders under tmp, an in-process orchestrator whose Workflow runs are scripted
(`stage8_support.FakeOrchestrator`, built through `tests/harness/`), scripted `input()`, and
`ui/core` with a plain `GuiSession` for the GUI half.

    python3 -m pytest tests/acceptance/8/test_stage8_save_gate.py -p no:cacheprovider
"""

from __future__ import annotations

import json
import re
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
from stage8_support import (
    PARAMS,
    SERVICES,
    FakeOrchestrator,
    completed_job,
    dispatch,
    folder_snapshot,
    script,
    set_protein,
)

import nlp_orchestrator as cli
from services.llm_orchestrator import InteractiveSession, WorkflowParser, WorkflowStateManager
from tests.ui_fakes import RunningBridge
from ui.core import save_results
from ui.core.state import GuiSession
from ui.worker_cap import WorkerCap

pytestmark = pytest.mark.acceptance

JOB_ID = "job_20261205_000001_gate08"


@pytest.fixture
def output_base(tmp_path):
    base = tmp_path / "out"
    base.mkdir()
    return base


def _saved(sm) -> list:
    saved = Path(sm.job_dir) / "saved_results"
    return sorted(p.name for p in saved.iterdir()) if saved.exists() else []


# ---------------------------------------------------------------------------
# EC1: a Rerun that did not complete keeps the pending changes
# ---------------------------------------------------------------------------

# How the Rerun ends: (the orchestrator's ending, the answer at "Execute partial rerun?")
NOT_COMPLETED = {
    "failed, nothing ran (the download fails)": ("failed", "y"),
    "failed after one Step ran": (("failed", 1), "y"),
    "cancelled (a stopped dock)": ("cancelled", "y"),
    "declined at 'Execute partial rerun?'": (None, "n"),
}


@pytest.mark.parametrize("how", list(NOT_COMPLETED))
def test_a_rerun_that_did_not_complete_keeps_the_pending_changes(monkeypatch, output_base, capsys, how):
    """EC1: "A Rerun that ends `failed` or `cancelled` (a stopped dock), or that the user declines
    at "Execute partial rerun?", leaves `session.pending_changed_params` unchanged. `state` then
    shows `Last Status: parameters_changed`" and the `rerun` dispatch returns False."""
    ending, answer = NOT_COMPLETED[how]
    session, sm, orchestrator = completed_job(output_base, JOB_ID)
    assert set_protein(session, orchestrator) is True
    pending_before = set(session.pending_changed_params)
    assert pending_before == {"protein_id"}
    if ending is not None:
        orchestrator.endings.append(ending)
    script(monkeypatch, answer)

    ok = dispatch({"intent": "rerun_steps", "name": None}, "rerun", session, orchestrator)

    assert ok is False
    assert session.pending_changed_params == pending_before
    capsys.readouterr()
    assert dispatch({"intent": "show_state", "name": None}, "state", session, orchestrator) is True
    assert "Last Status: parameters_changed" in capsys.readouterr().out


@pytest.mark.parametrize("how", list(NOT_COMPLETED))
def test_save_after_a_rerun_that_did_not_complete_is_refused_naming_the_pending_keys(
    monkeypatch, output_base, capsys, how
):
    """EC1: "`save results as <name>` is refused: the message names the pending keys, no bundle
    folder is written and no question is asked." The defect this guards against
    (R0-8): a failed Rerun clears the pending changes and the save labels the old Poses with the
    new Parameters."""
    ending, answer = NOT_COMPLETED[how]
    session, sm, orchestrator = completed_job(output_base, JOB_ID)
    set_protein(session, orchestrator)
    if ending is not None:
        orchestrator.endings.append(ending)
    script(monkeypatch, answer)
    dispatch({"intent": "rerun_steps", "name": None}, "rerun", session, orchestrator)
    capsys.readouterr()
    script(monkeypatch)  # no answers: any question fails the test

    ok = dispatch({"intent": "save_results", "name": "trial", "scope": "all"}, "save results as trial",
                  session, orchestrator)

    assert ok is False
    out = capsys.readouterr().out
    assert "❌ Cannot save:" in out
    assert "protein_id" in out
    assert _saved(sm) == []


def test_only_a_completed_rerun_clears_the_pending_changes(monkeypatch, output_base, capsys):
    """EC1: "Only a `completed` Rerun clears the pending changes." A failed Rerun, then a
    completed one: the second clears them, returns True, and the save is allowed."""
    session, sm, orchestrator = completed_job(output_base, JOB_ID)
    set_protein(session, orchestrator)
    orchestrator.endings += ["failed", "completed"]
    script(monkeypatch, "y", "y")

    assert dispatch({"intent": "rerun_steps", "name": None}, "rerun", session, orchestrator) is False
    assert session.pending_changed_params == {"protein_id"}
    assert dispatch({"intent": "rerun_steps", "name": None}, "rerun", session, orchestrator) is True
    assert session.pending_changed_params == set()

    script(monkeypatch)
    assert dispatch({"intent": "save_results", "name": "trial", "scope": "all"}, "save results as trial",
                    session, orchestrator) is True
    assert _saved(sm) == ["trial"]


def test_a_command_chain_stops_at_a_rerun_that_did_not_complete(monkeypatch, output_base, capsys, llm_client):
    """EC1: "The `rerun` dispatch returns False unless the Rerun completed, so a command chain
    stops there": `rerun and save results as trial` never reaches the save."""
    session, sm, orchestrator = completed_job(output_base, JOB_ID)
    set_protein(session, orchestrator)
    orchestrator.endings.append("failed")
    script(monkeypatch, "y", "y")  # execute the chain; execute the partial rerun

    cli._run_command_chain(
        ["rerun", "save results as trial"], llm_client, orchestrator, WorkflowParser(), session,
        cli.CLARIFICATION_MODE_HYBRID, None, None, None,
    )

    out = capsys.readouterr().out
    assert "0/2 steps completed" in out
    assert 'Stopped after step 1 ("rerun") failed' in out
    assert _saved(sm) == []


def test_the_search_ligand_follow_up_rerun_keeps_the_pending_changes_when_it_fails(
    monkeypatch, output_base, capsys
):
    """EC1 through `search_ligand`'s follow-up Rerun ("uses the same path"): the chosen ligand
    stays pending after a failed Rerun, so `save` is refused naming `ligand_ids`."""
    session, sm, orchestrator = completed_job(output_base, JOB_ID)
    orchestrator.candidates = {"heme": [{"component_id": "HEM", "name": "PROTOPORPHYRIN IX", "score": 1.0}]}
    orchestrator.endings.append("failed")
    script(monkeypatch, "1", "y", "y")  # choose HEM; continue with the rerun; execute it

    dispatch({"intent": "search_ligand", "name": "heme"}, "search ligand heme", session, orchestrator)

    assert sm.load_latest_parameters()["ligand_ids"] == ["HEM"]
    assert "ligand_ids" in session.pending_changed_params
    capsys.readouterr()
    script(monkeypatch)
    assert cli._handle_save_results({"name": "trial", "scope": "all"}, session) is False
    assert "ligand_ids" in capsys.readouterr().out
    assert _saved(sm) == []


# ---------------------------------------------------------------------------
# EC2: one save gate, one table of Session states, both front ends
# ---------------------------------------------------------------------------

def _no_job(output_base):
    return InteractiveSession(), False


def _all_clear(output_base):
    session, _sm, _o = completed_job(output_base, JOB_ID)
    return session, False


def _running(output_base):
    session, _sm, _o = completed_job(output_base, JOB_ID)
    return session, True


def _pending(output_base):
    session, _sm, _o = completed_job(output_base, JOB_ID)
    session.pending_changed_params = {"ph", "center"}
    return session, False


def _not_run(output_base):
    session, sm, _o = completed_job(output_base, JOB_ID)
    sm.save_parameters_checkpoint({**PARAMS, "ph": 6.5}, source="interactive_update")
    return session, False


def _first_run_ended(output_base, ending):
    """A fresh Job whose first run ended with *ending* (some Steps ran, so its Parameters ran)."""
    sm = WorkflowStateManager(Path(output_base) / JOB_ID)
    validated = WorkflowParser().validate_workflow({"services": list(SERVICES), "parameters": dict(PARAMS)})
    sm.save_parameters_checkpoint(validated["parameters"], source="initial_parse")
    results = FakeOrchestrator(output_base, ending).execute_workflow(
        {"services": list(SERVICES), "parameters": validated["parameters"]}, job_id=JOB_ID, state_manager=sm
    )
    session = InteractiveSession()
    session.activate(JOB_ID, sm, last_results=results)
    assert sm.parameters_ran()
    return session, False


def _failed(output_base):
    return _first_run_ended(output_base, ("failed", 1))


def _cancelled(output_base):
    return _first_run_ended(output_base, "cancelled")


def _no_results_file(output_base):
    session, sm, _o = completed_job(output_base, JOB_ID)
    (Path(sm.job_dir) / "workflow_results.json").unlink()
    return session, False


def _unreadable_results_file(output_base):
    session, sm, _o = completed_job(output_base, JOB_ID)
    (Path(sm.job_dir) / "workflow_results.json").write_text("{not json", encoding="utf-8")
    return session, False


def _running_and_pending(output_base):
    session, _sm, _o = completed_job(output_base, JOB_ID)
    session.pending_changed_params = {"ph"}
    return session, True


def _pending_and_failed(output_base):
    session, _ = _failed(output_base)
    sm = session.state_manager
    sm.save_parameters_checkpoint({**PARAMS, "ph": 6.5}, source="interactive_update")
    session.pending_changed_params = {"ph"}
    return session, False


# row id -> (builder, expected code, expected extras: changed / revision / status)
TABLE = {
    "no Job": (_no_job, "no_job", {}),
    "a run going (GUI only)": (_running, "running", {}),
    "pending changes": (_pending, "pending_changes", {"changed": ("center", "ph")}),
    "Parameters not run": (_not_run, "parameters_not_run", {"revision": "params"}),
    "last run failed": (_failed, "last_run_not_completed", {"status": "failed"}),
    "last run cancelled": (_cancelled, "last_run_not_completed", {"status": "cancelled"}),
    "no workflow_results.json": (_no_results_file, "last_run_not_completed", {"status": None}),
    "unreadable workflow_results.json": (_unreadable_results_file, "last_run_not_completed", {"status": None}),
    "all clear": (_all_clear, None, {}),
    # the order: the first check that refuses decides
    "a run going and pending changes": (_running_and_pending, "running", {}),
    "pending changes after a failed run": (_pending_and_failed, "pending_changes", {"changed": ("ph",)}),
}


def _build(row, output_base):
    builder, code, extras = TABLE[row]
    session, running = builder(output_base)
    if extras.get("revision") == "params":
        extras = {"revision": session.state_manager.get_parameters_revision()}
    return session, running, code, extras


def _cli_text(code, extras) -> list:
    """The CLI's lines for a refusal (stage design, "The CLI's texts for the codes")."""
    if code == "no_job":
        return ["No active job state manager — cannot save results."]
    if code == "pending_changes":
        return [f"❌ Cannot save: parameters changed since last docking ({', '.join(extras['changed'])}).",
                "   Run 'rerun' first, or 'undo' to revert parameters."]
    if code == "parameters_not_run":
        return [f"❌ Cannot save: the parameters (revision {extras['revision']}) have not been run yet.",
                "   Run 'rerun' first, or 'undo' to the revision the results came from."]
    if code == "last_run_not_completed":
        shown = extras["status"] if extras["status"] is not None else "no results"
        return [f"❌ Cannot save: the last run did not complete (status: {shown}).", "   Run 'rerun' first."]
    raise AssertionError(code)


#: The gate's codes, in the design's order.
CODES = ("no_job", "running", "pending_changes", "parameters_not_run", "last_run_not_completed")
_SESSION_WORD = re.compile(r"\bsessions?\b", re.IGNORECASE)
#: The codes whose GUI text is not pinned word for word, each with a fact the refusal must give the
#: user: these rows check what the message has to say, not how it says it. No refusal may call the
#: stored Job a "session" (R10-18, Stage 23's EC7).
REWORDED = {"no_job": "job", "running": "running", "last_run_not_completed": "run"}


def _gui_text(code, extras):
    """The GUI's text for the codes pinned word for word, else None (see `REWORDED`)."""
    if code == "pending_changes":
        return (f"Parameters changed since the last completed run ({', '.join(extras['changed'])}) — "
                "click **Run Docking** first, or restore a revision.")
    if code == "parameters_not_run":
        return (f"The parameters (revision {extras['revision']}) have not been run yet — the results shown "
                "come from earlier parameters. Click **Run Docking** first, or restore the revision the "
                "results came from.")
    if code in REWORDED:
        return None
    raise AssertionError(code)


def _check_gui_reason(code, extras, reason) -> None:
    """The GUI's refusal for *code*: never a message that calls the Job a "session"; the exact
    text for the codes `_gui_text` pins, and for the three in `REWORDED` a message that names the
    fact the user needs."""
    assert reason, code
    assert not _SESSION_WORD.search(reason), reason
    expected = _gui_text(code, extras)
    if expected is not None:
        assert reason == expected
    else:
        assert REWORDED[code] in reason.lower(), reason


def _gui_state(session, running) -> GuiSession:
    state = GuiSession(worker_cap=WorkerCap(10, "compose"))
    state.interactive_session = session
    state.job_id = state.viewed_job_id = session.job_id
    if running:
        state.bridge = RunningBridge()
    return state


def test_the_save_gate_interface():
    """EC2: `save_block`, `SaveBlock` and `SAVE_BLOCK_CODES`, re-exported from the package."""
    import services.llm_orchestrator as pkg
    from services.llm_orchestrator.interactive_session import SAVE_BLOCK_CODES, SaveBlock, save_block

    assert pkg.save_block is save_block and pkg.SaveBlock is SaveBlock
    assert SAVE_BLOCK_CODES == CODES
    block = SaveBlock("pending_changes", changed=("ph",))
    assert (block.code, block.changed, block.revision, block.status) == ("pending_changes", ("ph",), None, None)
    with pytest.raises(FrozenInstanceError):
        block.code = "no_job"


@pytest.mark.parametrize("row", list(TABLE))
def test_save_block_decides_each_session_state(output_base, row):
    """EC2: the shared table through `save_block(session, running=...)`: the code, and the
    sorted pending keys, the Parameters' Revision, or the status on disk."""
    from services.llm_orchestrator.interactive_session import save_block

    session, running, code, extras = _build(row, output_base)

    block = save_block(session, running=running)

    if code is None:
        assert block is None
        return
    assert block is not None and block.code == code
    assert block.changed == tuple(extras.get("changed", ()))
    assert block.revision == extras.get("revision")
    assert block.status == extras.get("status")


CLI_ROWS = [row for row, (builder, _c, _e) in TABLE.items() if builder not in (_running, _running_and_pending)]


@pytest.mark.parametrize("row", CLI_ROWS)
def test_the_cli_save_refuses_with_the_gate_code_before_any_question(monkeypatch, output_base, capsys, row):
    """EC2: the CLI's `_handle_save_results` gives the same allow-or-refuse as the gate, in its own
    words, before asking for a name; the CLI too refuses when the last run did not complete.
    The `running` rows are GUI only: the CLI runs in the foreground."""
    session, running, code, extras = _build(row, output_base)
    job_dir = session.state_manager.job_dir if session.state_manager else None
    before = folder_snapshot(job_dir) if job_dir else None
    script(monkeypatch)  # no answers: a name question would fail the test

    if code is None:
        assert cli._handle_save_results({"name": "trial", "scope": "all"}, session) is True
        assert "✅ Saved bundle 'trial'" in capsys.readouterr().out
        return

    ok = cli._handle_save_results({"name": None, "scope": "all"}, session)

    assert ok is False
    out = capsys.readouterr().out
    for line in _cli_text(code, extras):
        assert line in out.splitlines()
    if job_dir:
        assert folder_snapshot(job_dir) == before


@pytest.mark.parametrize("row", list(TABLE))
def test_the_gui_save_refuses_with_the_gate_code_and_its_message(output_base, row):
    """EC2: the GUI's `save_block_reason` and `plan_save` give the same allow-or-refuse as the
    gate, each code with its own message (two pinned word for word, the three in `REWORDED` by
    the fact they name), and `plan_save` repeats it after "Cannot save:"."""
    session, running, code, extras = _build(row, output_base)
    state = _gui_state(session, running)

    reason = save_results.save_block_reason(state, output_base)
    reply, job = save_results.plan_save(state, output_base, "trial", "all")

    if code is None:
        assert reason is None and reply is None and job is not None
        return
    _check_gui_reason(code, extras, reason)
    assert reply == f"Cannot save: {reason}" and job is None


#: One row per code, each on its own Job folder: no two refusals may read alike.
DISTINCT_ROWS = ["no Job", "a run going (GUI only)", "pending changes", "Parameters not run", "last run failed"]


def test_each_save_refusal_has_its_own_gui_message(tmp_path):
    """EC2: the five codes are five messages, so a user can tell the states apart (the
    texts pinned word for word and those in `REWORDED` alike)."""
    reasons = {}
    for number, row in enumerate(DISTINCT_ROWS):
        base = tmp_path / f"row{number}"
        base.mkdir()
        session, running, code, extras = _build(row, base)

        reason = save_results.save_block_reason(_gui_state(session, running), base)

        _check_gui_reason(code, extras, reason)
        reasons[code] = reason

    assert sorted(reasons) == sorted(CODES)
    assert len(set(reasons.values())) == len(reasons), reasons


def test_the_gui_reads_the_last_run_from_the_sessions_own_job_folder(tmp_path):
    """EC2 (design: the GUI reads `workflow_results.json` from `state_manager.job_dir`): the gate
    looks at the Session's Job folder, whatever `output_base` the caller passes."""
    jobs = tmp_path / "jobs"
    session, _ = _failed(jobs)
    state = _gui_state(session, False)
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / JOB_ID).mkdir(parents=True)
    (elsewhere / JOB_ID / "workflow_results.json").write_text(json.dumps({"status": "completed"}))

    reason = save_results.save_block_reason(state, elsewhere)

    _check_gui_reason("last_run_not_completed", {}, reason)
    assert reason == save_results.save_block_reason(state, jobs)
