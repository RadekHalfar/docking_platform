"""Stage 23, EC1: one rerun rule, the same in both front ends (R10-12, R10-16, R10-23), and the
Session module as the one home of "what has not run" (EC3, R9-8).

Each row runs on the same Job state in the CLI and in the GUI, typed the way a user types it
(`stage23_support.say`: `split_commands`/`recognize_intent` and the dispatch, or the chat's
`submit`). Every run is a real `execute_workflow` on Stage 9's fake Tool services.

    python3 -m pytest tests/acceptance/23/test_stage23_rerun_rule.py -p no:cacheprovider
"""

from __future__ import annotations

import json
import re

import pytest
from stage23_support import (
    ALL_STEPS,
    DOCK,
    DRIVERS,
    NEW_CENTER,
    STEPS,
    cli,
    copy_job,
    job_folders,
    job_ran,
    opened,
    runs,
    saved_parameters,
    say,
    workflow_reply,
)

from services.llm_orchestrator.workflow_definition import STEP_LABELS

pytestmark = pytest.mark.acceptance

NOTHING = re.compile(r"nothing to re(run|dock)", re.IGNORECASE)


@pytest.fixture(params=list(DRIVERS))
def front(request, tmp_path, monkeypatch):
    return DRIVERS[request.param](tmp_path / "out", monkeypatch)


def _calls(front) -> int:
    return len(front.tools.calls)


# ---------------------------------------------------------------------------
# A bare rerun with nothing changed
# ---------------------------------------------------------------------------

def test_a_bare_rerun_with_nothing_changed_runs_nothing(front):
    """EC1: "A bare `rerun` with nothing changed since a completed run: both reply that there is
    nothing to rerun and no Tool is called." Nothing is added to the run record either."""
    front.start()
    calls, recorded = _calls(front), len(runs(front.job_dir))

    said = say(front, "rerun", "y")

    assert NOTHING.search(said), said
    assert _calls(front) == calls and len(runs(front.job_dir)) == recorded
    assert front.planned == [ALL_STEPS]


@pytest.mark.parametrize("word", ["redock", "run"])
def test_the_other_run_words_follow_the_same_rule(front, word):
    """EC1 through the user's command path: every word `recognize_intent` reads as `rerun_steps`."""
    front.start()
    calls = _calls(front)

    said = say(front, word, "y")

    assert NOTHING.search(said), said
    assert _calls(front) == calls


def test_an_empty_plan_says_why(tmp_path, monkeypatch):
    """Public interface: `plan_rerun(...) -> RerunPlan` "gains a `reason` (why the plan is empty:
    nothing changed, already Vina) that both front ends print"; a plan with Steps has none."""
    front = DRIVERS["gui"](tmp_path / "out", monkeypatch)
    front.start()

    empty = front.session.plan_rerun()
    assert empty.steps == [] and empty.reason

    planned = front.session.plan_rerun({"center"})
    assert planned.steps == DOCK and not planned.reason


# ---------------------------------------------------------------------------
# "dock with vina" when already Vina
# ---------------------------------------------------------------------------

def test_dock_with_vina_docks_once_then_says_already_vina(front):
    """EC1: ""dock with vina" when the algorithm is already Vina: both reply "already" and no Tool
    is called." Real-data example: ""dock with vina" docks once, and a second time it says
    "already Vina""."""
    front.start()

    first = say(front, "dock with vina", "y")
    assert front.planned[-1] == DOCK, first
    assert front.sm.load_latest_parameters()["docking_algorithm"] == "vina"
    calls, recorded = _calls(front), len(runs(front.job_dir))

    second = say(front, "dock with vina", "y")

    assert "already" in second.lower() and "vina" in second.lower(), second
    assert _calls(front) == calls and len(runs(front.job_dir)) == recorded
    assert front.pending == set()


# ---------------------------------------------------------------------------
# After a run that did not complete
# ---------------------------------------------------------------------------

FAILED_AT = {
    "dock": ("failed", DOCK),
    "prepare_protein": ("failed:prepare_proteins", ["prepare_protein", "dock", "visualize"]),
    "prepare_ligands": ("failed:prepare_ligands", ["prepare_ligands", "prepare_protein", "dock", "visualize"]),
}


@pytest.mark.parametrize("step", FAILED_AT)
def test_after_a_failed_run_both_resume_from_the_step_that_failed(front, step):
    """EC1: "After a run that failed ... at Step *k*: both plan Steps *k*..5"; once that Rerun
    completes, the results can be saved."""
    how, expected = FAILED_AT[step]
    front.start(how)

    say(front, "rerun", "y")

    assert front.planned[-1] == expected
    assert runs(front.job_dir)[-1]["status"] == "completed"
    assert front.save()[0] is True


def test_after_an_interrupted_run_both_plan_the_same_steps_from_the_interrupted_one(tmp_path, monkeypatch):
    """EC1: "After a run that ... was interrupted at Step *k*: both plan Steps *k*..5": the two front
    ends plan alike on the same Job state, every Step from the interrupted one on is planned, and
    none the Job was not asked for (Stage 9 EC7 keeps the interrupted run's own Steps plannable,
    so Steps before *k* may be planned again)."""
    job = job_ran(tmp_path / "job", ALL_STEPS, "interrupted:prepare_proteins")
    planned = {}
    for kind in DRIVERS:
        front = opened(kind, copy_job(job, tmp_path / kind), monkeypatch)
        say(front, "rerun", "y")
        planned[kind] = front.planned[-1]
        assert runs(front.job_dir)[-1]["status"] == "completed", kind

    assert planned["cli"] == planned["gui"]
    assert set(planned["cli"]) >= {"prepare_protein", "dock", "visualize"}
    assert planned["cli"] == [s for s in ALL_STEPS if s in planned["cli"]]


def test_a_failed_run_resumes_only_steps_the_job_was_asked_for(tmp_path, monkeypatch):
    """EC1: "(only those the Job was asked to run)": a Job asked for the protein's download and
    preparation only, failed at the preparation, plans the preparation alone in both."""
    job = job_ran(tmp_path / "job", ["get_input_files", "prepare_protein"], "failed:prepare_proteins")
    for kind in DRIVERS:
        front = opened(kind, copy_job(job, tmp_path / kind), monkeypatch)

        say(front, "rerun", "y")

        assert front.planned == [["prepare_protein"]], kind


def test_a_smaller_rerun_after_an_interrupted_run_still_plans_its_steps(tmp_path, monkeypatch):
    """EC1: "a smaller rerun still plans its Steps (Stage 9 EC6/EC7)": a dock-only change after a
    run interrupted at the protein's preparation still plans that preparation, alike in both."""
    job = job_ran(tmp_path / "job", ALL_STEPS, "interrupted:prepare_proteins")
    planned = {}
    for kind in DRIVERS:
        front = opened(kind, copy_job(job, tmp_path / kind), monkeypatch)
        front.change(center=NEW_CENTER)

        say(front, "rerun", "y")

        planned[kind] = front.planned[-1]
        assert set(planned[kind]) >= {"prepare_protein", "dock", "visualize"}, kind
    assert planned["cli"] == planned["gui"]


def test_a_rerun_already_run_by_another_session_is_not_planned_again(tmp_path, monkeypatch):
    """EC3 (R9-8, "what has not run" in one place, the run record): a change this Session made and
    another Session on the same Job has since run is not planned again here."""
    for kind in DRIVERS:
        here = DRIVERS[kind](tmp_path / kind, monkeypatch)
        here.start()
        here.change(center=NEW_CENTER)
        there = opened("gui", here.job_dir, monkeypatch)
        assert there.rerun() == DOCK
        calls = len(here.tools.calls)

        said = say(here, "rerun", "y")

        assert NOTHING.search(said), (kind, said)
        assert len(here.tools.calls) == calls and here.pending == set(), kind


# ---------------------------------------------------------------------------
# The CLI runs all five Steps
# ---------------------------------------------------------------------------

def test_a_cli_request_that_does_not_mention_visualization_runs_all_five_steps(monkeypatch, tmp_path, capsys):
    """EC1: "A CLI request that does not mention visualization runs all five Steps", whatever Step
    list the LLM gives."""
    request = "Dock 6lu7 with ATP, center 1 2 3, box 20 20 20"
    reply = workflow_reply(services=STEPS[:4], protein_id="6LU7", ligand_ids=["ATP"],
                           center=[1, 2, 3], box_size=[20, 20, 20])

    code, _client, tools = cli(monkeypatch, tmp_path / "out", request, replies=[reply], answers=["y"])

    out = capsys.readouterr().out
    assert code == 0, out
    assert "convert_docked_poses" in tools.calls, tools.calls
    [job] = job_folders(tmp_path / "out")
    assert json.loads((job / "workflow_results.json").read_text(encoding="utf-8"))["services_executed"] == ALL_STEPS


# ---------------------------------------------------------------------------
# A save names the Steps it saved
# ---------------------------------------------------------------------------

def _names_each(text: str, steps) -> list:
    """The *steps* that *text* names neither by name nor by label."""
    low = text.lower()
    return [s for s in steps if s.lower() not in low and STEP_LABELS[s].lower() not in low]


def test_a_save_reports_and_records_the_steps_it_saved(front):
    """EC1: "A save reports and records the Steps it saved"; public interface:
    `save_session_results(...)` "records `steps_saved` in `metadata.json`"."""
    front.start()

    saved, text = front.save("trial")

    assert saved is True
    metadata = json.loads((front.job_dir / "saved_results" / "trial" / "metadata.json").read_text(encoding="utf-8"))
    assert {"dock", "visualize"} <= set(metadata["steps_saved"]) <= set(ALL_STEPS)
    assert _names_each(text, metadata["steps_saved"]) == [], text


def test_a_save_of_a_job_that_never_visualized_does_not_claim_it(tmp_path, monkeypatch):
    """EC1 with R10-16: a Job whose run had no visualization Step (one the CLI made before this
    stage) saved with scope `all` records the dock and not the visualization, in both."""
    job = job_ran(tmp_path / "job", ALL_STEPS[:4])
    for kind in DRIVERS:
        front = opened(kind, copy_job(job, tmp_path / kind), monkeypatch)

        saved, text = front.save("trial")

        assert saved is True, (kind, text)
        metadata = json.loads((front.job_dir / "saved_results" / "trial" / "metadata.json").read_text(encoding="utf-8"))
        assert "dock" in metadata["steps_saved"] and "visualize" not in metadata["steps_saved"], kind
        assert _names_each(text, metadata["steps_saved"]) == [], (kind, text)


# ---------------------------------------------------------------------------
# One default box (fork 1)
# ---------------------------------------------------------------------------

def _gui_proposed_box() -> list:
    """The box size the GUI fills in when a centre is picked with no size set."""
    from ui.core import box_picker
    from ui.core.form import BOX_FORM_KEYS
    from ui.core.state import GuiSession
    from ui.worker_cap import WorkerCap

    state = GuiSession(worker_cap=WorkerCap(10, "compose"))
    box_picker.apply_viewer_click(state, [1.0, 2.0, 3.0])
    return [float(state.form[key]) for key in BOX_FORM_KEYS[3:]]


def _cli_proposed_box(monkeypatch, out) -> list:
    """The box size the CLI saves when its legacy clarification offers one and the user takes it."""
    request = "Dock 6lu7 with ATP at center 1 2 3"
    reply = workflow_reply(protein_id="6LU7", ligand_ids=["ATP"], center=[1, 2, 3])
    asked: list = []
    cli(monkeypatch, out, "--clarification-mode", "legacy", request, replies=[reply], answers=["y", "n"], asked=asked)
    assert any("box size" in question.lower() for question in asked), asked
    return saved_parameters(out)["box_size"]


def test_both_front_ends_propose_the_same_default_box(monkeypatch, tmp_path):
    """Scope: "one default box for both front ends (fork 1)" (R10-23). Holds under either option."""
    assert _cli_proposed_box(monkeypatch, tmp_path / "out") == _gui_proposed_box()


def test_the_default_box_is_the_parameter_tables(monkeypatch, tmp_path):
    """Fork 1 (a), recommended: "Both front ends propose `DEFAULT_BOX_SIZE` [25, 30, 35], from the
    parameter table". Under (b) this row reads `[20.0, 20.0, 20.0]` instead."""
    from services.llm_orchestrator.workflow_definition import DEFAULT_BOX_SIZE

    assert list(DEFAULT_BOX_SIZE) == [25.0, 30.0, 35.0]
    assert _gui_proposed_box() == [25.0, 30.0, 35.0]
    assert _cli_proposed_box(monkeypatch, tmp_path / "out") == [25.0, 30.0, 35.0]
