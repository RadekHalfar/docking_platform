"""A saved bundle holds what its Parameters produced, whatever sequence of commands, from one Session
or from two open on the same Job, came before. The fake dock writes into each Pose what it was given."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "characterization" / "9"))

from session_driver import CliDriver, FakeTools, GuiDriver, _InlineBridge  # noqa: E402

from ui.core import run_control, save_results  # noqa: E402

NEW_CENTER = [9.0, 9.0, 9.0]


class RealisticTools(FakeTools):
    """Poses say what was docked, and a conversion copies its Pose."""

    fail_conversion = False

    def _run_docking(self, a):
        result = super()._run_docking(a)
        for entry in result["results"]:
            Path(entry["output_path"]).write_text(json.dumps(
                {"protein_id": Path(a["receptor_path"]).stem, "ligand_ids": [entry["ligand_id"]],
                 "center": a["center"]}))
        return result

    def _convert_docked_poses(self, a):
        if self.fail_conversion:
            return {"converted": [], "errors": [{"ligand_id": "ATP", "error": "no"}], "status": "partial"}
        out = Path(a["output_dir"])
        out.mkdir(parents=True, exist_ok=True)
        converted = []
        for entry in a["pose_results"]:
            sdf = out / f"{entry['ligand_id']}_poses.sdf"
            pose = out.parent / "docking_results" / f"{entry['ligand_id']}_out.pdbqt"
            sdf.write_text(pose.read_text())
            converted.append({"ligand_id": entry["ligand_id"], "sdf_path": sdf.as_posix()})
        return {"converted": converted, "errors": [], "status": "ok"}


@pytest.fixture
def tools():
    return RealisticTools()


@pytest.fixture
def cli(tmp_path, monkeypatch, tools):
    driver = CliDriver(tmp_path, monkeypatch, tools=tools)
    driver.start()
    return driver


@pytest.fixture
def gui(cli, monkeypatch, tools):
    driver = GuiDriver(cli.output_base, monkeypatch, tools=tools)
    driver.open(cli.job_dir)
    return driver


def _refused_until_a_rerun(driver):
    """The save is refused; after a Rerun it works and the bundle matches its Parameters."""
    saved, _text = driver.save()
    assert not saved and driver.saved() == []
    assert driver.rerun()
    assert _save(driver)
    _assert_bundle_matches(driver)


def _save(driver, name="trial"):
    driver.save(name)
    return driver.saved() == [name]


def _assert_bundle_matches(driver, name="trial"):
    bundle = driver.job_dir / "saved_results" / name
    parameters = json.loads((bundle / "metadata.json").read_text())["parameters"]
    poses = [*bundle.glob("docking_results/*_out.pdbqt"), *bundle.glob("visualization/*_poses.sdf")]
    assert poses
    for pose in poses:
        docked = json.loads(pose.read_text())
        assert docked == {key: parameters[key] for key in docked}, pose.name


def _confirm(gui):
    run_control.confirm_redock(gui.state, gui.output_base, lambda: _InlineBridge(gui))
    run_control.process_docking_bridge(gui.state)


def test_a_plain_rerun_and_save(cli):
    cli.change(center=NEW_CENTER)
    cli.rerun()
    assert _save(cli)
    _assert_bundle_matches(cli)


@pytest.mark.parametrize("change", [{"protein_id": "1ABC"}, {"ligand_ids": ["HEM"]}])
def test_a_rerun_after_another_sessions_unrun_change_runs_that_change_too(cli, gui, change):
    cli.change(center=NEW_CENTER)
    gui.change(**change)

    cli.rerun()

    assert _save(cli)
    _assert_bundle_matches(cli)


def test_a_rerun_after_another_session_ran_and_undid_a_change(cli, gui):
    cli.change(protein_id="1ABC")
    cli.rerun()
    cli.undo(1)

    gui._fill({"center": NEW_CENTER})
    gui.rerun()

    assert _save(gui)
    _assert_bundle_matches(gui)


def test_run_docking_sees_what_another_session_left_to_run(cli, gui):
    cli.change(protein_id="1ABC")
    cli.rerun()
    cli.undo(1)

    assert gui.plan() == ["get_input_files", "prepare_protein", "dock", "visualize"]


def test_a_plan_confirmed_after_another_sessions_change_cannot_be_saved(cli, gui):
    gui._fill({"center": NEW_CENTER})
    assert gui.plan() == ["dock", "visualize"]
    cli.change(ligand_ids=["HEM"])

    _confirm(gui)

    _refused_until_a_rerun(gui)


def _answering(monkeypatch, before_answering, *answers):
    left = list(answers)

    def fake_input(_prompt=""):
        before_answering()
        return left.pop(0)

    monkeypatch.setattr("builtins.input", fake_input)


def test_a_change_while_the_cli_asks_for_a_name_refuses_the_save(cli, gui, monkeypatch, capsys):
    import nlp_orchestrator

    _answering(monkeypatch, lambda: gui.change(protein_id="1ABC"), "late")

    assert nlp_orchestrator._handle_save_results({"scope": "all", "name": None}, cli.session) is False
    assert cli.saved() == []
    assert "❌ Save failed: the session's parameters or results changed" in capsys.readouterr().out


def test_a_change_while_the_cli_asks_to_overwrite_keeps_the_old_bundle(cli, gui, monkeypatch):
    import nlp_orchestrator

    assert _save(cli)
    _answering(monkeypatch, lambda: gui.change(protein_id="1ABC"), "y")

    assert nlp_orchestrator._handle_save_results({"scope": "all", "name": "trial"}, cli.session) is False
    _assert_bundle_matches(cli)


def test_a_change_between_the_guis_check_and_its_copy_refuses_the_save(cli, gui):
    _reply, job = save_results.plan_save(gui.state, gui.output_base, "late", "all")
    cli.change(protein_id="1ABC")

    result = save_results.write_bundle(job)

    assert gui.saved() == []
    assert save_results.finish_save(gui.state, job, result).startswith(
        "Save failed: the session's parameters or results changed")


def test_a_failed_conversion_leaves_the_earlier_runs_converted_poses_out(cli, tools):
    cli.change(center=NEW_CENTER)
    tools.fail_conversion = True
    cli.rerun()

    assert _save(cli)
    _assert_bundle_matches(cli)


def test_run_docking_drops_a_pending_change_that_another_session_ran(cli, gui):
    gui.change(center=NEW_CENTER)
    cli.rerun()

    gui.plan()
    run_control.cancel_redock(gui.state)

    assert _save(gui)
    _assert_bundle_matches(gui)
