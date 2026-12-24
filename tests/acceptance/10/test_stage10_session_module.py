"""Stage 10, the Session module on a temp Job folder: the rules both front ends call (EC2, EC4, EC6
and the design's "Public interface"). Nothing here may print or ask.

    python3 -m pytest tests/acceptance/10/test_stage10_session_module.py -p no:cacheprovider
"""

from __future__ import annotations

import dataclasses
from enum import StrEnum
from pathlib import Path

import pytest
from stage10_support import (
    ALL_STEPS,
    CODES,
    DOCK,
    NEW_CENTER,
    PARAMS,
    PROTEIN_STEPS,
    events,
    files,
    ran_session,
    read,
    run,
)

from services.llm_orchestrator import InteractiveSession
from services.llm_orchestrator import interactive_session as module

pytestmark = pytest.mark.acceptance


@pytest.fixture(autouse=True)
def silent(monkeypatch, capsys):
    """Public interface: "none prints or asks"."""
    def no_input(prompt=""):
        raise AssertionError(f"asked: {prompt!r}")

    monkeypatch.setattr("builtins.input", no_input)
    yield
    assert capsys.readouterr().out == ""


@pytest.fixture
def session(tmp_path):
    return ran_session(tmp_path)


def _files(session):
    return files(session.state_manager.job_dir)


# ---------------------------------------------------------------------------
# changed_by
# ---------------------------------------------------------------------------

def test_changed_by_names_the_keys_that_differ_and_writes_nothing(session):
    before = _files(session)

    assert session.changed_by({**PARAMS, "center": NEW_CENTER, "ph": 6.5}) == {"center", "ph"}
    assert _files(session) == before and session.pending_changed_params == set()


def test_changed_by_fills_the_defaults_in_on_both_sides(session):
    assert session.changed_by(dict(PARAMS)) == set()
    assert session.changed_by({**PARAMS, "exhaustiveness": 8, "docking_algorithm": "moldina"}) == set()


def test_changed_by_names_a_key_that_is_left_out(tmp_path):
    session = ran_session(tmp_path, keep_residues=["HEM"])
    assert session.changed_by(dict(PARAMS)) == {"keep_residues"}


# ---------------------------------------------------------------------------
# change_parameters
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("recorded", [True, False])
def test_a_change_merges_writes_one_revision_drops_the_draft_and_is_pending(tmp_path, recorded):
    session = ran_session(tmp_path, recorded, keep_residues=["HEM"])
    sm = session.state_manager
    latest, revision = sm.load_latest_parameters(), sm.get_current_revision()
    sm.save_draft_parameters({**PARAMS, "ph": 5.0})

    assert session.change_parameters({"center": NEW_CENTER}) == {"center"}

    assert sm.load_latest_parameters() == {**latest, "center": NEW_CENTER}
    assert sm.get_current_revision() == revision + 1
    assert events(sm)[-1] == ("parameters_update", "interactive_update")
    assert sm.load_draft_parameters() is None
    assert session.pending_changed_params == {"center"}

    assert session.change_parameters({"ligand_ids": ["HEM"]}, "search_ligand") == {"ligand_ids"}
    assert events(sm)[-1] == ("parameters_update", "search_ligand")
    assert session.pending_changed_params == {"center", "ligand_ids"}


@pytest.mark.parametrize("replace", [True, False])
def test_a_change_of_nothing_writes_nothing_and_keeps_the_draft(session, replace):
    session.state_manager.save_draft_parameters({**PARAMS, "ph": 5.0})
    session.pending_changed_params = set()
    before = _files(session)

    assert session.change_parameters(dict(PARAMS), replace=replace) == set()

    assert _files(session) == before and session.state_manager.load_draft_parameters()["ph"] == 5.0
    assert session.pending_changed_params == set()


def test_replace_makes_the_updates_the_full_parameters(tmp_path):
    session = ran_session(tmp_path, keep_residues=["HEM"])

    changed = session.change_parameters({**PARAMS, "center": NEW_CENTER}, replace=True)

    assert changed == {"center", "keep_residues"}
    latest = session.state_manager.load_latest_parameters()
    assert "keep_residues" not in latest and latest["center"] == NEW_CENTER and latest["exhaustiveness"] == 8


def test_a_change_set_back_is_no_longer_pending(session):
    session.change_parameters({"center": NEW_CENTER})
    session.change_parameters({"center": PARAMS["center"]})

    assert session.pending_changed_params == set()


# ---------------------------------------------------------------------------
# plan_rerun
# ---------------------------------------------------------------------------

def test_a_plan_is_a_frozen_dataclass():
    plan = module.RerunPlan(steps=["dock"], missing=[])
    with pytest.raises(dataclasses.FrozenInstanceError):
        plan.steps = []


@pytest.mark.parametrize("changed, steps", [
    (set(), []),
    ({"center"}, DOCK),
    ({"protein_id"}, PROTEIN_STEPS),
    ({"ph", "center"}, ["prepare_ligands", "prepare_protein", "dock", "visualize"]),
])
def test_a_plan_is_the_steps_a_change_invalidates_in_order_and_writes_nothing(session, changed, steps):
    """`steps` and `missing`, not the whole plan: an empty plan also carries the `reason` why
    (Stage 23, `/amend-acceptance 10`), which `tests/acceptance/23` pins."""
    before = _files(session)

    plan = session.plan_rerun(changed)

    assert (plan.steps, plan.missing) == (steps, [])
    assert _files(session) == before and session.pending_changed_params == set()


def test_a_plan_adds_what_is_pending(session):
    session.change_parameters({"center": NEW_CENTER})

    assert session.plan_rerun().steps == DOCK
    assert session.plan_rerun({"protein_id"}).steps == PROTEIN_STEPS


@pytest.mark.parametrize("last, changed, steps", [
    (None, set(), []),
    ({"status": "failed", "services_executed": ALL_STEPS[:3]}, set(), DOCK),
    ({"status": "cancelled", "services_executed": ALL_STEPS[:3]}, {"protein_id"}, PROTEIN_STEPS),
    ({"status": "cancelled", "services_executed": [], "services_planned": ALL_STEPS}, {"center"}, ALL_STEPS),
    ({"status": "failed", "services_executed": ["get_input_files"],
      "services_planned": ["get_input_files", "prepare_protein"]}, set(), ["prepare_protein"]),
    ({"status": "completed", "services_executed": ["get_input_files", "prepare_protein"]}, {"center"}, []),
    ({"status": "completed", "services_executed": ["get_input_files", "prepare_protein"],
      "services_planned": ["get_input_files", "prepare_protein"]}, {"protein_id"}, ["get_input_files", "prepare_protein"]),
], ids=["no result of the completed run", "failed", "stopped and changed", "declined",
        "failed with a plan", "never ran the dock", "only its own Steps"])
def test_a_plan_adds_the_unfinished_steps_and_never_one_the_job_was_not_asked_for(session, last, changed, steps):
    """The run's plan if known, else the run record's: the Steps the last run was asked for and did
    not finish, plus the Steps the change invalidates, and never one the Job was not asked for.

    Amended for Stage 23's one rerun rule (`/amend-acceptance 10`): with nothing changed since the
    Job's completed run, a plan is empty whether or not this Session holds the run's result. The
    CLI's fallback to every Step (`CORE_PARAMS`) is gone (R10-12, R10-16)."""
    session.last_results = last

    assert session.plan_rerun(changed).steps == steps


def test_a_plan_adds_the_steps_of_an_interrupted_run(session):
    run(session.state_manager, None, PROTEIN_STEPS)

    assert session.plan_rerun().steps == PROTEIN_STEPS
    assert session.plan_rerun({"center"}).steps == PROTEIN_STEPS


def test_a_plan_names_the_missing_values_of_the_parameters_given_or_the_latest(session):
    without = {k: v for k, v in PARAMS.items() if k != "center"}

    assert session.plan_rerun({"exhaustiveness"}, without) == module.RerunPlan(
        steps=DOCK, missing=["center (required by 'dock')"])
    assert session.plan_rerun({"exhaustiveness"}).missing == []
    session.change_parameters({"center": []})
    assert session.plan_rerun().missing == ["center (required by 'dock')"]
    assert session.plan_rerun(set(), dict(PARAMS)).missing == []


# ---------------------------------------------------------------------------
# record_run
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("status, pending", [
    ("completed", set()), ("failed", {"center"}), ("cancelled", {"center"}), ("lost", {"center"}),
])
def test_only_a_completed_run_clears_pending_and_its_result_is_the_last(session, status, pending):
    session.change_parameters({"center": NEW_CENTER})
    result = {"status": status, "services_executed": ["get_input_files"], "results": {"dock": {"x": 1}}, "errors": ["e"]}

    session.record_run(dict(result))

    assert session.pending_changed_params == pending
    assert session.last_results == result


def test_record_run_makes_the_merged_result_the_last_and_leaves_nothing_to_rerun(session):
    """The ended run's merged result becomes `last_results`, and after a completed run with nothing
    changed the next plan is empty (Stage 23's one rerun rule).

    Amended (`/amend-acceptance 10`, was `test_record_run_keeps_the_earlier_plan`): that an earlier
    `services_planned` survives `record_run` is no longer pinned here. R10-21 takes the CLI's
    `services_planned`/`last_results` assembly away, and Stage 23 gives "what has not run" one home
    in the Session module, so where the Job's asked-for Steps are kept is the builder's."""
    session.last_results = {"status": "failed", "services_executed": [], "services_planned": ["get_input_files"]}

    session.record_run({"status": "completed", "services_executed": ["get_input_files"], "results": {}, "errors": []})

    assert session.last_results["status"] == "completed"
    assert session.last_results["services_executed"] == ["get_input_files"]
    assert session.plan_rerun().steps == []


# ---------------------------------------------------------------------------
# undo
# ---------------------------------------------------------------------------

def test_undo_restores_drops_the_draft_and_refreshes_pending(session):
    sm = session.state_manager
    session.change_parameters({"center": NEW_CENTER})
    run(sm, steps=DOCK)
    session.record_run({"status": "completed", "services_executed": ALL_STEPS, "results": {}, "errors": []})
    sm.save_draft_parameters({**PARAMS, "ph": 5.0})

    restored = session.undo(1)

    assert set(restored) == set(sm.load_checkpoint(1))
    assert restored["parameters"]["center"] == PARAMS["center"] and restored["runtime_state"] is None
    assert sm.load_latest_parameters()["center"] == PARAMS["center"]
    assert sm.load_draft_parameters() is None
    assert session.pending_changed_params == {"center"}


def test_undo_to_a_revision_without_parameters_raises_before_writing(session):
    session.change_parameters({"center": NEW_CENTER})
    session.state_manager.save_draft_parameters({**PARAMS, "ph": 5.0})
    before = _files(session)

    assert issubclass(module.NoParametersError, ValueError)
    with pytest.raises(module.NoParametersError):
        session.undo(2)

    assert _files(session) == before and session.pending_changed_params == {"center"}


def test_undo_to_an_unknown_revision_fails_as_restore_revision_does(session):
    session.state_manager.save_draft_parameters({**PARAMS, "ph": 5.0})
    before = _files(session)
    with pytest.raises(ValueError) as expected:
        session.state_manager.restore_revision(99)

    with pytest.raises(ValueError) as raised:
        session.undo(99)

    assert type(raised.value) is type(expected.value) and str(raised.value) == str(expected.value)
    assert _files(session) == before


# ---------------------------------------------------------------------------
# start_job
# ---------------------------------------------------------------------------

def test_start_job_makes_a_folder_with_its_first_revision(tmp_path):
    first, second = module.start_job(tmp_path, dict(PARAMS)), module.start_job(tmp_path, dict(PARAMS))

    assert first.job_id != second.job_id
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([first.job_id, second.job_id])
    assert Path(first.state_manager.job_dir) == tmp_path / first.job_id
    assert events(first.state_manager) == [("parameters_update", "initial_parse")]
    assert {k: first.state_manager.load_latest_parameters()[k] for k in PARAMS} == PARAMS
    assert first.state_manager.load_draft_parameters() is None


def test_activate_puts_a_session_on_the_new_job(tmp_path, session):
    session.pending_changed_params = {"ph"}
    new = module.start_job(tmp_path / "out", dict(PARAMS))

    new.activate(session)
    assert (session.job_id, session.state_manager) == (new.job_id, new.state_manager)
    assert session.last_results is None and session.pending_changed_params == set()

    new.activate(session, last_results={"status": "failed"})
    assert session.last_results == {"status": "failed"}


def test_discard_removes_a_job_no_step_ran_in_and_leaves_the_session_on_none(tmp_path, session):
    old = Path(session.state_manager.job_dir)
    new = module.start_job(tmp_path / "out", dict(PARAMS))

    new.discard(session)

    assert list((tmp_path / "out").iterdir()) == [] and old.is_dir()
    assert not session.has_active_job()


def test_discard_without_a_session_removes_the_folder(tmp_path):
    new = module.start_job(tmp_path, dict(PARAMS))

    new.discard()

    assert list(tmp_path.iterdir()) == []


def test_discard_keeps_a_job_a_step_ran_in(tmp_path):
    new = module.start_job(tmp_path, dict(PARAMS))
    session = InteractiveSession()
    new.activate(session)
    run(new.state_manager, "failed", ["get_input_files"])
    before = files(new.state_manager.job_dir)

    new.discard(session)

    assert files(new.state_manager.job_dir) == before and not session.has_active_job()


# ---------------------------------------------------------------------------
# Saving: save_session_results and EC6's codes
# ---------------------------------------------------------------------------

def test_save_session_results_saves_the_current_revision_and_latest_parameters(session):
    sm = session.state_manager
    (Path(sm.job_dir) / "docking_results").mkdir()
    (Path(sm.job_dir) / "docking_results" / "notes.txt").write_text("kept")

    result = module.save_session_results(sm, "trial", "docking")

    assert (result["success"], result["error"], result["artifacts"]) == (
        True, None, ["docking_results", "docking_box.json"])
    metadata = read(Path(result["bundle_path"]) / "metadata.json")
    assert metadata["source_revision"] == sm.get_current_revision() == 6
    assert metadata["parameters"] == sm.load_latest_parameters() and metadata["scope"] == "docking"

    session.change_parameters({"center": NEW_CENTER})
    assert module.save_session_results(sm, "trial", "all")["error"] == "exists"
    result = module.save_session_results(sm, "trial", "all", overwrite=True)
    metadata = read(Path(result["bundle_path"]) / "metadata.json")
    assert (metadata["source_revision"], metadata["parameters"]["center"]) == (7, NEW_CENTER)


def test_the_save_gate_codes_are_one_enum():
    """EC6: "`SaveBlockCode` has the five codes; `SAVE_BLOCK_CODES`, `SaveBlock` ... unchanged"."""
    assert issubclass(module.SaveBlockCode, StrEnum)
    assert {code.name: code.value for code in module.SaveBlockCode} == CODES
    assert tuple(module.SAVE_BLOCK_CODES) == tuple(CODES.values())
    assert [f.name for f in dataclasses.fields(module.SaveBlock)] == ["code", "changed", "revision", "status"]
    assert module.SaveBlock(module.SaveBlockCode.NO_JOB) == module.SaveBlock("no_job")
    assert module.save_block(InteractiveSession()) == module.SaveBlock("no_job")


def test_each_front_end_words_exactly_the_five_codes():
    """EC6: "Each front end words the codes through a mapping holding exactly the five"."""
    import nlp_orchestrator
    from ui.core import save_results

    for refusals in (nlp_orchestrator.SAVE_REFUSALS, save_results.SAVE_REFUSALS):
        assert set(refusals) == set(module.SaveBlockCode) and len(refusals) == 5
        assert all(isinstance(code, module.SaveBlockCode) for code in refusals)
