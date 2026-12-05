"""What `ui/core` form and uploads do today, pinned for Stage 7 (EC13).

Left out on purpose (the stage changes them): which source keys a run carries when the input mode
and the uploads disagree (R0-6), cleared or unparsable form fields (R0-7, R0-70), `max_workers`
with an empty field, the summary's source lines when the mode and the Parameters disagree, and
anything about the Mixed mode. Every case here has a form and Parameters that agree, as they did
before the stage.

    python3 -m pytest tests/characterization/7 -p no:cacheprovider
"""

from __future__ import annotations

from pathlib import Path

import pytest

from common.docking_algorithm import DEFAULT_DOCKING_ALGORITHM
from services.llm_orchestrator.interactive_session import InteractiveSession
from ui.core import form, uploads
from ui.core.form import BOX_FORM_KEYS
from ui.core.state import GREETING_MESSAGE, GuiSession
from ui.worker_cap import WorkerCap, default_worker_count, max_workers_for

CAP = WorkerCap(10, "compose")


@pytest.fixture
def state():
    return GuiSession(worker_cap=CAP)


def _rcsb(state, protein="6lu7", ligands="ATP, HEM", box=("1", "2", "3", "20", "20", "20")):
    state.form.update(input_mode="rcsb", param_protein_id=protein, param_ligand_ids_text=ligands)
    state.form.update(zip(BOX_FORM_KEYS, box, strict=True))


def _file(folder: Path, name: str) -> Path:
    path = folder / f"upload_{name}" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("X\n")
    return path


# ---------------------------------------------------------------------------
# The form's defaults and the run Parameters
# ---------------------------------------------------------------------------

def test_a_new_gui_session_starts_local_files_with_the_default_form(state):
    assert state.form["input_mode"] == "local_files"
    assert state.form["param_ph"] == "7.4" and state.form["param_exhaustiveness"] == "8"
    assert state.form["param_cpu"] == 1 and state.form["param_parallel"] is False
    assert state.form["param_max_workers"] == default_worker_count(CAP)
    assert state.form["param_docking_algorithm"] == DEFAULT_DOCKING_ALGORITHM
    assert all(state.form[k] == "" for k in BOX_FORM_KEYS)
    assert state.params == {} and state.messages == [GREETING_MESSAGE]


def test_a_full_rcsb_form_runs_with_these_parameters(state):
    _rcsb(state)

    params = form.sync_form_into_params(state)

    assert params == {
        "protein_id": "6lu7",
        "ligand_ids": ["ATP", "HEM"],
        "center": [1.0, 2.0, 3.0],
        "box_size": [20.0, 20.0, 20.0],
        "ph": 7.4,
        "exhaustiveness": 8,
        "docking_algorithm": DEFAULT_DOCKING_ALGORITHM,
        "cpu": 1,
        "parallel": False,
        "max_workers": default_worker_count(CAP),
    }


def test_the_run_parameters_keep_values_the_form_does_not_show(state):
    _rcsb(state)
    state.params.update(num_modes=5, energy_range=4)

    params = form.sync_form_into_params(state)

    assert params["num_modes"] == 5 and params["energy_range"] == 4


def test_a_local_files_form_runs_the_uploads(state, tmp_path):
    protein = _file(tmp_path, "receptor.pdb")
    ligand = _file(tmp_path, "a.sdf")
    state.form.update(zip(BOX_FORM_KEYS, ("1", "2", "3", "20", "20", "20"), strict=True))
    uploads.apply_protein_upload(state, "receptor.pdb", protein)
    uploads.apply_ligand_uploads(state, [ligand])

    params = form.sync_form_into_params(state)

    assert params["protein_file"] == str(protein)
    assert params["ligand_files"] == [str(ligand)]
    assert "protein_id" not in params and "ligand_ids" not in params
    assert params["center"] == [1.0, 2.0, 3.0]


def test_the_form_values_are_read_with_their_types(state):
    _rcsb(state, box=("1.5", "-2", "3e1", "10", "12.5", "14"))
    state.form.update(param_ph="6.8", param_exhaustiveness="16", param_parallel=True, param_max_workers=3)

    params = form.sync_form_into_params(state)

    assert params["center"] == [1.5, -2.0, 30.0] and params["box_size"] == [10.0, 12.5, 14.0]
    assert params["ph"] == 6.8 and params["exhaustiveness"] == 16
    assert params["parallel"] is True and params["max_workers"] == 3


@pytest.mark.parametrize(("algorithm", "cpu", "expected"), [("vina", 4, 4), ("moldina", 4, 1), ("vina", "x", 1)])
def test_effective_cpu_is_one_for_pso(state, algorithm, cpu, expected):
    state.form.update(param_docking_algorithm=algorithm, param_cpu=cpu)

    assert form.effective_cpu(state) == expected


def test_max_workers_clamps_a_field_above_the_bound(state):
    state.form.update(param_docking_algorithm="vina", param_cpu=4, param_max_workers=99)

    bound = form.max_workers(state)

    assert bound == max_workers_for(CAP, 4)
    assert state.form["param_max_workers"] == bound


def test_switching_the_algorithm_resets_the_workers_to_its_default(state):
    state.form["param_max_workers"] = 1

    form.set_docking_algorithm(state, "vina")

    assert state.form["param_docking_algorithm"] == "vina"
    assert state.form["param_max_workers"] == default_worker_count(CAP, "vina", 1)


def test_read_box_fields_needs_all_three_numbers(state):
    state.form.update(zip(BOX_FORM_KEYS, ("1", "2", "3", "20", "", "20"), strict=True))

    assert form.read_box_fields(state) == ([1.0, 2.0, 3.0], None)


# ---------------------------------------------------------------------------
# Chat-parsed and loaded Parameters into the form
# ---------------------------------------------------------------------------

def test_apply_parsed_params_writes_the_params_and_the_form(state):
    form.apply_parsed_params(state, {
        "protein_id": "6lu7", "ligand_ids": ["ATP", "HEM"], "center": [1.0, 2.0, 3.0],
        "box_size": [20, 21, 22], "ph": 7.0, "exhaustiveness": 16, "cpu": 2, "num_modes": None,
    })

    assert state.params == {
        "protein_id": "6lu7", "ligand_ids": ["ATP", "HEM"], "center": [1.0, 2.0, 3.0],
        "box_size": [20, 21, 22], "ph": 7.0, "exhaustiveness": 16, "cpu": 2,
    }
    assert state.form["param_protein_id"] == "6lu7"
    assert state.form["param_ligand_ids_text"] == "ATP, HEM"
    assert [state.form[k] for k in BOX_FORM_KEYS] == ["1.0", "2.0", "3.0", "20", "21", "22"]
    assert state.form["param_ph"] == "7.0" and state.form["param_exhaustiveness"] == "16"
    assert state.form["param_cpu"] == 2


def test_a_loaded_ligand_folder_fills_its_field(state):
    form.apply_parsed_params(state, {"ligand_folder": "/data/ligs"})

    assert state.params["ligand_folder"] == "/data/ligs"
    assert state.form["param_ligand_folder_path"] == "/data/ligs"


def test_load_session_params_resets_the_form_but_the_session_name(state):
    state.form.update(param_job_name="next run", param_protein_id="old", param_center_x="9", param_ph="5")
    state.params = {"protein_file": "/u/old.pdb"}

    form.load_session_params(state, {"protein_id": "6lu7", "ligand_ids": ["ATP"], "parallel": True, "max_workers": 99})

    assert state.params == {"protein_id": "6lu7", "ligand_ids": ["ATP"], "parallel": True, "max_workers": 99}
    assert state.form["param_job_name"] == "next run"
    assert state.form["param_protein_id"] == "6lu7" and state.form["param_center_x"] == ""
    assert state.form["param_ph"] == "7.4"
    assert state.form["param_parallel"] is True
    assert state.form["param_max_workers"] == max_workers_for(CAP, form.effective_cpu(state))


def test_committing_the_id_fields_confirms_once(state):
    state.form.update(param_protein_id=" 6lu7 ", param_ligand_ids_text="ATP, HEM,")

    form.commit_protein_id(state)
    form.commit_protein_id(state)
    form.commit_ligand_ids(state)
    form.commit_ligand_ids(state)

    assert state.params == {"protein_id": "6lu7", "ligand_ids": ["ATP", "HEM"]}
    assert [m["content"] for m in state.messages[1:]] == [
        "Updated protein ID: **6lu7**", "Updated ligands: **ATP, HEM**",
    ]


# ---------------------------------------------------------------------------
# The summary
# ---------------------------------------------------------------------------

def test_the_summary_is_none_with_nothing_to_show(state):
    assert form.params_summary(state) is None


def test_the_summary_of_an_rcsb_form(state):
    _rcsb(state, box=("1", "", "", "", "", ""))
    state.params.update(protein_id="6lu7", ligand_ids=["ATP", "HEM"])

    assert form.params_summary(state) == (
        "**Protein:** 6lu7  \n"
        "**Ligands:** ATP, HEM  \n"
        "**Center:** 1 / — / —  \n"
        "**Box:** — / — / —  \n"
        "**Algorithm:** Moldina (PSO)"
    )


def test_the_summary_of_uploads_shows_the_file_names(state, tmp_path):
    uploads.apply_protein_upload(state, "receptor.pdb", _file(tmp_path, "receptor.pdb"))
    uploads.apply_ligand_uploads(state, [_file(tmp_path, "a.sdf"), _file(tmp_path, "b.mol2")])
    state.form["param_docking_algorithm"] = "vina"

    assert form.params_summary(state) == (
        "**Protein:** receptor.pdb  \n"
        "**Ligands:** a.sdf, b.mol2  \n"
        "**Center:** — / — / —  \n"
        "**Box:** — / — / —  \n"
        "**Algorithm:** Vina (Monte Carlo)"
    )


# ---------------------------------------------------------------------------
# New Session and Reset
# ---------------------------------------------------------------------------

def test_new_session_detaches_and_keeps_the_form_and_the_parameters(state):
    _rcsb(state)
    state.params.update(protein_id="6lu7")
    state.job_id = state.viewed_job_id = "job_x"
    state.job_name, state.job_done, state.run_log = "n", True, ["line"]
    state.pending_rerun = {"job_id": "job_x"}
    state.box_picker_receptor_pdb = "/r.pdb"
    state.messages.append({"role": "user", "content": "hi"})
    form_before, params_before = dict(state.form), dict(state.params)

    form.start_new_session(state)

    assert state.job_id is None and state.viewed_job_id is None and state.job_name == ""
    assert state.bridge is None and state.run_log == [] and state.pending_rerun is None
    assert state.job_done is False and state.box_picker_receptor_pdb is None
    assert isinstance(state.interactive_session, InteractiveSession)
    assert not state.interactive_session.has_active_job()
    assert state.messages == [GREETING_MESSAGE]
    assert state.form == form_before and state.params == params_before


def test_reset_restores_a_fresh_session_but_the_llm_settings(state):
    _rcsb(state)
    state.params.update(protein_id="6lu7")
    state.settings = {"provider": "ollama"}
    client = object()
    state.llm_client = client

    form.reset_session(state)

    assert state.params == {} and state.form == GuiSession(worker_cap=CAP).form
    assert state.settings == {"provider": "ollama"} and state.llm_client is client


# ---------------------------------------------------------------------------
# Uploads
# ---------------------------------------------------------------------------

def test_save_upload_strips_directories_into_a_folder_of_its_own(tmp_path):
    first = uploads.save_upload("../../etc/receptor.pdb", b"ATOM\n", tmp_path / "uploads")
    second = uploads.save_upload("receptor.pdb", b"ATOM 2\n", tmp_path / "uploads")

    assert first.name == second.name == "receptor.pdb"
    assert first.parent != second.parent
    assert first.parent.parent == second.parent.parent == tmp_path / "uploads"
    assert first.read_bytes() == b"ATOM\n" and second.read_bytes() == b"ATOM 2\n"


@pytest.mark.parametrize("name", ["", ".", ".."])
def test_save_upload_refuses_an_unusable_name(tmp_path, name):
    with pytest.raises(ValueError, match="Unusable uploaded filename"):
        uploads.save_upload(name, b"x", tmp_path / "uploads")


def test_a_protein_upload_replaces_the_protein_id_parameter(state, tmp_path):
    state.params["protein_id"] = "6lu7"
    path = _file(tmp_path, "receptor.pdb")

    uploads.apply_protein_upload(state, "receptor.pdb", path)

    assert state.params == {"protein_file": str(path)}
    assert state.messages[-1]["content"] == "Local protein file set: **receptor.pdb**"
    uploads.clear_protein_upload(state)
    assert state.params == {}


def test_ligand_drops_add_up_and_a_same_name_drop_replaces(state, tmp_path):
    state.params["ligand_ids"] = ["ATP"]
    a1, b = _file(tmp_path / "1", "a.sdf"), _file(tmp_path / "1", "b.mol2")
    a2 = _file(tmp_path / "2", "a.sdf")

    uploads.apply_ligand_uploads(state, [a1, b])
    assert state.messages[-1]["content"] == "2 local ligand file(s) set: **a.sdf, b.mol2**"
    uploads.apply_ligand_uploads(state, [a2])

    assert state.params == {"ligand_files": [str(b), str(a2)]}
    assert state.messages[-1]["content"] == "2 local ligand file(s) set: **b.mol2, a.sdf** (replaced the earlier a.sdf)"
    uploads.clear_ligand_uploads(state)
    assert state.params == {}


@pytest.mark.parametrize(("folder_mode", "folder_kept"), [(True, False), (False, True)])
def test_a_batch_processing_drop_replaces_a_ligand_folder(state, tmp_path, folder_mode, folder_kept):
    state.params["ligand_folder"] = "/data/ligs"

    uploads.apply_ligand_uploads(state, [_file(tmp_path, "a.sdf")], folder_mode=folder_mode)

    assert ("ligand_folder" in state.params) is folder_kept

