"""What a Session decides today in both front ends, pinned for Stage 9 (EC12).

Rows run against the CLI and the GUI, each on a Job that keeps whatever record its runs write
(`recorded`) and on a Job without one (`unrecorded`, a Job from before Stage 9). Today the two are
the same Job; after the stage they must still decide alike.

Left out on purpose, the stage's three intended differences in a Job with a run record: what is
pending after `undo` or a Load of Parameters that did not run (those rows are `unrecorded` only),
Parameters changed and changed back, and a save while a run has not ended.

Amended 2026-12-24 (`/amend-acceptance 9`): the three rows that pinned the CLI's own rerun rule
now pin the one rerun rule both front ends follow (Stage 23 EC1, R10-12/R10-16), so they fail
until that stage is built. Every other row holds under the new rule and is unchanged.

    python3 -m pytest tests/characterization/9 -p no:cacheprovider
"""

from __future__ import annotations

import re

import pytest
from session_driver import ALL_STEPS, DRIVERS, PARAMS, CliDriver, GuiDriver

from services.llm_orchestrator.interactive_session import save_block
from services.llm_orchestrator.workflow_definition import CORE_PARAMS

NEW_CENTER = [4.0, 5.0, 6.0]
DOCK = ["dock", "visualize"]
PROTEIN_STEPS = ["get_input_files", "prepare_protein", "dock", "visualize"]
#: What a front end says when it has nothing to run (Stage 23's `tests/acceptance/23` uses it too).
NOTHING = re.compile(r"nothing to re(run|dock)", re.IGNORECASE)


@pytest.fixture(params=["recorded", "unrecorded"])
def keep_record(request):
    return request.param == "recorded"


@pytest.fixture(params=list(DRIVERS))
def front(request, tmp_path, monkeypatch, keep_record):
    return DRIVERS[request.param](tmp_path / "out", monkeypatch, keep_record)


@pytest.fixture(params=list(DRIVERS))
def old_front(request, tmp_path, monkeypatch):
    """Either front end, on Jobs without a run record."""
    return DRIVERS[request.param](tmp_path / "out", monkeypatch, keep_record=False)


@pytest.fixture
def cli_front(tmp_path, monkeypatch, keep_record):
    return CliDriver(tmp_path / "out", monkeypatch, keep_record)


@pytest.fixture
def gui_front(tmp_path, monkeypatch, keep_record):
    return GuiDriver(tmp_path / "out", monkeypatch, keep_record)


def _code(front):
    block = save_block(front.session)
    return block and block.code


# ---------------------------------------------------------------------------
# Rerun after a change
# ---------------------------------------------------------------------------

def test_a_completed_first_run_leaves_nothing_pending_and_can_be_saved(front):
    front.start()

    assert front.pending == set()
    assert front.save()[0] is True and front.saved() == ["trial"]


@pytest.mark.parametrize("change, steps", [
    ({"center": NEW_CENTER}, DOCK),
    ({"exhaustiveness": 4}, DOCK),
    ({"protein_id": "1HSG"}, PROTEIN_STEPS),
    ({"ligand_ids": ["HEM"]}, ["get_input_files", "prepare_ligands", "dock", "visualize"]),
    ({"ph": 6.5}, ["prepare_ligands", "prepare_protein", "dock", "visualize"]),
], ids=["center", "exhaustiveness", "protein_id", "ligand_ids", "ph"])
def test_a_change_is_pending_until_the_steps_it_invalidates_have_rerun(front, change, steps):
    front.start()

    front.change(**change)
    assert front.pending == set(change)
    saved, text = front.save()
    assert saved is False and next(iter(change)) in text and front.saved() == []
    assert _code(front) == "pending_changes"

    assert front.rerun() == steps
    assert front.pending == set()
    assert front.save()[0] is True


def test_changes_add_up_until_a_rerun(front):
    front.start()
    front.change(center=NEW_CENTER)
    front.change(protein_id="1HSG")

    assert front.pending == {"center", "protein_id"}
    assert front.rerun() == PROTEIN_STEPS
    assert front.pending == set()


def test_giving_the_same_value_again_changes_nothing(front):
    front.start()
    revision = front.sm.get_current_revision()

    front.change(center=list(PARAMS["center"]))

    assert front.pending == set() and front.sm.get_current_revision() == revision
    assert front.save()[0] is True


def test_rerun_with_nothing_changed_the_cli_has_nothing_to_rerun(cli_front):
    """The one rerun rule (Stage 23 EC1, R10-12/R10-16): a bare `rerun` with nothing changed since
    a completed run calls no Tool and says there is nothing to rerun, as the GUI's row below."""
    cli_front.start()
    calls = len(cli_front.tools.calls)

    _value, out = cli_front.dispatch({"intent": "rerun_steps", "name": None}, "rerun", "y")

    assert NOTHING.search(out), out
    assert len(cli_front.tools.calls) == calls
    assert cli_front.planned == [ALL_STEPS]


def test_rerun_with_nothing_changed_the_gui_has_nothing_to_redock(gui_front):
    gui_front.start()
    assert gui_front.rerun() is None
    assert gui_front.reply == "No parameter changes detected — nothing to redock."


# ---------------------------------------------------------------------------
# After a Rerun that did not complete
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("how", ["failed", "cancelled"])
def test_a_rerun_that_failed_or_was_stopped_keeps_its_change_pending(front, how):
    front.start()
    front.change(center=NEW_CENTER)

    front.rerun(how)

    assert front.session.last_results["status"] == how
    assert front.pending == {"center"}
    saved, text = front.save()
    assert saved is False and "center" in text and front.saved() == []

    assert front.rerun() == DOCK
    assert front.pending == set() and front.save()[0] is True


@pytest.mark.parametrize("how", ["failed", "cancelled"])
def test_a_protein_rerun_that_did_not_complete_is_planned_again_in_full(front, how):
    front.start()
    front.change(protein_id="1HSG")
    front.rerun(how)

    assert front.pending == {"protein_id"}
    assert front.rerun() == PROTEIN_STEPS
    assert front.save()[0] is True


def test_a_declined_rerun_keeps_its_change_pending(front):
    front.start()
    front.change(center=NEW_CENTER)

    front.decline()

    assert front.planned == [ALL_STEPS] and front.pending == {"center"} and front.save()[0] is False
    assert front.rerun() == DOCK


@pytest.mark.parametrize("how", ["failed", "cancelled"])
def test_a_first_run_that_did_not_complete_cannot_be_saved(front, how):
    front.start(how)

    block = save_block(front.session)
    assert (block.code, block.status) == ("last_run_not_completed", how)
    assert front.save()[0] is False and front.saved() == []


@pytest.mark.parametrize("how", ["failed", "cancelled"])
def test_rerun_after_a_first_run_that_did_not_complete(front, how):
    """Both front ends resume from the Step that did not complete (the one rerun rule, Stage 23
    EC1: "after a run that failed ... at Step *k*: both front ends plan alike"; the dock is Step
    *k* here, as in Stage 23's `FAILED_AT["dock"]`). Today the CLI reruns every Step instead."""
    front.start(how)

    assert front.rerun() == DOCK
    assert front.pending == set() and front.save()[0] is True


# ---------------------------------------------------------------------------
# Undo, then Rerun
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ran", [True, False], ids=["the change ran", "the change never ran"])
def test_undo_without_a_record_marks_every_core_parameter_and_reruns_every_step(old_front, ran):
    front = old_front
    front.start()
    first = front.sm.get_parameters_revision()
    front.change(center=NEW_CENTER)
    if ran:
        assert front.rerun() == DOCK

    text = front.undo(first)

    assert front.sm.load_latest_parameters()["center"] == PARAMS["center"]
    assert front.pending >= CORE_PARAMS
    assert ("Type 'rerun' to re-execute affected steps." if front.name == "cli" else
            "click **Run Docking** to rerun with the restored parameters.") in text
    assert front.save()[0] is False
    assert front.rerun() == ALL_STEPS
    assert front.pending == set() and front.save()[0] is True


def test_undo_then_rerun_docks_with_the_restored_parameters(front):
    front.start()
    first = front.sm.get_parameters_revision()
    front.change(center=NEW_CENTER)
    front.rerun()

    front.undo(first)

    assert "center" in front.pending and front.save()[0] is False
    assert front.rerun()[-2:] == DOCK
    assert front.sm.load_latest_parameters()["center"] == PARAMS["center"]
    assert front.pending == set() and front.save()[0] is True


def test_undo_of_a_revision_without_parameters_is_refused_and_marks_nothing(front):
    front.start()
    revision = front.sm.get_current_revision()  # a Step's checkpoint

    text = front.undo(revision)

    assert "has no parameter checkpoint" in text
    assert front.pending == set() and front.sm.get_current_revision() == revision
    assert front.save()[0] is True


# ---------------------------------------------------------------------------
# Load (GUI)
# ---------------------------------------------------------------------------

def test_load_of_a_completed_job_has_nothing_to_redock_and_can_be_saved(gui_front):
    gui_front.start()
    loaded = gui_front.another()

    assert loaded.pending == set() and loaded.rerun() is None
    assert loaded.reply == "No parameter changes detected — nothing to redock."
    assert loaded.save()[0] is True


def test_load_after_a_change_that_ran_has_nothing_pending(gui_front):
    gui_front.start()
    gui_front.change(center=NEW_CENTER)
    gui_front.rerun()
    loaded = gui_front.another()

    assert loaded.pending == set() and loaded.rerun() is None and loaded.save()[0] is True


def test_load_then_a_change_plans_only_that_change(gui_front):
    gui_front.start()
    loaded = gui_front.another()
    loaded.change(center=NEW_CENTER)

    assert loaded.pending == {"center"} and loaded.rerun() == DOCK and loaded.save()[0] is True


def test_load_without_a_record_of_parameters_that_never_ran_marks_every_core_parameter(tmp_path, monkeypatch):
    front = GuiDriver(tmp_path / "out", monkeypatch, keep_record=False)
    front.start()
    front.change(center=NEW_CENTER)
    loaded = front.another()

    assert loaded.pending == set(CORE_PARAMS) and loaded.save()[0] is False
    assert loaded.rerun() == ALL_STEPS
    assert loaded.save()[0] is True


@pytest.mark.parametrize("how", ["failed", "cancelled"])
def test_load_of_a_job_whose_first_run_did_not_complete_plans_the_unfinished_steps(gui_front, how):
    gui_front.start(how)
    loaded = gui_front.another()

    assert loaded.save()[0] is False
    assert loaded.rerun() == DOCK
    assert loaded.save()[0] is True


# ---------------------------------------------------------------------------
# The CLI's other commands and chains
# ---------------------------------------------------------------------------

def test_the_cli_state_shows_pending_changes_then_the_last_status(cli_front):
    cli_front.start()
    show = ({"intent": "show_state", "name": None}, "state")
    assert "Last Status: completed" in cli_front.dispatch(*show)[1]
    cli_front.change(center=NEW_CENTER)
    assert "Last Status: parameters_changed" in cli_front.dispatch(*show)[1]
    cli_front.rerun()
    assert "Last Status: completed" in cli_front.dispatch(*show)[1]


def test_dock_with_vina_docks_then_says_already_vina_but_still_runs_a_pending_change(cli_front):
    """The one rerun rule (Stage 23 EC1): the switch docks once; typed again with nothing pending
    it says "already" and calls no Tool; typed again with a protein change pending it redocks that
    change (today's GUI rule, which the stage keeps - Stage 23's gap 2)."""
    cli_front.start()
    intent = {"intent": "set_docking_algorithm", "name": "vina", "rerun": True}

    assert cli_front.dispatch(intent, "dock with vina", "y")[0] is True
    assert cli_front.planned[-1] == DOCK and cli_front.pending == set()

    calls, runs = len(cli_front.tools.calls), len(cli_front.planned)
    said = cli_front.dispatch(intent, "dock with vina", "y")[1]
    assert "already" in said.lower() and "vina" in said.lower(), said
    assert len(cli_front.tools.calls) == calls and len(cli_front.planned) == runs

    cli_front.change(protein_id="1HSG")
    assert cli_front.dispatch(intent, "dock with vina", "y")[0] is True
    assert cli_front.planned[-1] == PROTEIN_STEPS and cli_front.pending == set()


def test_use_vina_is_pending_until_a_rerun(cli_front):
    cli_front.start()

    assert cli_front.dispatch({"intent": "set_docking_algorithm", "name": "vina"}, "use vina")[0] is True
    assert cli_front.pending == {"docking_algorithm"}
    assert cli_front.rerun() == DOCK


def test_a_ligand_search_with_the_rerun_declined_leaves_the_ligand_pending(cli_front):
    cli_front.start()

    cli_front.dispatch({"intent": "search_ligand", "name": "heme"}, "search ligand heme", "1", "n")

    assert cli_front.sm.load_latest_parameters()["ligand_ids"] == ["HEM"]
    assert cli_front.pending == {"ligand_ids"}
    assert cli_front.rerun() == ["get_input_files", "prepare_ligands", "dock", "visualize"]
    assert cli_front.pending == set() and cli_front.save()[0] is True


def test_a_chain_of_rerun_and_save_saves(cli_front):
    cli_front.start()
    cli_front.change(center=NEW_CENTER)

    out = cli_front.chain("rerun", "save results as trial")

    assert "Multi-step command summary: 2/2 steps completed." in out
    assert cli_front.planned[-1] == DOCK and cli_front.saved() == ["trial"]


def test_a_chain_stops_at_a_rerun_that_was_stopped(cli_front):
    cli_front.start()
    cli_front.change(center=NEW_CENTER)
    cli_front.tools.stop_dock = True

    out = cli_front.chain("rerun", "save results as trial")

    assert 'Stopped after step 1 ("rerun") failed' in out and cli_front.saved() == []


def test_a_chain_of_undo_rerun_and_save_saves(cli_front):
    cli_front.start()
    first = cli_front.sm.get_parameters_revision()
    cli_front.change(center=NEW_CENTER)
    cli_front.rerun()

    out = cli_front.chain(f"undo {first}", "rerun", "save results as trial")

    assert "Multi-step command summary: 3/3 steps completed." in out and cli_front.saved() == ["trial"]


def test_a_chain_stops_at_a_refused_save(cli_front):
    cli_front.start()
    cli_front.change(center=NEW_CENTER)

    out = cli_front.chain("save results as trial", "rerun")

    assert 'Stopped after step 1 ("save results as trial") failed' in out
    assert cli_front.planned == [ALL_STEPS] and cli_front.saved() == []
