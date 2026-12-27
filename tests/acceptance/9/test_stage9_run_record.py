"""Stage 9, the run record and what is derived from it: EC1, EC2 (one answer), EC5, EC8, EC9, EC10.

`execute_workflow` for the write side, the orchestrator built by `harness.orchestrator` on the Tool
fake `FakeTools`; `WorkflowStateManager` on a temp folder for the rule and its fallbacks.

    python3 -m pytest tests/acceptance/9/test_stage9_run_record.py -p no:cacheprovider
"""

from __future__ import annotations

import json
import threading
from datetime import datetime

import pytest
from stage9_support import (
    ALL_STEPS,
    DAMAGED,
    DOCK,
    JOB_ID,
    NEW_CENTER,
    PARAMS,
    RECORD,
    FakeTools,
    change,
    ending,
    make_orchestrator,
    new_job,
    run,
    steps_ran,
)

from services.llm_orchestrator import WorkflowStateManager
from services.llm_orchestrator.workflow_definition import CORE_PARAMS

pytestmark = pytest.mark.acceptance

RUN_FIELDS = {"run", "status", "started_at", "ended_at", "services", "services_executed",
              "parameters_revisions", "end_revision", "preparation_version"}


def _execute(tmp_path, sm, tools, services=ALL_STEPS, **kwargs):
    return make_orchestrator(tmp_path, tools).execute_workflow(
        {"services": list(services), "parameters": dict(PARAMS)}, job_id=JOB_ID, state_manager=sm, **kwargs)


def _record(sm) -> dict:
    return json.loads((sm.job_dir / RECORD).read_text(encoding="utf-8"))


def _is_time(text) -> bool:
    return datetime.fromisoformat(text).tzinfo is not None


def _assert_pending(sm, recorded, pending):
    """The three answers, and EC2: "`parameters_ran()` is `not pending_parameters()`"."""
    assert sm.recorded_pending_parameters() == recorded
    assert sm.pending_parameters() == pending
    assert sm.parameters_ran() is (not pending)


# ---------------------------------------------------------------------------
# EC1: a run is recorded when it starts and when it ends
# ---------------------------------------------------------------------------

def test_a_run_is_recorded_as_running_before_its_first_step_calls_a_tool(tmp_path):
    """EC1: "is in `<job>/run_record.json` as `running` before its first Step calls a tool"; the
    running shape of "Data shapes"."""
    sm, tools, seen = new_job(tmp_path), FakeTools(), []
    tools.hooks["download_structures"] = lambda: seen.append((_record(sm), sm.unended_run()))

    _execute(tmp_path, sm, tools)

    assert tools.calls[0] == "download_structures"
    record, unended = seen[0]
    assert record["version"] == 1 and record["job_id"] == JOB_ID
    (entry,) = record["runs"]
    assert set(entry) == RUN_FIELDS
    assert _is_time(entry["started_at"])
    assert {k: entry[k] for k in RUN_FIELDS - {"started_at"}} == {
        "run": 1, "status": "running", "ended_at": None, "services": ALL_STEPS, "services_executed": [],
        "parameters_revisions": [1], "end_revision": None, "preparation_version": None,
    }
    assert unended == entry


def test_a_completed_run_is_recorded_with_every_field(tmp_path):
    """EC1: "and as `completed` ... with the fields of "Data shapes", after it returns"."""
    sm = new_job(tmp_path)

    assert _execute(tmp_path, sm, FakeTools())["status"] == "completed"

    assert sm.run_record_file == sm.job_dir / RECORD
    record = _record(sm)
    assert record["version"] == 1 and record["job_id"] == JOB_ID
    (entry,) = record["runs"]
    assert set(entry) == RUN_FIELDS
    assert _is_time(entry["started_at"]) and _is_time(entry["ended_at"])
    assert {k: entry[k] for k in RUN_FIELDS - {"started_at", "ended_at"}} == {
        "run": 1, "status": "completed", "services": ALL_STEPS, "services_executed": ALL_STEPS,
        "parameters_revisions": [1], "end_revision": sm.get_current_revision(),
        "preparation_version": {"receptor": 2, "ligand": 2},
    }
    assert sm.list_runs() == [entry] and sm.unended_run() is None


@pytest.mark.parametrize("how, status, executed, preparation", [
    ("failed:download_structures", "failed", [], {"receptor": None, "ligand": None}),
    ("failed:run_docking", "failed", ALL_STEPS[:3], {"receptor": 2, "ligand": 2}),
    ("cancelled", "cancelled", ALL_STEPS[:3], {"receptor": 2, "ligand": 2}),
])
def test_a_run_that_did_not_complete_is_recorded_with_the_steps_that_ran(
        tmp_path, how, status, executed, preparation):
    """EC1: "... `failed` or `cancelled`"; `preparation_version` null where the Step never ran."""
    sm, tools = new_job(tmp_path), FakeTools()

    with ending(tools, how):
        _execute(tmp_path, sm, tools)

    (entry,) = sm.list_runs()
    assert (entry["status"], entry["services_executed"]) == (status, executed)
    assert entry["preparation_version"] == preparation
    assert entry["end_revision"] == sm.get_current_revision() and _is_time(entry["ended_at"])


def test_a_stop_between_steps_is_recorded_as_cancelled(tmp_path):
    """EC1: the GUI's Stop (`cancel_event`) during the download."""
    sm, tools, stop = new_job(tmp_path), FakeTools(), threading.Event()
    tools.hooks["download_structures"] = stop.set

    _execute(tmp_path, sm, tools, cancel_event=stop)

    (entry,) = sm.list_runs()
    assert (entry["status"], entry["services_executed"]) == ("cancelled", ["get_input_files"])


def test_each_call_appends_one_run_with_its_own_steps_and_revision(tmp_path):
    """EC1: "Each call appends one run"; `services_executed` "is this run's own Steps, not the
    merged list"; `preparation_version` comes from the Job's merged results."""
    sm, tools = new_job(tmp_path), FakeTools()
    _execute(tmp_path, sm, tools)
    first = sm.list_runs()[0]
    revision = change(sm, center=NEW_CENTER)

    result = _execute(tmp_path, sm, tools, services=DOCK)

    assert result["services_executed"] == ALL_STEPS  # the merged list
    runs = sm.list_runs()
    assert runs[0] == first and len(runs) == 2
    assert runs[1]["run"] == 2 and runs[1]["status"] == "completed"
    assert runs[1]["services"] == runs[1]["services_executed"] == DOCK
    assert runs[1]["parameters_revisions"] == [revision]
    assert runs[1]["preparation_version"] == {"receptor": 2, "ligand": 2}


def test_a_run_without_a_state_manager_writes_no_record(tmp_path):
    """EC1: "A run without a `WorkflowStateManager` (the box picker's preparation) writes no record"."""
    result = _execute(tmp_path, None, FakeTools(), services=["get_input_files", "prepare_protein"])

    assert result["status"] == "completed"
    assert (tmp_path / JOB_ID / "workflow_results.json").exists() and not (tmp_path / JOB_ID / RECORD).exists()


def test_the_record_leaves_the_revisions_alone(tmp_path):
    """Design: "The manifest, the checkpoints and Revision numbering are untouched"."""
    sm = new_job(tmp_path)
    _execute(tmp_path, sm, FakeTools())

    events = [(r["revision"], r["event_type"], r["details"].get("step")) for r in sm.list_revisions()]
    assert events == [(1, "parameters_update", None)] + [
        (n, "state_update", step) for n, step in enumerate(ALL_STEPS, 2)]


def test_a_run_whose_results_could_not_be_written_stays_running(tmp_path):
    """Design, fail closed: "The end is recorded only after `workflow_results.json` was written; if
    either write fails the run stays `running`"."""
    sm = new_job(tmp_path)
    (sm.job_dir / "workflow_results.json").mkdir()  # no file can replace it

    _execute(tmp_path, sm, FakeTools())

    assert sm.unended_run() is not None and sm.unended_run()["run"] == 1


def test_a_run_that_cannot_be_recorded_does_not_run(tmp_path):
    """Design: "if that write fails, the run fails rather than running unrecorded"."""
    sm, tools = new_job(tmp_path), FakeTools()
    (sm.job_dir / RECORD).mkdir()

    result = _execute(tmp_path, sm, tools)

    assert result["status"] == "failed" and result["errors"] and tools.calls == []


def test_a_parameters_change_during_a_run_is_in_the_record(tmp_path):
    """Design: "Each Step that re-reads the Parameters adds their Revision if it is new, so a change
    made mid-run is seen": the Poses may come from either, so the changed key is pending (Q2)."""
    sm, tools, changed = new_job(tmp_path), FakeTools(), []
    tools.hooks["prepare_ligands"] = lambda: changed.append(change(sm, center=NEW_CENTER))

    _execute(tmp_path, sm, tools)

    (entry,) = sm.list_runs()
    assert entry["status"] == "completed" and entry["parameters_revisions"] == [1, changed[0]]
    _assert_pending(sm, {"center"}, {"center"})


# ---------------------------------------------------------------------------
# The record's own interface
# ---------------------------------------------------------------------------

def test_begin_note_and_end_a_run(tmp_path):
    """Public interface: `begin_run`, `note_run_parameters`, `end_run`, `list_runs`, `unended_run`."""
    sm = new_job(tmp_path)
    assert sm.list_runs() == [] and sm.unended_run() is None

    assert sm.begin_run(DOCK) == 1
    before = (sm.run_record_file.read_bytes(), sm.run_record_file.stat().st_mtime_ns)
    sm.note_run_parameters(1)
    assert (sm.run_record_file.read_bytes(), sm.run_record_file.stat().st_mtime_ns) == before
    revision = change(sm, ph=6.5)
    sm.note_run_parameters(1)
    assert sm.unended_run()["parameters_revisions"] == [1, revision]

    sm.end_run(1, "failed", ["dock"], {"receptor": 2, "ligand": None})
    assert sm.unended_run() is None
    assert sm.list_runs()[0]["preparation_version"] == {"receptor": 2, "ligand": None}
    assert sm.begin_run(ALL_STEPS) == 2
    assert [r["run"] for r in sm.list_runs()] == [1, 2]


def test_only_the_latest_run_can_be_unended(tmp_path):
    """Public interface: `unended_run` is "the latest run while its status is `running`, else
    None": an interrupted run that a later one followed does not count."""
    sm = new_job(tmp_path)
    run(sm, status=None)
    run(sm)
    assert sm.list_runs()[0]["status"] == "running" and sm.unended_run() is None


def test_the_steps_to_redo_are_an_unended_runs(tmp_path):
    """Public interface: `steps_to_redo` is "an un-ended run's `services`, every Workflow Step when
    the record is damaged, else `[]`" (damaged: the EC10 checks)."""
    sm = new_job(tmp_path)
    assert sm.steps_to_redo() == []
    number = sm.begin_run(DOCK)
    assert sm.steps_to_redo() == DOCK
    sm.end_run(number, "failed", [], {"receptor": None, "ligand": None})
    assert sm.steps_to_redo() == []
    run(sm)
    assert sm.steps_to_redo() == []


def test_a_job_without_parameters_records_no_revision(tmp_path):
    """Data shapes: "`parameters_revisions` is empty only when no Parameters were ever checkpointed"."""
    sm = WorkflowStateManager(tmp_path / JOB_ID)
    run(sm)
    assert sm.list_runs()[0]["parameters_revisions"] == []
    assert sm.parameters_ran() is True and sm.pending_parameters() == set()


def test_the_record_is_read_by_a_manager_opened_later(tmp_path):
    """Goal: the answer "is a stored fact": another process gets the same one."""
    sm = new_job(tmp_path)
    run(sm)
    change(sm, center=NEW_CENTER)
    _assert_pending(WorkflowStateManager(sm.job_dir), {"center"}, {"center"})


# ---------------------------------------------------------------------------
# The rule
# ---------------------------------------------------------------------------

def test_nothing_is_pending_after_a_completed_run(tmp_path):
    sm = new_job(tmp_path)
    run(sm)
    _assert_pending(sm, set(), set())


def test_exactly_what_differs_from_the_completed_run_is_pending(tmp_path):
    sm = new_job(tmp_path)
    run(sm)
    change(sm, center=NEW_CENTER)
    _assert_pending(sm, {"center"}, {"center"})
    change(sm, ph=6.5)
    _assert_pending(sm, {"center", "ph"}, {"center", "ph"})


def test_a_change_set_back_counts_as_run_again(tmp_path):
    """EC15 at the record: set back to the completed run's value, nothing is pending."""
    sm = new_job(tmp_path)
    run(sm)
    change(sm, center=NEW_CENTER)
    change(sm, center=list(PARAMS["center"]))
    _assert_pending(sm, set(), set())


def test_undo_is_measured_against_the_last_completed_run(tmp_path):
    """EC4 at the record: the change ran, so undoing it is pending; it never ran, so it is not."""
    sm = new_job(tmp_path)
    run(sm)
    second = change(sm, center=NEW_CENTER)
    sm.restore_revision(1)
    _assert_pending(sm, set(), set())
    sm.restore_revision(second)
    run(sm, steps=DOCK)
    sm.restore_revision(1)
    _assert_pending(sm, {"center"}, {"center"})


@pytest.mark.parametrize("status", ["failed", "cancelled", None], ids=["failed", "cancelled", "interrupted"])
def test_a_run_that_did_not_complete_counts_after_an_undo(tmp_path, status):
    """EC5: the completed run's Revision is restored, but a later run's Steps overwrote files."""
    sm = new_job(tmp_path)
    run(sm)
    change(sm, protein_id="1HSG")
    run(sm, status, steps=["get_input_files"])
    sm.restore_revision(1)
    _assert_pending(sm, {"protein_id"}, {"protein_id"})


def test_every_run_after_the_completed_one_counts(tmp_path):
    """The rule: "the union, over every Parameters Revision used by C or by any run after C"."""
    sm = new_job(tmp_path)
    run(sm)
    change(sm, protein_id="1HSG")
    run(sm, "failed", steps=["get_input_files"])
    sm.restore_revision(1)
    change(sm, ligand_ids=["HEM"])
    run(sm, "cancelled", steps=["get_input_files"])
    sm.restore_revision(1)
    _assert_pending(sm, {"protein_id", "ligand_ids"}, {"protein_id", "ligand_ids"})


def test_runs_before_the_last_completed_one_do_not_count(tmp_path):
    sm = new_job(tmp_path)
    run(sm)
    change(sm, protein_id="1HSG")
    run(sm, "failed", steps=["get_input_files"])
    sm.restore_revision(1)
    run(sm)
    _assert_pending(sm, set(), set())


# ---------------------------------------------------------------------------
# EC8: the record cannot say -> the rule for a Job without a record
# ---------------------------------------------------------------------------

def _assert_todays_rule(sm):
    """*sm*'s record cannot say: `CORE_PARAMS` while no Step followed the latest Parameters, else nothing."""
    change(sm, exhaustiveness=3)
    _assert_pending(sm, None, set(CORE_PARAMS))
    steps_ran(sm, ["dock"])
    _assert_pending(sm, None, set())
    sm.restore_revision(1)
    _assert_pending(sm, None, set(CORE_PARAMS))


def test_a_job_without_a_record_answers_as_before(tmp_path):
    """EC8: no `run_record.json`."""
    sm = new_job(tmp_path)
    _assert_pending(sm, None, set(CORE_PARAMS))
    steps_ran(sm, ALL_STEPS)
    _assert_pending(sm, None, set())
    _assert_todays_rule(sm)
    assert not (sm.job_dir / RECORD).exists()


@pytest.mark.parametrize("status", ["failed", "cancelled", None], ids=["failed", "cancelled", "running"])
def test_a_record_with_no_completed_run_answers_as_before(tmp_path, status):
    """EC8: "or one with no completed run"."""
    sm = new_job(tmp_path)
    run(sm, status, steps=["get_input_files"])
    _assert_pending(sm, None, set())
    _assert_todays_rule(sm)


def test_deleting_the_record_restores_the_answers_of_before(tmp_path):
    """EC8: "Deleting `run_record.json` from a recorded Job restores exactly that"."""
    sm = new_job(tmp_path)
    run(sm)
    change(sm, center=NEW_CENTER)
    _assert_pending(sm, {"center"}, {"center"})
    (sm.job_dir / RECORD).unlink()
    _assert_pending(sm, None, set(CORE_PARAMS))
    _assert_todays_rule(sm)


def test_a_recorded_revision_that_cannot_be_read_answers_as_before(tmp_path):
    """The rule: None when the record "names a Revision whose checkpoint cannot be read"."""
    sm = new_job(tmp_path)
    run(sm)
    change(sm, center=NEW_CENTER)
    checkpoint = sm.job_dir / "checkpoints" / "rev_000001_parameters.json"
    for damage in (lambda: checkpoint.write_text("{not json"), checkpoint.unlink):
        damage()
        _assert_pending(sm, None, set(CORE_PARAMS))


# ---------------------------------------------------------------------------
# EC9: a record an older build ran past
# ---------------------------------------------------------------------------

def test_a_step_after_the_last_ended_run_makes_the_record_stale(tmp_path):
    """EC9: "A Step checkpoint in the manifest newer than the last ended run makes the record
    stale: the answers are EC8's"."""
    sm = new_job(tmp_path)
    run(sm)
    change(sm, center=NEW_CENTER)
    _assert_pending(sm, {"center"}, {"center"})
    steps_ran(sm, DOCK)  # an older build's Rerun: Steps, and no record of them
    _assert_pending(sm, None, set())
    _assert_todays_rule(sm)


def test_a_parameters_change_or_an_undo_does_not_make_the_record_stale(tmp_path):
    """EC9 the other way: only a Step does."""
    sm = new_job(tmp_path)
    run(sm)
    change(sm, center=NEW_CENTER)
    sm.restore_revision(1)
    _assert_pending(sm, set(), set())


def test_the_steps_of_a_run_in_progress_do_not_make_the_record_stale(tmp_path):
    """Data shapes: "not checked while the latest run is `running`"."""
    sm = new_job(tmp_path)
    run(sm)
    change(sm, center=NEW_CENTER)
    run(sm, status=None, steps=DOCK)
    _assert_pending(sm, {"center"}, {"center"})


def test_the_next_recorded_run_ends_the_staleness(tmp_path):
    sm = new_job(tmp_path)
    run(sm)
    steps_ran(sm, DOCK)
    run(sm)
    change(sm, center=NEW_CENTER)
    _assert_pending(sm, {"center"}, {"center"})


# ---------------------------------------------------------------------------
# EC10: a damaged record
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("damage", list(DAMAGED))
def test_a_damaged_record_never_raises_and_answers_as_before(tmp_path, damage):
    """EC10: "never raises ...: pending is EC8's answer ... and the next run starts a fresh record"."""
    sm = new_job(tmp_path)
    run(sm)
    (sm.job_dir / RECORD).write_bytes(DAMAGED[damage])

    assert sm.list_runs() == [] and sm.unended_run() is None
    assert sm.steps_to_redo() == ALL_STEPS
    _assert_pending(sm, None, set())
    _assert_todays_rule(sm)

    assert run(sm) == 1
    assert sm.steps_to_redo() == []
    assert [(r["run"], r["status"]) for r in sm.list_runs()] == [(1, "completed")]
    _assert_pending(sm, set(), set())
