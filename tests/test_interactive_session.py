"""Tests of the Session module's rules, on a temp Job folder."""

from __future__ import annotations

import json

import pytest

from services.llm_orchestrator.interactive_session import (
    EmptyPlan,
    InteractiveSession,
    NewJob,
    NoParametersError,
    compute_changed_params,
    describe_steps_saved,
    resolve_prepared_protein_pdb_path,
    start_job,
    steps_saved,
)
from services.llm_orchestrator.workflow_definition import STEP_LABELS, WORKFLOW_STEPS
from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager


def test_no_prior_params_reports_every_key_as_changed():
    new = {"protein_id": "6lu7", "ligand_ids": ["ATP"]}
    assert compute_changed_params(None, new) == {"protein_id", "ligand_ids"}


def test_key_missing_on_one_side_reads_as_its_default():
    """A checkpoint without docking_algorithm (written by an older
    version), against a form that sends the default, is not a change -- and
    neither is a form without energy_range against a full checkpoint."""
    old = {"protein_id": "6lu7", "energy_range": 100.0}
    assert compute_changed_params(old, {"protein_id": "6lu7", "docking_algorithm": "moldina"}) == set()
    assert compute_changed_params(old, {"protein_id": "6lu7", "docking_algorithm": "vina"}) == {"docking_algorithm"}


def test_identical_params_report_no_changes():
    old = {"protein_id": "6lu7", "ligand_ids": ["ATP"]}
    new = dict(old)
    assert compute_changed_params(old, new) == set()


def test_only_differing_keys_are_reported():
    old = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1, 2, 3]}
    new = {"protein_id": "6lu7", "ligand_ids": ["HEM"], "center": [1, 2, 3]}
    assert compute_changed_params(old, new) == {"ligand_ids"}


def test_key_added_or_removed_counts_as_changed():
    old = {"protein_id": "6lu7"}
    new = {"protein_id": "6lu7", "box_size": [20, 20, 20]}
    assert compute_changed_params(old, new) == {"box_size"}


def test_returns_a_set_not_a_list():
    result = compute_changed_params({}, {"protein_id": "6lu7"})
    assert isinstance(result, set)


# ---------------------------------------------------------------------------
# resolve_prepared_protein_pdb_path (protein geometry auto-fill)
# ---------------------------------------------------------------------------


def test_resolve_pdb_path_none_last_results():
    assert resolve_prepared_protein_pdb_path(None) is None


def test_resolve_pdb_path_empty_dict():
    assert resolve_prepared_protein_pdb_path({}) is None


def test_resolve_pdb_path_no_prepare_protein_step():
    last_results = {"results": {"get_input_files": {}}}
    assert resolve_prepared_protein_pdb_path(last_results) is None


def test_resolve_pdb_path_empty_prepared_proteins_list():
    last_results = {"results": {"prepare_protein": {"prepared_proteins": []}}}
    assert resolve_prepared_protein_pdb_path(last_results) is None


def test_resolve_pdb_path_missing_pdb_path_key():
    last_results = {
        "results": {"prepare_protein": {"prepared_proteins": [{"pdbqt_path": "/x/6lu7.pdbqt"}]}}
    }
    assert resolve_prepared_protein_pdb_path(last_results) is None


def test_resolve_pdb_path_happy_path():
    last_results = {
        "results": {
            "prepare_protein": {
                "prepared_proteins": [
                    {"pdb_path": "/app/orchestrator_output/job_1/prepared/6lu7_prepared.pdb"}
                ]
            }
        }
    }
    assert (
        resolve_prepared_protein_pdb_path(last_results)
        == "/app/orchestrator_output/job_1/prepared/6lu7_prepared.pdb"
    )


def _prepared(entry: dict) -> dict:
    return {"results": {"prepare_protein": {"prepared_proteins": [entry]}}}


def test_resolve_pdb_path_refuses_a_receptor_of_another_protein_id():
    last_results = _prepared(
        {"id": "6LU7", "input_path": "/app/orchestrator_output/job_1/downloads/6LU7.pdb",
         "pdb_path": "/app/orchestrator_output/job_1/prepared/6LU7_prepared.pdb"}
    )
    assert resolve_prepared_protein_pdb_path(last_results, protein_id="1HSG") is None


def test_resolve_pdb_path_takes_the_receptor_of_the_same_protein_id():
    last_results = _prepared(
        {"id": "6LU7", "input_path": "/app/orchestrator_output/job_1/downloads/6LU7.pdb",
         "pdb_path": "/app/orchestrator_output/job_1/prepared/6LU7_prepared.pdb"}
    )
    assert (
        resolve_prepared_protein_pdb_path(last_results, protein_id="6lu7")
        == "/app/orchestrator_output/job_1/prepared/6LU7_prepared.pdb"
    )


def test_resolve_pdb_path_refuses_a_receptor_of_another_protein_file():
    last_results = _prepared(
        {"id": "mine", "input_path": "/app/orchestrator_output/job_1/downloads/mine.pdb",
         "pdb_path": "/app/orchestrator_output/job_1/prepared/mine_prepared.pdb"}
    )
    assert resolve_prepared_protein_pdb_path(last_results, protein_file="/data/other.pdb") is None


def test_resolve_pdb_path_takes_the_receptor_of_the_same_protein_file():
    last_results = _prepared(
        {"id": "mine", "input_path": "/app/orchestrator_output/job_1/downloads/mine.pdb",
         "pdb_path": "/app/orchestrator_output/job_1/prepared/mine_prepared.pdb"}
    )
    assert (
        resolve_prepared_protein_pdb_path(last_results, protein_file="/data/mine.pdb")
        == "/app/orchestrator_output/job_1/prepared/mine_prepared.pdb"
    )


def test_resolve_pdb_path_refuses_a_receptor_whose_source_is_unknown():
    """A result from before the preparer recorded its source: with a protein
    asked for, an unlabelled receptor cannot be shown to be of that protein."""
    last_results = _prepared(
        {"pdb_path": "/app/orchestrator_output/job_1/prepared/6LU7_prepared.pdb"}
    )
    assert resolve_prepared_protein_pdb_path(last_results, protein_id="6LU7") is None
    assert resolve_prepared_protein_pdb_path(last_results) == (
        "/app/orchestrator_output/job_1/prepared/6LU7_prepared.pdb"
    )


# ---------------------------------------------------------------------------
# InteractiveSession.activate
# ---------------------------------------------------------------------------

def test_activate_resets_pending_changed_params(tmp_path):
    # The GUI reuses one session object across sidebar Loads -- changes
    # pending against the previous job must not leak into the next one.
    from services.llm_orchestrator.interactive_session import InteractiveSession
    from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager

    session = InteractiveSession()
    session.activate("job_a", WorkflowStateManager(tmp_path / "job_a"))
    session.pending_changed_params |= {"center"}

    session.activate("job_b", WorkflowStateManager(tmp_path / "job_b"))

    assert session.pending_changed_params == set()


# ---------------------------------------------------------------------------
# InteractiveSession.refresh_pending
# ---------------------------------------------------------------------------

def _session_on(tmp_path):
    from services.llm_orchestrator import InteractiveSession, WorkflowStateManager

    sm = WorkflowStateManager(tmp_path / "job_a")
    sm.save_parameters_checkpoint({"protein_id": "6lu7"}, source="initial_parse")
    session = InteractiveSession()
    session.activate("job_a", sm)
    session.pending_changed_params = {"ph"}
    return session, sm


def test_refresh_pending_takes_the_run_records_answer(tmp_path):
    session, sm = _session_on(tmp_path)
    sm.end_run(sm.begin_run(["dock"]), "completed", ["dock"], {})

    session.refresh_pending({"center"})

    assert session.pending_changed_params == set()


def _interrupted_after(tmp_path, change, services):
    """A Job whose run of every Step completed, then *change*, then a run of
    *services* that never ended; the Session opened on it."""
    session, sm = _session_on(tmp_path)
    sm.end_run(sm.begin_run(list(WORKFLOW_STEPS)), "completed", list(WORKFLOW_STEPS), {})
    sm.save_parameters_checkpoint({"protein_id": "6lu7", **change}, source="interactive_update")
    sm.begin_run(services)
    return session, sm


def test_a_change_an_interrupted_run_started_with_is_not_pending_again(tmp_path):
    session, sm = _interrupted_after(tmp_path, {"protein_id": "1hsg"},
                                     ["get_input_files", "prepare_protein", "dock", "visualize"])
    assert sm.recorded_pending_parameters() == {"protein_id"}

    session.refresh_pending()

    assert session.pending_changed_params == set()
    assert session.plan_rerun(set()).steps == ["get_input_files", "prepare_protein", "dock", "visualize"]


def test_a_change_an_interrupted_run_did_not_cover_stays_pending(tmp_path):
    session, _sm = _interrupted_after(tmp_path, {"protein_id": "1hsg"}, ["dock", "visualize"])

    session.refresh_pending()

    assert session.pending_changed_params == {"protein_id"}


def test_a_change_made_after_an_interrupted_run_started_stays_pending(tmp_path):
    session, sm = _interrupted_after(tmp_path, {"protein_id": "1hsg"},
                                     ["get_input_files", "prepare_protein", "dock", "visualize"])
    sm.save_parameters_checkpoint({"protein_id": "2abc"}, source="interactive_update")

    session.refresh_pending()

    assert session.pending_changed_params == {"protein_id"}


def test_refresh_pending_without_a_record_adds_the_changes(tmp_path):
    session, _sm = _session_on(tmp_path)

    session.refresh_pending({"center"})
    assert session.pending_changed_params == {"ph", "center"}
    session.refresh_pending()
    assert session.pending_changed_params == {"ph", "protein_id", "ligand_ids", "center", "box_size"}


# ---------------------------------------------------------------------------
# Rerun planning
# ---------------------------------------------------------------------------

PARAMS = {"protein_id": "6lu7", "ligand_ids": ["HEM"], "center": [10, 20, 30], "box_size": [25, 30, 35]}
CHEAP = ["get_input_files", "prepare_ligands", "prepare_protein"]


@pytest.fixture
def session(tmp_path):
    state_manager = WorkflowStateManager(tmp_path / "job_a")
    state_manager.save_parameters_checkpoint(dict(PARAMS), source="test")
    session = InteractiveSession()
    session.activate("job_a", state_manager)
    return session


@pytest.mark.parametrize("last, changed, steps", [
    ({"status": "failed", "services_executed": CHEAP}, {"protein_id", "ligand_ids"}, list(WORKFLOW_STEPS)),
    ({"status": "cancelled", "services_executed": CHEAP}, {"center"}, ["dock", "visualize"]),
    ({"status": "cancelled", "services_executed": None}, set(), list(WORKFLOW_STEPS)),
    # Completed with no plan recorded (a partial Rerun loaded from disk): nothing counts as unreached.
    ({"status": "completed", "services_executed": ["dock", "visualize"]}, {"center"}, ["dock", "visualize"]),
    ({"status": "completed", "services_executed": []}, {"center"}, []),
    ({"status": "failed", "services_executed": ["get_input_files"],
      "services_planned": ["get_input_files", "prepare_ligands"]}, {"center"}, ["prepare_ligands"]),
])
def test_a_rerun_after_a_run_plans_what_it_left_unfinished_and_what_changed(session, last, changed, steps):
    session.last_results = last

    plan = session.plan_rerun(changed)

    assert (plan.steps, plan.missing) == (steps, [])


# ---------------------------------------------------------------------------
# Parameter changes and undo
# ---------------------------------------------------------------------------

def test_a_change_is_recorded_as_an_interactive_update_unless_its_source_is_named(session):
    session.change_parameters({"center": [1, 2, 3]})
    session.change_parameters({"ligand_ids": ["ATP"]}, "search_ligand")

    sources = [r["details"]["source"] for r in session.state_manager.list_revisions()]
    assert sources == ["test", "interactive_update", "search_ligand"]


def test_a_merge_does_not_touch_the_callers_updates(session):
    updates = {"center": [1, 2, 3]}
    session.change_parameters(updates)
    assert updates == {"center": [1, 2, 3]}


def test_a_first_change_of_a_job_without_parameters_counts_its_keys(tmp_path):
    session = InteractiveSession()
    session.activate("job_b", WorkflowStateManager(tmp_path / "job_b"))

    assert "center" in session.change_parameters({"center": [1, 2, 3]})


def test_a_replacing_change_removes_the_keys_it_leaves_out(session):
    without_box = {k: v for k, v in PARAMS.items() if k != "box_size"}

    assert session.change_parameters(without_box, replace=True) == {"box_size"}
    assert "box_size" not in session.state_manager.load_latest_parameters()


def test_undo_to_runtime_state_alone_says_which_revision(session):
    session.state_manager.save_execution_state_checkpoint({"x": 1}, step="dock")

    with pytest.raises(NoParametersError, match="Revision 2 has no parameter checkpoint"):
        session.undo(2)


@pytest.mark.parametrize("status, pending", [("completed", set()), ("cancelled", {"center"}), ("lost", {"center"})])
def test_a_recorded_run_keeps_what_the_job_was_asked_to_run(session, status, pending):
    session.last_results = {"status": "completed", "services_planned": CHEAP}
    session.pending_changed_params = {"center"}

    session.record_run({"status": status, "services_executed": ["dock"]})

    assert session.last_results == {"status": status, "services_executed": ["dock"], "services_planned": CHEAP}
    assert session.pending_changed_params == pending


# ---------------------------------------------------------------------------
# Starting a Job
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("failure", [OSError("disk full"), KeyboardInterrupt()])
def test_a_job_whose_first_revision_cannot_be_written_leaves_no_folder(tmp_path, monkeypatch, failure):
    def fail(*_args, **_kwargs):
        raise failure

    monkeypatch.setattr(WorkflowStateManager, "save_parameters_checkpoint", fail)

    with pytest.raises(type(failure)):
        start_job(tmp_path, dict(PARAMS))
    assert list(tmp_path.iterdir()) == []


def test_a_new_job_takes_further_parameters_as_a_revision_named_by_its_source(tmp_path):
    job = start_job(tmp_path, dict(PARAMS))

    revision = job.save_parameters({**PARAMS, "ph": 6.5}, source="user_clarification")

    assert revision == 2
    assert job.state_manager.load_latest_parameters()["ph"] == 6.5
    events = job.state_manager.list_revisions()
    assert [e["details"].get("source") for e in events] == ["initial_parse", "user_clarification"]


def test_a_change_over_damaged_latest_parameters_keeps_the_other_parameters(session):
    session.state_manager.parameters_file.write_text("{", encoding="utf-8")

    session.change_parameters({"center": [1, 2, 3]})

    latest = session.state_manager.load_latest_parameters()
    assert {key: latest[key] for key in PARAMS} == {**PARAMS, "center": [1, 2, 3]}


# ---------------------------------------------------------------------------
# The one rerun rule: an empty plan's reason, what a Job never run plans, the save's Steps
# ---------------------------------------------------------------------------

_BOX = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}


def _session(tmp_path, last=None) -> InteractiveSession:
    sm = WorkflowStateManager(tmp_path / "job_rule")
    sm.save_parameters_checkpoint(dict(_BOX), source="initial_parse")
    session = InteractiveSession()
    session.activate("job_rule", sm, last_results=last)
    return session


def test_a_plan_with_nothing_changed_says_so(tmp_path):
    session = _session(tmp_path, {"status": "completed", "services_executed": list(WORKFLOW_STEPS)})

    plan = session.plan_rerun()

    assert (plan.steps, plan.reason) == ([], EmptyPlan.NOTHING_CHANGED)


def test_a_change_no_run_step_reads_says_it_affects_no_step(tmp_path):
    session = _session(tmp_path, {"status": "completed", "services_executed": ["get_input_files"]})

    plan = session.plan_rerun({"center"})

    assert (plan.steps, plan.reason) == ([], EmptyPlan.NO_STEP_AFFECTED)


def test_a_plan_with_steps_has_no_reason(tmp_path):
    session = _session(tmp_path, {"status": "completed", "services_executed": list(WORKFLOW_STEPS)})

    assert session.plan_rerun({"center"}).reason is None


def test_a_job_that_never_ran_plans_every_step(tmp_path):
    assert _session(tmp_path).plan_rerun().steps == list(WORKFLOW_STEPS)


def test_a_failed_run_with_no_plan_resumes_from_the_step_that_failed(tmp_path):
    session = _session(tmp_path, {"status": "failed", "services_executed": list(WORKFLOW_STEPS[:2])})

    assert session.plan_rerun().steps == list(WORKFLOW_STEPS[2:])


def test_a_declined_new_job_is_cancelled_with_nothing_run(tmp_path):
    session = InteractiveSession()
    sm = WorkflowStateManager(tmp_path / "job_new")
    sm.save_parameters_checkpoint(dict(_BOX), source="initial_parse")

    NewJob("job_new", sm).activate_declined(session)

    assert session.last_results == {"status": "cancelled", "services_executed": [], "results": {}}
    assert session.plan_rerun().steps == list(WORKFLOW_STEPS)


def test_a_new_job_whose_run_raised_reads_as_failed_with_nothing_run(tmp_path):
    session = InteractiveSession()
    sm = WorkflowStateManager(tmp_path / "job_new")

    NewJob("job_new", sm).activate_ran(session)

    assert session.job_id == "job_new"
    assert session.last_results == {"status": "failed", "services_executed": [], "results": {}}


def test_a_new_job_that_ran_keeps_its_result(tmp_path):
    session = InteractiveSession()
    result = {"status": "completed", "services_executed": ["dock"], "results": {}}

    NewJob("job_new", WorkflowStateManager(tmp_path / "job_new")).activate_ran(session, result)

    assert session.last_results == result


def _results_on_disk(job_dir, executed) -> None:
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "workflow_results.json").write_text(json.dumps(
        {"status": "completed", "services_executed": executed, "results": {}}), encoding="utf-8")


@pytest.mark.parametrize("scope, saved", [
    ("all", ["get_input_files", "dock", "visualize"]),
    ("docking", ["get_input_files", "dock"]),
    ("visualization", ["visualize"]),
])
def test_a_save_names_the_steps_of_its_scope_that_ran(tmp_path, scope, saved):
    _results_on_disk(tmp_path, ["visualize", "dock", "get_input_files"])

    assert steps_saved(tmp_path, scope) == saved


def test_a_job_with_no_results_saves_no_step(tmp_path):
    assert steps_saved(tmp_path, "all") == []


def test_the_saved_steps_are_named_by_their_labels():
    assert describe_steps_saved(["dock"]) == f"Steps saved: {STEP_LABELS['dock']}."
    assert "none" in describe_steps_saved([])


def test_local_input_problems_name_each_bad_input_with_its_key(tmp_path):
    from services.llm_orchestrator.interactive_session import InputProblem, local_input_problems

    good = tmp_path / "r.pdb"
    good.write_text("ATOM\n")

    problems = local_input_problems({"protein_file": str(good), "ligand_files": [str(tmp_path / "l.xyz")],
                                     "ligand_folder": str(good)})

    assert problems == [
        InputProblem("ligand_files", str(tmp_path / "l.xyz"), "not an existing .mol/.mol2/.pdbqt/.sdf file."),
        InputProblem("ligand_folder", str(good), "not an existing folder."),
    ]
    assert local_input_problems({"protein_id": "6LU7"}) == []


def test_a_change_the_parser_calls_invalid_is_refused_and_writes_nothing(tmp_path):
    from services.llm_orchestrator.interactive_session import ParameterRefused

    session = InteractiveSession()
    sm = WorkflowStateManager(tmp_path / "job_refused")
    sm.save_parameters_checkpoint({"protein_id": "6LU7", "ligand_ids": ["ATP"], "center": [1, 2, 3],
                                   "box_size": [20, 20, 20]}, source="initial_parse")
    session.activate("job_refused", sm)
    revision = sm.get_current_revision()

    with pytest.raises(ParameterRefused) as refused:
        session.change_parameters({"box_size": [0, 0, 0], "ph": 6.0})

    assert set(refused.value.reasons) == {"box_size"} and "greater than 0" in str(refused.value)
    assert sm.get_current_revision() == revision


def test_a_missing_value_is_not_refused_so_a_rerun_can_name_it(tmp_path):
    session = InteractiveSession()
    sm = WorkflowStateManager(tmp_path / "job_missing")
    sm.save_parameters_checkpoint({"protein_id": "6LU7", "ligand_ids": ["ATP"], "center": [1, 2, 3]},
                                  source="initial_parse")
    session.activate("job_missing", sm)

    assert session.change_parameters({"center": []}) == {"center"}


def test_a_source_the_change_replaces_is_not_judged(tmp_path, monkeypatch):
    session = InteractiveSession()
    sm = WorkflowStateManager(tmp_path / "job_swap")
    sm.save_parameters_checkpoint({"protein_id": "6LU7", "ligand_ids": ["ATP"]}, source="initial_parse")
    session.activate("job_swap", sm)
    protein = tmp_path / "r.pdb"
    protein.write_text("ATOM\n")

    changed = session.change_parameters({"protein_file": str(protein)})

    assert "protein_id" in changed and "protein_id" not in sm.load_latest_parameters()
