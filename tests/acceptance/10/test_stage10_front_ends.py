"""Stage 10, both front ends on real runs with fake tools: EC3 (same files), EC4 (draft), EC5 (a CLI
Rerun's verdict) and Goal check 5.

    python3 -m pytest tests/acceptance/10/test_stage10_front_ends.py -p no:cacheprovider
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from stage10_support import (
    ALL_STEPS,
    DOCK,
    NEW_CENTER,
    PARAMS,
    PROTEIN_STEPS,
    CliDriver,
    GuiDriver,
    bundle,
    cli_new,
    files,
    read,
    start,
)

pytestmark = pytest.mark.acceptance

OTHER_BOX = [22.0, 22.0, 22.0]
BOX_FILE = "docking_box.json"


@pytest.fixture
def cli(tmp_path, monkeypatch):
    return CliDriver(tmp_path / "cli", monkeypatch)


@pytest.fixture
def gui(tmp_path, monkeypatch):
    return GuiDriver(tmp_path / "gui", monkeypatch)


# ---------------------------------------------------------------------------
# EC3: the same commands leave the same files
# ---------------------------------------------------------------------------

def _parameters(params):
    """Without `max_workers`, whose starting value is the GUI form's own (the worker cap)."""
    return {k: v for k, v in params.items() if k != "max_workers"}


def _seen(front):
    return {"parameters": _parameters(front.sm.load_latest_parameters()), "pending": front.pending,
            "revision": front.sm.get_current_revision(), "box file": (front.job_dir / BOX_FILE).exists()}


def _seed(metadata):
    """Pop the docking seed and answer what the bundle recorded about it.

    A seed is minted per run, like `job_id` and `timestamp`, so two runs that agree in every other
    way still differ in it: the parity comparison cannot hold its value. It holds this answer
    instead, so one front end cannot stop recording a seed the other records. A bundle whose
    `metadata.json` names no seed answers "none" — which is what every bundle says until a seed is
    recorded there, so the comparison reads the same before and after that change."""
    if "seed" not in metadata:
        return "none"
    seed = metadata.pop("seed")
    return "a whole number" if isinstance(seed, int) and not isinstance(seed, bool) else repr(seed)


def _sequence(front):
    """Start, change the box, Rerun (stopped, then completed), undo, Rerun, save: what each left."""
    seen = []
    start(front)
    seen.append(("start", _seen(front)))
    front.change(center=NEW_CENTER)
    front.change(box_size=OTHER_BOX)
    seen.append(("change", _seen(front)))
    front.rerun("cancelled")
    seen.append(("stopped", _seen(front)))
    seen.append(("refused", front.save()[0]))
    front.rerun()
    seen.append(("rerun", _seen(front)))
    front.save("moved")
    front.undo(1)
    seen.append(("undo", _seen(front)))
    front.rerun()
    front.save("back")
    seen.append(("end", _seen(front)))
    for name in ("moved", "back"):
        metadata = read(bundle(front, name) / "metadata.json")
        assert metadata.pop("job_id") == front.session.job_id and metadata.pop("timestamp")
        seed = _seed(metadata)
        metadata["parameters"] = _parameters(metadata["parameters"])
        box = read(bundle(front, name) / BOX_FILE)
        assert box.pop("job_id") == front.session.job_id
        seen.append((name, {"metadata": metadata, "seed": seed, "box": box,
                            "files": sorted(files(bundle(front, name)))}))
    seen.append(("job folder", sorted(p.name for p in front.job_dir.iterdir() if not p.name.endswith(".lock"))))
    return seen


def test_the_same_commands_leave_the_same_files_in_both_front_ends(cli, gui):
    """EC3: "leave the same Parameters, the same pending keys, and a bundle whose `docking_box.json`,
    `metadata.json` Parameters, `source_revision`, scope and artifacts agree".

    Every `metadata.json` key but the three a run mints for itself — `job_id`, `timestamp` and the
    docking seed — is compared by value; of the seed, both ends must agree on whether one was
    recorded and that it is a whole number (`_seed`)."""
    in_cli, in_gui = _sequence(cli), _sequence(gui)

    for (what, left), (_what, right) in zip(in_cli, in_gui, strict=True):
        assert left == right, what
    by_name = dict(in_cli)
    for name in ("moved", "back"):
        assert by_name[name]["seed"] in ("none", "a whole number"), (name, by_name[name]["seed"])
    assert by_name["change"]["pending"] == {"center", "box_size"} and by_name["refused"] is False
    assert by_name["end"]["pending"] == set()
    assert (by_name["moved"]["box"]["center"], by_name["moved"]["box"]["box_size"]) == (NEW_CENTER, OTHER_BOX)
    assert (by_name["back"]["box"]["center"], by_name["back"]["box"]["box_size"]) == (
        PARAMS["center"], PARAMS["box_size"])


def test_no_command_writes_docking_box_json_into_the_job_folder(cli, gui):
    """EC3: "Neither Job folder holds a `docking_box.json`"."""
    for front in (cli, gui):
        start(front)
        front.change(center=NEW_CENTER, box_size=OTHER_BOX)
        front.rerun()
        front.undo(1)
        front.rerun()
        assert front.save()[0] is True
        assert not (front.job_dir / BOX_FILE).exists(), front.name
        assert (bundle(front) / BOX_FILE).exists()


def test_an_older_jobs_docking_box_json_is_left_as_it_is_and_its_bundle_is_saved(cli, gui):
    """EC3: "A bundle of an older Job that has one is saved as before"."""
    for front in (cli, gui):
        start(front)
        older = json.dumps({"center": PARAMS["center"], "box_size": PARAMS["box_size"], "source": "older"})
        (front.job_dir / BOX_FILE).write_text(older)

        assert front.save("same")[0] is True
        front.change(center=NEW_CENTER)
        front.rerun()
        assert front.save("moved")[0] is True

        assert (front.job_dir / BOX_FILE).read_text() == older, front.name
        assert read(bundle(front, "same") / BOX_FILE)["source"] == "older"
        moved = read(bundle(front, "moved") / BOX_FILE)
        assert (moved["center"], moved["source"]) == (NEW_CENTER, "parameters_snapshot")


# ---------------------------------------------------------------------------
# EC4: a CLI change drops an older GUI draft
# ---------------------------------------------------------------------------

def _set_center(cli):
    cli.change(center=NEW_CENTER)


def _use_vina(cli):
    cli.dispatch({"intent": "set_docking_algorithm", "name": "vina"}, "use vina")


def _search(cli):
    cli.dispatch({"intent": "search_ligand", "name": "heme"}, "search ligand heme", "1", "n")


def _draft(front):
    draft = {**front.sm.load_latest_parameters(), "center": [9.0, 9.0, 9.0], "ph": 5.0}
    front.sm.save_draft_parameters(draft)


@pytest.mark.parametrize("command, key, value", [
    (_set_center, "center", NEW_CENTER),
    (_use_vina, "docking_algorithm", "vina"),
    (_search, "ligand_ids", ["HEM"]),
], ids=["set", "use vina", "search ligand"])
def test_a_cli_change_removes_a_gui_draft_so_a_load_shows_the_cli_values(cli, gui, command, key, value):
    """EC4: "removes the draft, so a GUI Load shows the CLI's values"."""
    cli.start()
    _draft(cli)

    command(cli)

    assert cli.sm.load_draft_parameters() is None
    gui.open(cli.job_dir)
    assert gui.state.params[key] == value and gui.state.params["ph"] == 7.4
    assert gui.pending == {key}


@pytest.mark.parametrize("command", [
    lambda cli: cli.change(center=list(PARAMS["center"])),
    lambda cli: cli.dispatch({"intent": "set_docking_algorithm", "name": "moldina"}, "use moldina"),
    lambda cli: cli.dispatch({"intent": "search_ligand", "name": "heme"}, "search ligand heme", "ATP", "n"),
], ids=["set", "use moldina", "search ligand"])
def test_a_cli_command_that_changes_nothing_writes_no_revision_and_keeps_the_draft(cli, command):
    """EC4: "One that changes nothing writes no Revision and keeps the draft"."""
    cli.start()
    _draft(cli)
    before = files(cli.job_dir)

    command(cli)

    assert files(cli.job_dir) == before and cli.sm.load_draft_parameters()["ph"] == 5.0
    assert cli.pending == set()


# ---------------------------------------------------------------------------
# EC5 and Goal check 5: a CLI Rerun that did not complete
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("status", ["cancelled", "failed", "lost", None])
def test_a_cli_rerun_that_did_not_complete_is_never_announced_as_successful(cli, status):
    """EC5: "A CLI Rerun ending `cancelled`, or with an unknown status, with no errors listed, does
    not print "successfully"."""
    cli.start()
    cli.change(center=NEW_CENTER)
    cli.orchestrator.execute_workflow = lambda _w, job_id=None, state_manager=None: {
        "job_id": job_id, "services_executed": ALL_STEPS[:3], "results": {}, "errors": [],
        **({} if status is None else {"status": status})}

    value, out = cli.dispatch({"intent": "rerun_steps", "name": None}, "rerun", "y")

    print(out)
    assert value is False and "successfully" not in out and "✅" not in out
    assert cli.pending == {"center"}


@pytest.mark.parametrize("run", ["first run", "rerun"])
@pytest.mark.parametrize("status, worded", [
    ("cancelled", "cancelled"),
    ("failed", "unknown error"),
    ("lost", "the run ended with status 'lost'."),
    (None, "the run ended with status None."),
])
def test_both_cli_summaries_word_an_ending_without_errors_as_run_outcome_does(cli, status, worded, run):
    """Goal check 5: "Both CLI summaries word an ending without errors as `run_outcome` does"; its
    notes are listed however the run ended."""
    dock = {"status": "partial", "failed_ligands": [{"ligand_id": "HEM", "error": "no atoms"}]}

    def ended(_workflow, job_id=None, state_manager=None):
        return {"job_id": job_id, "services_executed": ALL_STEPS[:3], "results": {"dock": dock}, "errors": [],
                **({} if status is None else {"status": status})}

    if run == "rerun":
        cli.start()
        cli.change(center=NEW_CENTER)
        cli.orchestrator.execute_workflow = ended
        value, out = cli.dispatch({"intent": "rerun_steps", "name": None}, "rerun", "y")
    else:
        cli.orchestrator.execute_workflow = ended
        value, out = cli_new(cli)

    assert value is False and worded in out and "HEM: no atoms" in out, out
    assert "successfully" not in out and "completed with warnings" not in out, out


def test_a_step_a_cli_rerun_did_not_finish_no_longer_counts_as_executed(cli):
    """Goal check 5: "a Step it was asked for and did not finish no longer counts as executed"."""
    cli.start()
    cli.change(protein_id="1HSG")

    cli.rerun("failed:prepare_proteins")

    on_disk = read(cli.job_dir / "workflow_results.json")
    assert cli.session.last_results["services_executed"] == ["get_input_files", "prepare_ligands"]
    assert cli.session.last_results["services_executed"] == on_disk["services_executed"]
    assert set(cli.session.last_results["results"]) == set(on_disk["results"])
    assert cli.rerun() == PROTEIN_STEPS
    assert cli.session.last_results["services_executed"] == ALL_STEPS


def test_a_cli_rerun_keeps_what_the_job_was_asked_to_run(cli):
    """Design table: "the merged result"; the Rerun of a pending change runs the Steps that change
    invalidates and the merged result is the Session's.

    With nothing left pending, a second bare `rerun` plans nothing. What the Job was asked to run is
    read from what it ran and what is left to rerun, not from a `services_planned` key."""
    cli_new(cli)
    cli.change(center=NEW_CENTER)
    assert cli.rerun() == DOCK

    assert cli.session.last_results["status"] == "completed"
    assert cli.session.last_results["services_executed"] == ALL_STEPS
    assert cli.pending == set()
    assert cli.rerun() is None


# ---------------------------------------------------------------------------
# EC8: the CLI's geometry command, through the shared reader
# ---------------------------------------------------------------------------

def test_the_cli_centres_the_box_on_the_receptor(cli):
    cli.start()
    receptor = Path(cli.session.last_results["results"]["prepare_protein"]["prepared_proteins"][0]["pdb_path"])
    receptor.write_text(
        "ATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00  0.00           C\n"
        "ATOM      2  CA  ALA A   2      10.000  20.000  30.000  1.00  0.00           C\n")

    cli.dispatch({"intent": "set_protein_geometry", "name": "center"}, "set up box center as protein center")

    assert cli.sm.load_latest_parameters()["center"] == [5.0, 10.0, 15.0] and cli.pending == {"center"}
