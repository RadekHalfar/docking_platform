"""Stage 12b, both front ends below the page: EC2 and EC3's refusals in the CLI and the GUI
form, EC7's Comparison warning in the CLI, and EC8 (front-end parity, Q3).

    python3 -m pytest tests/acceptance/12b/test_stage12b_front_ends.py -p no:cacheprovider

The CLI is Stage 11's scripted `main()` with a stand-in LLM and faked Tool services; the GUI
half stops at `ui/core` (the NiceGUI page is the GUI tier, `test_stage12b_gui.py`).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from stage12b_support import (
    BOX,
    assembly_entry,
    cli,
    gui_state,
    job_folders,
    ligand_entry,
    results_file,
    run_workflow,
    saved_parameters,
)

pytestmark = pytest.mark.acceptance

FAILED = "❌ Failed to process workflow: "


def workflow_reply(**parameters) -> str:
    """What the LLM answers a request with."""
    from stage12_support import workflow_reply as reply

    return reply(**parameters)


def asking(request: str) -> str:
    """*request* with the Docking box its fake reply carries named in it.

    A box number in an LLM reply is kept only when the user's own text holds that number,
    sign included; otherwise that box is dropped and the front end asks for the box again.
    These rows are about the co-dock rule, not about the box, so each request types `BOX`'s
    own numbers (`1.0` as a user types it, "1") and the reply's box is the user's.
    """
    typed = [f"{number:g}" for number in (*BOX["center"], *BOX["box_size"])]
    return "{}, center {} {} {}, box {} {} {}".format(request, *typed)


def _form(**form):
    """A GUI session whose form is filled, with the Docking box already set."""
    return gui_state(**form)


def _collect(state):
    from ui.core.form import sync_form_into_params

    return sync_form_into_params(state)


# ---------------------------------------------------------------------------
# EC2, EC3. The CLI
# ---------------------------------------------------------------------------

def test_the_cli_refuses_copies_the_llm_read_without_co_dock(monkeypatch, tmp_path, capsys):
    """EC2: the CLI is one of the two front ends the refusal must hold in; the message names
    co-docking, nothing is downloaded and no Job folder is left behind."""
    reply = workflow_reply(protein_id="6LU7", ligand_ids=["ATP", "ATP"], **BOX)

    code, _client, tools = cli(monkeypatch, tmp_path, asking("dock 6lu7 with two ATP"),
                               replies=[reply], answers=["y", "y"])

    out = capsys.readouterr().out
    [complaint] = [line for line in out.splitlines() if line.startswith("❌")]
    assert code == 1 and complaint.startswith(FAILED + "Ligands: ")
    assert "co-dock" in complaint and "ATP" in complaint
    assert tools.calls == [] and job_folders(tmp_path) == []


def test_the_cli_docks_copies_when_the_llm_asks_to_co_dock(monkeypatch, tmp_path, capsys):
    """EC2: "With `co_dock` true they pass all four"; EC1 through the CLI."""
    reply = workflow_reply(protein_id="6LU7", ligand_ids=["ATP", "ATP"], co_dock=True, **BOX)

    code, _client, tools = cli(monkeypatch, tmp_path, asking("dock 6lu7 with two ATP"),
                               replies=[reply], answers=["y", "y"])

    assert code == 0, capsys.readouterr().out
    assert tools.calls.count("run_docking") == 1
    assert saved_parameters(tmp_path)["co_dock"] is True


def test_the_cli_refuses_co_dock_beside_a_ligand_folder(monkeypatch, tmp_path, capsys):
    """EC3: ""`co_dock` true beside `ligand_folder` ... in the CLI"."""
    reply = workflow_reply(protein_id="6LU7", ligand_folder="/data/ligs", co_dock=True, **BOX)

    code, _client, tools = cli(monkeypatch, tmp_path, asking("co-dock the folder /data/ligs"),
                               replies=[reply], answers=["y", "y"])

    out = capsys.readouterr().out
    [complaint] = [line for line in out.splitlines() if line.startswith("❌")]
    assert code == 1 and complaint.startswith(FAILED + "Ligands: ") and "folder" in complaint
    assert tools.calls == []


# ---------------------------------------------------------------------------
# EC2, EC3. The GUI's form
# ---------------------------------------------------------------------------

def test_the_form_refuses_copies_while_the_co_dock_box_is_clear():
    """EC2: the GUI is the fourth place; the error is the source rule's, shown on the form."""
    from ui.core.form import FormError

    state = _form(input_mode="rcsb", param_protein_id="6LU7", param_ligand_ids_text="ATP, ATP")

    with pytest.raises(FormError) as raised:
        _collect(state)

    assert raised.value.field == "Ligands" and "co-dock" in str(raised.value)


def test_the_form_docks_copies_once_the_co_dock_box_is_ticked():
    """EC2 and EC8: the same choice in the form gives `co_dock` true and the copies."""
    state = _form(
        input_mode="rcsb", param_protein_id="6LU7", param_ligand_ids_text="ATP, ATP",
        param_co_dock=True,
    )

    params = _collect(state)

    assert params["co_dock"] is True and params["ligand_ids"] == ["ATP", "ATP"]


def test_the_forms_co_dock_box_is_clear_by_default():
    """EC3: "`co_dock` defaults to false" in the form too."""
    from ui.core.form import collect_form_params
    from ui.core.state import GuiSession
    from ui.worker_cap import WorkerCap

    state = GuiSession(worker_cap=WorkerCap(10, "compose"))

    assert state.form_defaults.get("param_co_dock") is False
    assert state.form.get("param_co_dock") is False
    assert collect_form_params(state)["co_dock"] is False


def test_the_form_refuses_co_dock_with_a_ligand_folder():
    """EC3: ""`co_dock` true beside `ligand_folder` is refused ... in the GUI form" -- and the
    message is about co-docking a folder, not about ligand files."""
    from ui.core.form import FormError

    state = _form(input_mode="folder", param_protein_id="6LU7", param_co_dock=True)
    state.params["ligand_folder"] = "/data/ligs"

    with pytest.raises(FormError) as raised:
        _collect(state)

    assert raised.value.field == "Ligands"
    assert "folder" in str(raised.value) and "co-dock" in str(raised.value).lower()
    assert "ligand files" not in str(raised.value)


def test_a_loaded_session_restores_the_co_dock_box():
    """Design: "`co_dock`, boolean, default false, alongside `parallel`" -- a loaded Session's
    checkpoint moves the checkbox, as `parallel` does."""
    from ui.core.form import load_session_params

    state = _form(input_mode="rcsb")

    load_session_params(state, {"protein_id": "6LU7", "ligand_ids": ["ATP", "ATP"], "co_dock": True})

    assert state.form["param_co_dock"] is True
    load_session_params(state, {"protein_id": "6LU7", "ligand_ids": ["ATP"], "co_dock": False})
    assert state.form["param_co_dock"] is False


# ---------------------------------------------------------------------------
# EC8. Front-end parity (Q3)
# ---------------------------------------------------------------------------

def test_the_cli_and_the_gui_send_the_same_run_docking_request(monkeypatch, tmp_path):
    """EC8: "The same request through the chat/CLI path and the same choice in the GUI form
    produce the same `co_dock`, the same refusals and the same `run_docking` request"."""
    reply = workflow_reply(protein_id="6LU7", ligand_ids=["ATP", "ATP"], co_dock=True, **BOX)
    code, _client, _tools = cli(monkeypatch, tmp_path / "cli", asking("dock 6lu7 with two ATP"),
                                replies=[reply], answers=["n"])
    assert code == 0
    from_cli = saved_parameters(tmp_path / "cli")

    state = _form(
        input_mode="rcsb", param_protein_id="6LU7", param_ligand_ids_text="ATP, ATP",
        param_co_dock=True,
    )
    from_gui = _collect(state)

    assert from_gui["co_dock"] == from_cli["co_dock"] is True
    assert from_gui["ligand_ids"] == from_cli["ligand_ids"] == ["ATP", "ATP"]

    requests = []
    seeds = []
    for name, parameters in (("a", from_cli), ("b", from_gui)):
        _results, run_tools = run_workflow(tmp_path / name, {
            key: parameters[key]
            for key in ("protein_id", "ligand_ids", "co_dock", "center", "box_size")
            if key in parameters
        })
        request = dict(run_tools.only("run_docking"))
        # `seed` joins `output_dir` and `run_id` as a value of the run rather than of the
        # request: the orchestrator mints a fresh search seed per run, so no two runs of the
        # same command can carry the same one. Neither front end chooses it (it is not a
        # Parameter), so parity is about every other key -- and about a seed being sent.
        assert "seed" in request, request
        seeds.append(request.pop("seed"))
        for key in ("output_dir", "run_id"):
            request.pop(key, None)
        request["ligand_paths"] = [Path(p).name for p in request["ligand_paths"]]
        request["receptor_path"] = Path(request["receptor_path"]).name
        requests.append(request)

    assert requests[0] == requests[1]
    # One seed each, a positive integer (the binary's `--seed 0` means "choose one"); that the
    # minting itself is random and recorded is Stage 27's own promise, not this check's.
    assert len(seeds) == 2
    assert [type(seed) for seed in seeds] == [int, int], seeds
    assert all(seed > 0 for seed in seeds), seeds


@pytest.mark.parametrize("co_dock", [True, False])
def test_both_front_ends_agree_on_the_folder_refusal(co_dock, monkeypatch, tmp_path):
    """EC8: "the same refusals" -- a folder with co-dock is refused in both; without it,
    neither refuses. The folder lies under the CLI's output base, where a Ligand folder is
    allowed, so only the co-dock rule can refuse it; the GUI form is handed the same folder."""
    from ui.core.form import FormError

    out = tmp_path / "out"
    folder = out / "ligs"
    reply = workflow_reply(protein_id="6LU7", ligand_folder=str(folder), co_dock=co_dock, **BOX)
    folder.mkdir(parents=True)
    (folder / "benzene.sdf").write_text("benzene\n", encoding="utf-8")

    code, _client, _tools = cli(monkeypatch, out, asking("dock the folder"),
                                replies=[reply], answers=["y", "y"])

    state = _form(input_mode="folder", param_protein_id="6LU7", param_co_dock=co_dock)
    state.params["ligand_folder"] = str(folder)
    try:
        _collect(state)
        gui_refused = False
    except FormError:
        gui_refused = True

    assert gui_refused is co_dock
    assert (code == 1) is co_dock


# ---------------------------------------------------------------------------
# EC7. The Comparison warning in the CLI
# ---------------------------------------------------------------------------

def test_the_cli_comparison_warns_about_an_assembly_affinity(tmp_path, capsys):
    """EC7: "a Comparison that includes a job with assembly-scope affinities carries a warning
    line naming those jobs, in the GUI and in the CLI"."""
    import nlp_orchestrator as cli_module

    assembly = results_file(tmp_path / "job_two_atp", [assembly_entry()], job_name="two ATP")
    single = results_file(tmp_path / "job_one_atp", [ligand_entry("ATP")], job_name="one ATP")

    code = cli_module._run_compare_command([str(assembly), str(single)])

    out = capsys.readouterr().out
    assert code == 0
    warnings = [line for line in out.splitlines() if "co-docked" in line]
    assert len(warnings) == 1, out
    assert "two ATP" in warnings[0] and "not comparable" in warnings[0]


def test_the_cli_comparison_stays_quiet_for_per_ligand_jobs(tmp_path, capsys):
    """EC7: the warning is about assembly scope only -- two screening jobs are not warned
    about."""
    import nlp_orchestrator as cli_module

    first = results_file(tmp_path / "job_a", [ligand_entry("ATP"), ligand_entry("HEM", -7.1)])
    second = results_file(tmp_path / "job_b", [ligand_entry("ATP", -8.9)])

    code = cli_module._run_compare_command([str(first), str(second)])

    out = capsys.readouterr().out
    assert code == 0 and "co-docked" not in out


def test_the_dock_step_reads_a_co_docked_entry_as_copies_docked_together(tmp_path):
    """Design: `dock_entry_label` in `step_outcome.py`, re-exported by `results_view`, is the one
    place the copy wording lives, so both front ends say the same thing (EC7, EC8)."""
    from services.llm_orchestrator.step_outcome import dock_entry_label
    from ui.core.results_view import dock_entry_label as gui_label

    assert dock_entry_label(assembly_entry()) == "ATP ×2, co-docked"
    assert dock_entry_label(ligand_entry("HEM")) == "HEM"
    assert gui_label is dock_entry_label


def test_a_failed_co_dock_run_still_reads_as_one_problem(tmp_path):
    """EC1: "A failed co-dock call reports one `failed_ligands` entry keyed by the assembly
    id" -- the Step's notes name it once."""
    from services.llm_orchestrator.step_outcome import interpret_step

    dock = {
        "status": "failed", "co_dock": True, "total": 1, "successful": 0, "failed": 1,
        "errors": ["complex_2xATP: exit 1"],
        "failed_ligands": [{"ligand_id": "complex_2xATP", "error": "exit 1"}],
        "results": [],
    }

    outcome = interpret_step("dock", dock)

    assert len(outcome.notes) == 1 and "complex_2xATP" in json.dumps(list(outcome.notes))
