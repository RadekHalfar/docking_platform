"""What the two front ends do today around a Session, pinned for Stage 10, beyond Stage 9's table:
starting a Job, changing Parameters, undo's files, a bundle's contents, and what is said after each
way a run ends.

Left out on purpose, the stage's five intended differences: the CLI's `compare` output, a
Comparison's strictness (and the bundle's `preparation.ligand`), `docking_box.json` in the Job
folder, a GUI draft after a CLI change, and a CLI Rerun that ended without `completed` and without
errors (with the `services_executed` of one that did not complete).

Amended by `/amend-acceptance 10` for Stage 23, where four rows pinned behaviour the owner decided
to change: the CLI's reader of a parameter change (`read_change`), a Job of fewer than five Steps
(the CLI's `new` now plans all five), the GUI's word for a stopped run (R10-18) and a bundle's
`metadata.json` keys (`steps_saved` is additive).

    python3 -m pytest tests/characterization/10 -p no:cacheprovider
"""

from __future__ import annotations

import json
import re

import pytest
from char10_support import (
    ALL_STEPS,
    DOCK,
    DRIVERS,
    NEW_CENTER,
    PARAMS,
    CliDriver,
    GuiDriver,
    bundle,
    cli_new,
    dock_reports,
    ending,
    events,
    files,
    job_ran,
    parse_as,
    read,
    read_change_as,
    start,
)

from services.llm_orchestrator.interactive_session import save_results_bundle
from ui.core import run_control

STEP_EVENTS = [("state_update", step) for step in ALL_STEPS]


@pytest.fixture(params=list(DRIVERS))
def front(request, tmp_path, monkeypatch):
    return DRIVERS[request.param](tmp_path / "out", monkeypatch)


@pytest.fixture
def cli_front(tmp_path, monkeypatch):
    return CliDriver(tmp_path / "out", monkeypatch)


@pytest.fixture
def gui_front(tmp_path, monkeypatch):
    return GuiDriver(tmp_path / "out", monkeypatch)


def _job_dirs(front):
    return sorted(p.name for p in front.output_base.iterdir())


# ---------------------------------------------------------------------------
# Starting a Job
# ---------------------------------------------------------------------------

def test_a_new_job_has_one_parameters_revision_then_its_steps(front):
    start(front)

    assert _job_dirs(front) == [front.session.job_id]
    assert front.session.job_id.startswith("job_") and front.sm.job_dir.name == front.session.job_id
    assert events(front.sm) == [("parameters_update", "initial_parse"), *STEP_EVENTS]
    params = front.sm.load_latest_parameters()
    assert {k: params[k] for k in PARAMS} == PARAMS
    assert front.sm.load_draft_parameters() is None
    assert front.pending == set()
    assert front.session.last_results["status"] == "completed"
    assert front.session.last_results["services_executed"] == ALL_STEPS


@pytest.mark.parametrize("how", ["failed", "cancelled"])
def test_a_new_job_whose_run_did_not_complete_stays_active_with_its_result(front, how):
    start(front, how)

    assert _job_dirs(front) == [front.session.job_id]
    assert front.session.last_results["status"] == how
    assert front.session.last_results["services_executed"] == ["get_input_files", "prepare_ligands", "prepare_protein"]
    assert front.pending == set()


class _NoStart:
    def start_workflow(self, *_args, **_kwargs):
        raise RuntimeError("can't start new thread")


def test_a_gui_run_that_cannot_start_leaves_no_folder_and_no_session_and_can_be_tried_again(gui_front):
    front = gui_front
    front.state.form["input_mode"] = "rcsb"
    front._fill(PARAMS)
    messages = list(front.state.messages)

    outcome = run_control.run_docking(front.state, front.output_base, _NoStart)

    assert outcome.error == "Could not start the run — see the log for details."
    assert _job_dirs(front) == [] and not front.session.has_active_job()
    assert (front.state.job_id, front.state.viewed_job_id, front.state.bridge) == (None, None, None)
    assert front.state.messages == messages
    front.start()
    assert _job_dirs(front) == [front.session.job_id]


def test_a_gui_redock_that_cannot_start_keeps_the_job_and_its_pending_change(gui_front):
    front = gui_front
    front.start()
    job_id = front.session.job_id
    front._fill({"center": NEW_CENTER})
    assert front.plan() == DOCK

    outcome = run_control.confirm_redock(front.state, front.output_base, _NoStart)

    assert outcome.error == "Could not start the redock — see the log for details."
    assert front.session.job_id == job_id and _job_dirs(front) == [job_id]
    assert front.pending == {"center"} and front.state.pending_rerun is None
    assert front.rerun() == DOCK


def test_a_cli_new_interrupted_at_its_confirmation_leaves_no_folder_and_no_job(cli_front):
    cli_front.start()
    previous = _job_dirs(cli_front)
    parse_as(cli_front.monkeypatch)

    class _Interrupt:
        def strip(self):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        cli_front.dispatch({"intent": "new_workflow", "name": None}, "new dock it", _Interrupt())

    assert _job_dirs(cli_front) == previous and not cli_front.session.has_active_job()


def test_a_cli_new_that_cannot_be_parsed_leaves_no_folder_and_says_there_is_no_job(cli_front):
    cli_front.start()
    previous = _job_dirs(cli_front)

    def no_parse(_llm, _text):
        raise ValueError("the model answered nonsense")

    cli_front.monkeypatch.setattr("nlp_orchestrator.parse_workflow_with_llm", no_parse)
    value, out = cli_front.dispatch({"intent": "new_workflow", "name": None}, "new dock it")

    assert value is False and _job_dirs(cli_front) == previous and not cli_front.session.has_active_job()
    assert "❌ Failed to process workflow: the model answered nonsense" in out
    assert "No active job now: start one with 'new <request>'." in out


def test_a_cli_new_whose_run_raises_is_activated_as_failed(cli_front):
    def boom(*_args, **_kwargs):
        raise RuntimeError("lost the disk")

    cli_front.orchestrator.execute_workflow = boom
    value, out = cli_new(cli_front)

    assert value is False and "❌ Failed to process workflow: lost the disk" in out
    assert _job_dirs(cli_front) == [cli_front.session.job_id]
    assert cli_front.session.last_results == {"status": "failed", "services_executed": [], "results": {}}


def test_a_cli_new_declined_is_kept_and_reruns_what_it_planned(cli_front):
    value, out = cli_new(cli_front, answer="n")

    assert value is True and "Workflow cancelled." in out and cli_front.planned == []
    assert _job_dirs(cli_front) == [cli_front.session.job_id]
    assert events(cli_front.sm) == [("parameters_update", "initial_parse")]
    cli_front.change(center=NEW_CENTER)
    assert cli_front.rerun() == ALL_STEPS


# ---------------------------------------------------------------------------
# Changing Parameters, and what a Rerun refuses
# ---------------------------------------------------------------------------

def test_a_change_is_one_interactive_update_revision_that_keeps_every_other_value(front):
    start(front)
    before = front.sm.load_latest_parameters()

    front.change(center=NEW_CENTER)

    assert events(front.sm)[-1] == ("parameters_update", "interactive_update")
    assert front.sm.get_current_revision() == len(ALL_STEPS) + 2
    assert front.sm.load_latest_parameters() == {**before, "center": NEW_CENTER}


def test_a_ligand_search_is_one_search_ligand_revision(cli_front):
    cli_front.start()
    revision = cli_front.sm.get_current_revision()

    _value, out = cli_front.dispatch({"intent": "search_ligand", "name": "heme"}, "search ligand heme", "1", "n")

    assert events(cli_front.sm)[-1] == ("parameters_update", "search_ligand")
    assert cli_front.sm.get_current_revision() == revision + 1
    assert "✅ Selected ligand: HEM\nType 'rerun' to continue workflow with the selected ligand." in out


def test_what_the_cli_prints_for_a_change_and_for_no_change(cli_front):
    """The change comes from Stage 23's one reader (`/amend-acceptance 10`: `read_change` replaced
    `extract_updates_from_command_with_llm`, a different signature and return type), so the typed
    command holds the centre's numbers (R9-14)."""
    cli_front.start()
    read_change_as(cli_front, "set center to 4 5 6", center=NEW_CENTER)
    intent = {"intent": "update_parameters", "name": None}

    assert cli_front.dispatch(intent, "set center to 4 5 6")[1] == (
        "Parameter updates:\n  center: [4.0, 5.0, 6.0]\n✅ Parameters saved to disk.\n"
        "\nParameters updated. Type 'rerun' or 'dock' to re-execute affected steps.\n")
    assert cli_front.dispatch(intent, "set center to 4 5 6")[1] == (
        "Parameter updates:\n  center: [4.0, 5.0, 6.0]\nNo parameter changed — nothing saved.\n")


def test_a_gui_redock_with_a_cleared_box_is_refused_and_writes_nothing(gui_front):
    front = gui_front
    front.start()
    before = files(front.job_dir)
    front._fill({"center": ["", "", ""]})

    outcome = run_control.run_docking(front.state, front.output_base, lambda: None)

    assert outcome.error == "Cannot redock — required parameters are missing: center (required by 'dock')"
    assert files(front.job_dir) == before and front.pending == set() and front.state.pending_rerun is None


def test_a_cli_rerun_with_a_missing_parameter_is_refused(cli_front):
    cli_front.start()
    cli_front.change(center=[])

    value, out = cli_front.dispatch({"intent": "rerun_steps", "name": None}, "rerun")

    assert value is False and len(cli_front.planned) == 1
    assert "❌ Cannot rerun — required parameters are missing:\n   • center (required by 'dock')\n" in out


def test_a_cli_job_of_two_steps_never_runs_a_step_it_was_not_asked_for(cli_front):
    """Amended (`/amend-acceptance 10`): the Job is opened from disk, because since Stage 23 the
    CLI's `new` plans every Step (EC1, R10-16), so it cannot start a Job of two. What a change
    plans is unchanged; the words for a plan with no Step are Stage 23's `reason`, pinned there."""
    two = ["get_input_files", "prepare_protein"]
    cli_front.open(job_ran(cli_front.output_base, two))
    cli_front.change(center=NEW_CENTER)
    planned = list(cli_front.planned)

    value, out = cli_front.dispatch({"intent": "rerun_steps", "name": None}, "rerun")

    assert value is False and "✅" not in out, out
    assert cli_front.planned == planned and cli_front.pending == {"center"}
    cli_front.change(protein_id="1HSG")
    assert cli_front.rerun() == two


# ---------------------------------------------------------------------------
# Undo's files
# ---------------------------------------------------------------------------

def test_undo_restores_the_parameters_as_a_new_revision_and_drops_a_draft(front):
    start(front)
    first = front.sm.load_latest_parameters()
    front.change(center=NEW_CENTER)
    revision = front.sm.get_current_revision()
    runtime_state = front.sm.load_latest_state()
    front.sm.save_draft_parameters({**first, "ph": 5.0})

    front.undo(1)

    assert front.sm.load_latest_parameters() == first
    assert front.sm.get_current_revision() == front.sm.get_parameters_revision() == revision + 1
    assert events(front.sm)[-1] == ("undo_restore", 1)
    assert front.sm.load_latest_state() == runtime_state
    assert front.sm.load_draft_parameters() is None


@pytest.mark.parametrize("revision, text", [
    (2, "Revision 2 has no parameter checkpoint — only revisions marked [params] in "),
    (99, "99"),
], ids=["a Step's", "unknown"])
def test_an_undo_that_is_refused_writes_nothing_and_keeps_a_draft(front, revision, text):
    start(front)
    front.change(center=NEW_CENTER)
    front.sm.save_draft_parameters({**PARAMS, "ph": 5.0})
    before = files(front.job_dir)

    reply = front.undo(revision)

    assert text in reply
    assert reply.startswith("❌ " if front.name == "cli" else ("Revision 2" if revision == 2 else "Cannot restore"))
    assert files(front.job_dir) == before and front.pending == {"center"}


# ---------------------------------------------------------------------------
# A bundle
# ---------------------------------------------------------------------------

def test_a_bundle_holds_the_parameters_revision_and_box_of_the_run(front):
    start(front)
    front.change(center=NEW_CENTER)
    front.rerun()

    assert front.save()[0] is True

    metadata = read(bundle(front) / "metadata.json")
    # A superset since `/amend-acceptance 10`: Stage 23 adds `steps_saved`, an additive key of the
    # saved-bundle contract (its own checks pin it).
    assert set(metadata) >= {"name", "job_id", "source_revision", "timestamp", "scope", "artifacts", "parameters",
                             "preparation_version", "preparation"}
    assert (metadata["name"], metadata["job_id"], metadata["scope"]) == ("trial", front.session.job_id, "all")
    assert metadata["source_revision"] == front.sm.get_current_revision() == len(ALL_STEPS) + 4
    assert metadata["parameters"] == front.sm.load_latest_parameters()
    assert metadata["artifacts"] == ["docking_results", "docking_box.json"]
    assert metadata["preparation_version"] == 2
    box = read(bundle(front) / "docking_box.json")
    assert (box["job_id"], box["center"], box["box_size"]) == (
        front.session.job_id, NEW_CENTER, PARAMS["box_size"])
    assert sorted(files(bundle(front))) == ["docking_box.json", "docking_results/ATP_out.pdbqt",
                                            "docking_results/current_docking_run.json", "metadata.json"]


def test_a_name_that_is_taken_is_not_replaced_without_asking(front):
    start(front)
    front.save()
    before = files(bundle(front))

    if front.name == "gui":
        saved, text = front.save()
        assert saved is False and "A bundle named `trial` already exists" in text
        assert front.saved() == ["trial"]
    else:
        value, out = front.dispatch({"intent": "save_results", "name": "trial", "scope": "all"}, "save", "n")
        assert value is True and "A bundle named 'trial' already exists." in out
        other = next(name for name in front.saved() if name != "trial")
        assert other.startswith("trial_") and f"✅ Saved bundle '{other}' (scope: all)" in out
    assert files(bundle(front)) == before


BOX = {"center": PARAMS["center"], "box_size": PARAMS["box_size"]}


@pytest.mark.parametrize("on_disk, parameters, expected", [
    ({**BOX, "source": "older"}, BOX, {**BOX, "source": "older"}),
    ({**BOX, "center": NEW_CENTER, "source": "older"}, BOX, {**BOX, "source": "parameters_snapshot"}),
    (None, BOX, {**BOX, "source": "parameters_snapshot"}),
    ({**BOX, "source": "older"}, {}, {**BOX, "source": "older"}),
    (None, {}, None),
], ids=["same box", "another box", "no file", "no box in the parameters", "neither"])
def test_the_box_of_a_bundle_whose_job_folder_may_hold_docking_box_json(tmp_path, on_disk, parameters, expected):
    """EC3: "A bundle of an older Job that has one is saved as before"."""
    job = tmp_path / "job_20261207_000002_char10"
    job.mkdir()
    if on_disk is not None:
        (job / "docking_box.json").write_text(json.dumps(on_disk))

    result = save_results_bundle(job, "trial", "all", 3, dict(parameters))

    path = job / "saved_results" / "trial" / "docking_box.json"
    assert result["success"] is True and result["artifacts"] == ([] if expected is None else ["docking_box.json"])
    if expected is None:
        assert not path.exists()
    else:
        assert {k: v for k, v in read(path).items() if k != "job_id"} == expected


# ---------------------------------------------------------------------------
# What is said after each way a run ends
# ---------------------------------------------------------------------------

PARTIAL = {"status": "partial", "failed_ligands": [{"ligand_id": "HEM", "error": "no *atoms*"}]}
CLI_NOTE = "\n⚠️ Warnings:\n  - Run docking: HEM: no *atoms* -- not docked\n"


def _rerun_text(front, how="completed"):
    front.change(center=NEW_CENTER)
    if front.name == "gui":
        front.rerun(how)
        return front.reply
    with ending(front.tools, how):
        out = front.dispatch({"intent": "rerun_steps", "name": None}, "rerun", "y")[1]
    assert out.startswith("\nRerun plan:\n  1. Run docking\n  2. Generate visualization\n")
    return out.partition("\nPartial rerun status: ")[2]


@pytest.mark.parametrize("how, cli_text, gui_text", [
    ("completed", "completed\n✅ Partial rerun completed successfully!\n", "Workflow completed successfully!"),
    ("failed", "failed\n  ❌ the tool service is down\n", "Workflow failed: the tool service is down"),
])
def test_what_is_said_after_a_rerun(front, how, cli_text, gui_text):
    start(front)

    assert _rerun_text(front, how) == (cli_text if front.name == "cli" else gui_text)


def test_what_is_said_after_a_rerun_that_was_stopped(front):
    """The CLI's wording word for word. The GUI's says the run did not finish and, since
    `/amend-acceptance 10` (R10-18, Stage 23 EC7), no longer calls the stored Job a "session"
    (it said "Session stopped."); the new wording is the builder's, so it is not pinned here."""
    start(front)

    said = _rerun_text(front, "cancelled")

    if front.name == "cli":
        assert said == "cancelled\n  ❌ Workflow cancelled by user request\n"
    else:
        assert re.search(r"stop|cancel", said, re.IGNORECASE), said
        assert "session" not in said.lower(), said


def test_what_is_said_after_a_rerun_with_warnings(front):
    start(front)
    dock_reports(front, **PARTIAL)

    text = _rerun_text(front)

    if front.name == "cli":
        assert text == f"completed\n{CLI_NOTE}⚠️ Partial rerun completed with warnings (above).\n"
    else:
        assert text.startswith("⚠️ Workflow completed with warnings:\n\n- Run docking: HEM: no ")
        assert text.endswith(" -- not docked") and "*atoms*" not in text.replace("\\*", "")


@pytest.mark.parametrize("how, status, tail", [
    ("completed", 0, "\n✅ Workflow completed successfully!\n\nResults saved to: {folder}\n"),
    ("failed", 1, "\nErrors:\n  ❌ the tool service is down\n"),
    ("cancelled", 1, "\nErrors:\n  ❌ Workflow cancelled by user request\n"),
])
def test_what_the_cli_prints_after_a_first_run(cli_front, how, status, tail):
    value, out = cli_new(cli_front, how)

    ran = ALL_STEPS if how == "completed" else ALL_STEPS[:3]
    assert value is (status == 0)
    assert f"\nJob ID: {cli_front.session.job_id}\nStatus: {how}\nServices Executed: {', '.join(ran)}\n" in out
    assert out.endswith(tail.format(folder=cli_front.job_dir))


def test_what_the_cli_prints_after_a_first_run_with_warnings(cli_front):
    dock_reports(cli_front, **PARTIAL)

    value, out = cli_new(cli_front)

    assert value is True and "successfully" not in out
    assert f"{CLI_NOTE}\n⚠️ Workflow completed with warnings (above).\n" in out
