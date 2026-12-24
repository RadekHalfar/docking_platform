"""Stage 9, what the two front ends decide from the run record: EC3 to EC8, EC10, EC15.

Real runs on an orchestrator built by `harness.orchestrator` on the Tool fake `FakeTools`; the
CLI's dispatch with scripted `input()`, and `ui/core` with a plain `GuiSession`.

Amended 2026-12-24 (`/amend-acceptance 9`) for the one rerun rule and the GUI's words (Stage 23
EC1 and EC7): the interrupted run of EC6/EC7 is now the one a changed `protein_id` plans, because
a bare `rerun` with nothing changed plans nothing, and the GUI's refusal calls the stored Job a
Job. See `docs/stages/9/acceptance.md`.

    python3 -m pytest tests/acceptance/9/test_stage9_sessions.py -p no:cacheprovider
"""

from __future__ import annotations

import shutil

import pytest
from stage9_support import (
    ALL_STEPS,
    DAMAGED,
    DOCK,
    DRIVERS,
    NEW_CENTER,
    NOTHING_TO_REDOCK,
    PARAMS,
    PROTEIN_STEPS,
    RECORD,
    CliDriver,
    GuiDriver,
    change,
    ending,
    new_job,
    run,
)

from services.llm_orchestrator import InteractiveSession, WorkflowStateManager
from services.llm_orchestrator.interactive_session import SAVE_BLOCK_CODES, SaveBlock, save_block
from services.llm_orchestrator.workflow_definition import CORE_PARAMS

pytestmark = pytest.mark.acceptance

CLI_RUNNING = ["❌ Cannot save: a run of this job has not finished (it is still going, or was interrupted).",
               "   Wait for it, or run 'rerun'."]
#: The GUI's refusal. R10-18 (Stage 23 EC7): a user-visible GUI string calls a stored Job a "Job",
#: never a "session", so the sentence is compared with the case of that one word left free.
GUI_RUNNING = ("A run of this job has not finished — wait for it, or if it was interrupted, "
               "click **Run Docking** again.")
CLI_NOTHING = "  The results on disk come from these parameters: nothing to rerun."
CLI_RERUN = "Type 'rerun' to re-execute affected steps."


@pytest.fixture(params=list(DRIVERS))
def front(request, tmp_path, monkeypatch):
    return DRIVERS[request.param](tmp_path / "out", monkeypatch)


@pytest.fixture
def gui(tmp_path, monkeypatch):
    return GuiDriver(tmp_path / "out", monkeypatch)


@pytest.fixture
def cli(tmp_path, monkeypatch):
    return CliDriver(tmp_path / "out", monkeypatch)


def _assert_refused_as_running(front, saved, text):
    assert saved is False
    if front.name == "cli":
        assert [line for line in text.splitlines() if line.strip()] == CLI_RUNNING
    else:
        assert text.lower() == f"Cannot save: {GUI_RUNNING}".lower(), text
        assert "session" not in text.lower(), text


def _plans_the_rest_of(steps, asked, first: str) -> bool:
    """*steps* is a plan that holds every Step of *asked* from *first* on, in Workflow order, and
    no Step the run was not asked for (Stage 23 EC1: "both alike, *k*..5 included, and adds nothing
    the Job was not asked for"; EC7 plans all of an interrupted run's Steps again, so the asked
    Steps before *first* may be there too)."""
    rest = [step for step in asked if ALL_STEPS.index(step) >= ALL_STEPS.index(first)]
    planned = list(steps or [])
    return (set(rest) <= set(planned) <= set(asked)
            and planned == [step for step in ALL_STEPS if step in planned])


# ---------------------------------------------------------------------------
# EC3: an exact Load
# ---------------------------------------------------------------------------

def test_load_with_nothing_changed_since_the_run_has_nothing_to_redock(gui):
    """EC3: "nothing changed since the completed run → nothing pending, Run Docking answers
    "nothing to redock""."""
    gui.start()
    loaded = gui.another()

    assert loaded.pending == set() and loaded.plan() is None and loaded.reply == NOTHING_TO_REDOCK


def test_load_after_a_cancelled_redock_plan_has_exactly_its_change_pending(gui):
    """EC3: "a redock plan for a new `center` that was cancelled → exactly `{center}` pending, and
    the plan is dock + visualize"."""
    gui.start()
    gui.change(center=NEW_CENTER)
    loaded = gui.another()

    assert loaded.pending == {"center"} and loaded.save()[0] is False
    assert loaded.rerun() == DOCK
    assert loaded.pending == set() and loaded.save()[0] is True


def test_load_after_an_undo_of_a_change_that_never_ran_has_nothing_pending(gui):
    """EC3: what is pending is what differs from what ran, whatever Revisions were written since."""
    gui.start()
    first = gui.sm.get_parameters_revision()
    gui.change(center=NEW_CENTER)
    gui.undo(first)
    loaded = gui.another()

    assert loaded.pending == set() and loaded.plan() is None and loaded.reply == NOTHING_TO_REDOCK
    assert loaded.save()[0] is True


def test_load_of_a_job_the_cli_ran(cli, tmp_path, monkeypatch):
    """EC3 across front ends: the record is the Job's, not the Session's."""
    cli.start()
    cli.change(center=NEW_CENTER)
    loaded = GuiDriver(cli.output_base, monkeypatch)
    loaded.open(cli.job_dir)

    assert loaded.pending == {"center"}


# ---------------------------------------------------------------------------
# EC4: an exact undo; EC15: changed back
# ---------------------------------------------------------------------------

def test_undo_of_a_change_that_ran_leaves_exactly_that_change_pending(front):
    """EC4: "after a change of `center` completed too, `undo A` leaves exactly `{center}` pending"."""
    front.start()
    first = front.sm.get_parameters_revision()
    front.change(center=NEW_CENTER)
    assert front.rerun() == DOCK

    text = front.undo(first)

    assert front.pending == {"center"}
    if front.name == "cli":
        assert CLI_RERUN in text and CLI_NOTHING not in text
    else:
        assert "click **Run Docking** to rerun with the restored parameters." in text
    assert front.save()[0] is False
    assert front.rerun() == DOCK
    assert front.pending == set() and front.save()[0] is True


def test_undo_of_a_change_that_never_ran_leaves_nothing_pending_and_can_be_saved(front):
    """EC4: "After a change of `center` that never ran, `undo A` leaves nothing pending and a save
    is allowed", with the design's new texts."""
    front.start()
    first = front.sm.get_parameters_revision()
    front.change(center=NEW_CENTER)

    text = front.undo(first)

    assert front.pending == set()
    if front.name == "cli":
        assert CLI_NOTHING in text.splitlines() and CLI_RERUN not in text
    else:
        assert text == f"Restored revision {first}. The results come from these parameters — nothing to rerun."
    assert front.save()[0] is True and front.saved() == ["trial"]


def test_a_change_set_back_leaves_nothing_pending_and_can_be_saved(front):
    """EC15: "`center` changed, not run, then set back to A's value leaves nothing pending in both
    front ends, and a save is allowed"."""
    front.start()
    front.change(center=NEW_CENTER)
    assert front.pending == {"center"}

    front.change(center=list(PARAMS["center"]))

    assert front.pending == set()
    assert front.save()[0] is True


# ---------------------------------------------------------------------------
# EC5: a run that did not complete still counts
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("how", ["failed:prepare_proteins", "failed", "cancelled"])
def test_undo_after_a_run_that_did_not_complete_keeps_its_change_pending(front, how):
    """EC5: "Revision A completed; then `protein_id` changed and that Rerun failed or was stopped
    after its download Step. `undo A` leaves `protein_id` pending: the files on disk are the other
    protein's"."""
    front.start()
    first = front.sm.get_parameters_revision()
    front.change(protein_id="1HSG")
    front.rerun(how)

    front.undo(first)

    assert front.pending == {"protein_id"} and front.save()[0] is False
    assert front.another().sm.pending_parameters() == {"protein_id"}
    assert front.rerun() == PROTEIN_STEPS
    assert front.pending == set() and front.save()[0] is True


# ---------------------------------------------------------------------------
# EC6 and EC7: a run that has not ended
# ---------------------------------------------------------------------------

def _without_lock_files(_folder, names):
    """What `copytree` leaves out of a killed process's Job folder: its lock files. A live run's
    lock dies with the process (Stage 23's EC2 and fork 2), and on Windows a locked file cannot
    be read."""
    return [name for name in names if ".lock" in name]


@pytest.fixture(params=["Ctrl+C", "killed"])
def interrupted_job(request, cli, tmp_path):
    """A completed Job whose Rerun ended without an end, at the protein's preparation: by Ctrl+C
    there, or killed there (the folder as it is at that moment).

    The Rerun is the one a changed `protein_id` plans (Steps `PROTEIN_STEPS`), because with the one
    rerun rule a bare `rerun` with nothing changed plans nothing (Stage 23 EC1). Starting that Rerun
    consumes the pending change and interrupting it does not put it back, so the Job has nothing
    pending — EC7's "with no Parameters change" — and the Step that did not complete is the
    protein's preparation."""
    cli.start()
    cli.change(protein_id="1HSG")
    if request.param == "Ctrl+C":
        with pytest.raises(KeyboardInterrupt):
            cli.rerun("interrupted:prepare_proteins")
        return cli.job_dir
    killed = tmp_path / "killed" / cli.job_dir.name
    cli.tools.hooks["prepare_proteins"] = lambda: shutil.copytree(cli.job_dir, killed,
                                                                  ignore=_without_lock_files)
    cli.rerun()
    cli.tools.hooks.clear()
    return killed


@pytest.fixture(params=list(DRIVERS))
def opened(request, interrupted_job, monkeypatch):
    """Either front end, opened on the interrupted Job."""
    driver = DRIVERS[request.param](interrupted_job.parent, monkeypatch)
    driver.open(interrupted_job)
    return driver


def test_a_save_after_an_interrupted_run_is_refused(opened):
    """EC6(a), R3-3: "`save_block` returns `last_run_not_completed` with status `running`, although
    `workflow_results.json` says `completed`. ... Both front ends refuse and write no bundle". With
    nothing pending, only the un-ended run can refuse the save."""
    assert '"completed"' in (opened.job_dir / "workflow_results.json").read_text()
    assert opened.pending == set()

    assert save_block(opened.session) == SaveBlock("last_run_not_completed", status="running")
    _assert_refused_as_running(opened, *opened.save())
    assert opened.saved() == []


def test_the_steps_of_an_interrupted_run_are_planned_again_and_then_it_can_be_saved(opened):
    """EC7: "with no Parameters change, both front ends plan the interrupted run's Steps again (the
    GUI does not answer "nothing to redock"), and once that Rerun completes a save is allowed". The
    plan is the interrupted run's own Steps, from the protein's preparation on, and no Step that run
    was not asked for (today the CLI plans every Step instead, through its `CORE_PARAMS` fallback)."""
    planned = opened.rerun()
    assert _plans_the_rest_of(planned, PROTEIN_STEPS, "prepare_protein"), planned

    assert opened.pending == set() and save_block(opened.session) is None
    assert opened.save()[0] is True and opened.saved() == ["trial"]


def test_a_smaller_rerun_after_an_interrupted_run_still_plans_its_steps(opened):
    """Design: "Rerun planning adds an un-ended run's Steps to the unfinished Steps", kept by
    Stage 23 EC1 ("a smaller rerun still plans its Steps"): a dock-only change after a Rerun
    interrupted at the protein's preparation still plans that preparation, in both front ends.
    Nothing else is pending, so only the un-ended run can put it in the plan."""
    if opened.name == "cli":
        opened.dispatch({"intent": "set_docking_algorithm", "name": "vina", "rerun": True}, "dock with vina", "y")
        planned = opened.planned[-1] if opened.planned else []
    else:
        opened.change(center=NEW_CENTER)
        planned = opened.plan()

    assert _plans_the_rest_of(planned, PROTEIN_STEPS, "prepare_protein"), planned


def test_an_interrupted_rerun_of_a_change_is_refused_as_running_then_redone(front):
    """EC6(a) in the Session that ran it: the un-ended run is named before the pending change."""
    front.start()
    front.change(center=NEW_CENTER)
    with pytest.raises(KeyboardInterrupt):
        front.rerun("interrupted")

    _assert_refused_as_running(front, *front.save())
    other = front.another()
    _assert_refused_as_running(other, *other.save())
    assert front.rerun() == DOCK
    assert front.pending == set() and front.save()[0] is True


@pytest.mark.parametrize("other_name", list(DRIVERS))
def test_a_save_from_a_second_session_during_a_run_is_refused(cli, monkeypatch, other_name):
    """EC6(b), R3-5: "for a second Session on the same Job while a run is going"; once the run has
    completed the same Session may save. The run is the one a changed `center` plans, since a bare
    `rerun` with nothing changed plans nothing (Stage 23 EC1); the second Session only saves, so
    the one-run-at-a-time rule (Stage 23 EC2) refuses nothing here."""
    cli.start()
    other = DRIVERS[other_name](cli.output_base, monkeypatch)
    other.open(cli.job_dir)
    assert save_block(other.session) is None
    cli.change(center=NEW_CENTER)
    seen = []

    def mid_run():
        seen.append((save_block(other.session), other.save(), other.saved()))

    cli.tools.hooks["run_docking"] = mid_run
    cli.rerun()

    block, refusal, bundles = seen[0]
    assert block == SaveBlock("last_run_not_completed", status="running")
    _assert_refused_as_running(other, *refusal)
    assert bundles == []
    assert save_block(other.session) is None and other.save()[0] is True


def test_the_order_of_the_save_gate_and_its_codes(tmp_path):
    """EC6: "`SAVE_BLOCK_CODES` is unchanged"; public interface: `no_job`; `running`; the un-ended
    run; `pending_changes`; `parameters_not_run`; `last_run_not_completed`."""
    assert SAVE_BLOCK_CODES == ("no_job", "running", "pending_changes", "parameters_not_run",
                                "last_run_not_completed")
    assert save_block(InteractiveSession()).code == "no_job"
    sm = new_job(tmp_path)
    (sm.job_dir / "workflow_results.json").write_text('{"status": "completed"}')
    run(sm)
    change(sm, center=NEW_CENTER)
    session = InteractiveSession()
    session.activate(sm.job_dir.name, sm)
    assert save_block(session).code == "parameters_not_run"
    session.pending_changed_params = {"center"}
    assert save_block(session).code == "pending_changes"
    sm.begin_run(DOCK)
    assert save_block(session) == SaveBlock("last_run_not_completed", status="running")
    assert save_block(session, running=True).code == "running"


@pytest.mark.parametrize("status", ["failed", "cancelled"])
def test_a_run_that_ended_is_refused_with_its_own_status(front, status):
    """EC6 the other way: a first run that ended is not "running"."""
    front.start(status)
    assert save_block(front.session) == SaveBlock("last_run_not_completed", status=status)


# ---------------------------------------------------------------------------
# refresh_pending
# ---------------------------------------------------------------------------

def test_refresh_pending_follows_the_record(tmp_path):
    """Public interface: `refresh_pending` "sets `pending_changed_params` to
    `recorded_pending_parameters()`", whatever it held and whatever *changed* says."""
    sm = new_job(tmp_path)
    run(sm)
    change(sm, center=NEW_CENTER)
    session = InteractiveSession()
    session.activate(sm.job_dir.name, sm)
    session.pending_changed_params = {"ph"}
    session.refresh_pending()
    assert session.pending_changed_params == {"center"}
    session.refresh_pending({"exhaustiveness"})
    assert session.pending_changed_params == {"center"}


def test_refresh_pending_adds_when_the_record_cannot_say(tmp_path):
    """Public interface: "when that is None, adds *changed*, or `pending_parameters()` when
    *changed* is not given" (EC8)."""
    sm = new_job(tmp_path)
    session = InteractiveSession()
    session.activate(sm.job_dir.name, sm)
    session.pending_changed_params = {"ph"}
    session.refresh_pending({"cpu"})
    assert session.pending_changed_params == {"ph", "cpu"}
    session.refresh_pending(set())
    assert session.pending_changed_params == {"ph", "cpu"}
    session.refresh_pending()
    assert session.pending_changed_params == {"ph", "cpu"} | CORE_PARAMS


# ---------------------------------------------------------------------------
# EC8: rollback, through the front ends
# ---------------------------------------------------------------------------

def test_undo_after_the_record_was_deleted_marks_every_core_parameter(front):
    """EC8 (rollback, P-5.6): "Deleting `run_record.json` from a recorded Job restores exactly that"."""
    front.start()
    first = front.sm.get_parameters_revision()
    front.change(center=NEW_CENTER)
    assert (front.job_dir / RECORD).exists()
    (front.job_dir / RECORD).unlink()

    front.undo(first)

    assert front.pending >= CORE_PARAMS and front.save()[0] is False
    assert front.rerun() == ALL_STEPS


def test_load_after_the_record_was_deleted_marks_every_core_parameter(gui):
    """EC8, Load."""
    gui.start()
    gui.change(center=NEW_CENTER)
    assert (gui.job_dir / RECORD).exists()
    (gui.job_dir / RECORD).unlink()

    assert gui.another().pending == set(CORE_PARAMS)


# ---------------------------------------------------------------------------
# EC10: a damaged record, through the front ends
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("damage", list(DAMAGED))
def test_the_save_gate_refuses_a_damaged_record(tmp_path, damage):
    """EC10: "a save is refused (`last_run_not_completed`)"; public interface: `status=None`."""
    sm = new_job(tmp_path)
    run(sm)
    (sm.job_dir / "workflow_results.json").write_text('{"status": "completed"}')
    session = InteractiveSession()
    session.activate(sm.job_dir.name, sm)
    assert save_block(session) is None
    (sm.job_dir / RECORD).write_bytes(DAMAGED[damage])

    assert save_block(session) == SaveBlock("last_run_not_completed", status=None)


@pytest.mark.parametrize("damage", ["not JSON", "a run without its fields"])
@pytest.mark.parametrize("changed", [False, True], ids=["nothing changed", "center changed"])
def test_a_damaged_record_is_replaced_by_the_next_run_and_saving_works(front, changed, damage):
    """EC10: "never raises from Load or the gate: pending is EC8's answer, a save is refused ..., and
    the next run starts a fresh record, after which saving works. While it is damaged, both front
    ends plan every Step again, even with no Parameters change"."""
    front.start()
    (front.job_dir / RECORD).write_bytes(DAMAGED[damage])
    opened = front.another()
    assert opened.pending == set()
    assert opened.save()[0] is False and opened.saved() == []

    if changed:
        opened.change(center=NEW_CENTER)
    assert opened.rerun() == ALL_STEPS

    assert [(r["run"], r["status"]) for r in WorkflowStateManager(front.job_dir).list_runs()] == [(1, "completed")]
    assert opened.pending == set() and opened.save()[0] is True


def test_load_of_a_damaged_record_with_unrun_parameters_marks_every_core_parameter(gui):
    """EC10 on EC8's other branch."""
    gui.start()
    gui.change(center=NEW_CENTER)
    (gui.job_dir / RECORD).write_bytes(DAMAGED["not JSON"])

    assert gui.another().pending == set(CORE_PARAMS)


def test_a_first_run_that_was_interrupted_can_be_run_again(cli, monkeypatch):
    """EC7 with EC8: no completed run yet, and the Steps that did not run are planned. The run was
    interrupted at the dock, so the plan holds the dock and the visualization; EC7 may add the
    Steps before them too (Stage 23 EC1: "*k*..5 included")."""
    with ending(cli.tools, "interrupted"), pytest.raises(KeyboardInterrupt):
        cli.start()
    (job_dir,) = cli.output_base.iterdir()
    gui = GuiDriver(cli.output_base, monkeypatch, tools=cli.tools)
    gui.open(job_dir)

    _assert_refused_as_running(gui, *gui.save())
    planned = gui.rerun()
    assert _plans_the_rest_of(planned, ALL_STEPS, "dock"), planned
    assert gui.save()[0] is True
