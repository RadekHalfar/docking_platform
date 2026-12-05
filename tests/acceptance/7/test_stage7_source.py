"""Stage 7, the source rule (R0-6): EC1, EC2 and EC3 at `ui/core`.

Hermetic: a plain `GuiSession`, recording bridges, a tmp `output_base`. Uploads go through
`ui.core.uploads` exactly as the GUI's upload handlers hand them over.

    python3 -m pytest tests/acceptance/7/test_stage7_source.py -p no:cacheprovider
"""

from __future__ import annotations

import pytest
from stage7_support import (
    Factory,
    fill_box,
    job_dirs,
    last_reply,
    new_state,
    rcsb_form,
    run_parameters,
    source_keys,
    summary_line,
    upload_file,
)

from services.llm_orchestrator.workflow_definition import WORKFLOW_STEPS
from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager
from ui.core import chat, form, run_control, sessions, uploads

pytestmark = pytest.mark.acceptance

MODE_LABELS = {"rcsb": "RCSB IDs", "local_files": "Local Files", "folder": "Batch Processing", "mixed": "Mixed"}


@pytest.fixture
def output_base(tmp_path):
    base = tmp_path / "out"
    base.mkdir()
    return base


@pytest.fixture
def upload_dir(tmp_path):
    return tmp_path / "uploads"


@pytest.fixture
def factory():
    return Factory()


def _upload_protein(state, upload_dir, name="receptor.pdb"):
    path = upload_file(upload_dir, name, "ATOM\n")
    uploads.apply_protein_upload(state, name, path)
    return str(path)


def _upload_ligands(state, upload_dir, *names, folder_mode=False):
    paths = [upload_file(upload_dir, n) for n in names]
    uploads.apply_ligand_uploads(state, paths, folder_mode=folder_mode)
    return [str(p) for p in paths]


# ---------------------------------------------------------------------------
# The table
# ---------------------------------------------------------------------------

def test_the_four_input_modes_and_their_source_keys():
    """EC1/EC2: `MODE_SOURCES` is the design's table, and Mixed is the fourth input mode."""
    from ui.core.form import MODE_SOURCES, SOURCE_KEYS
    from ui.core.state import DEFAULT_INPUT_MODE, INPUT_MODES

    assert INPUT_MODES == ("rcsb", "local_files", "folder", "mixed")
    assert DEFAULT_INPUT_MODE == "local_files"
    assert set(SOURCE_KEYS) == {"protein_id", "protein_file", "ligand_ids", "ligand_files", "ligand_folder"}
    assert {mode: set(keys) for mode, keys in MODE_SOURCES.items()} == {
        "rcsb": {"protein_id", "ligand_ids"},
        "local_files": {"protein_file", "ligand_files"},
        "folder": {"protein_id", "ligand_files", "ligand_folder"},
        "mixed": {"protein_id", "protein_file", "ligand_ids", "ligand_files"},
    }


@pytest.mark.parametrize(
    ("params", "mode"),
    [
        ({"protein_id": "6lu7", "ligand_ids": ["ATP"]}, "rcsb"),
        ({"protein_file": "/u/r.pdb", "ligand_files": ["/u/a.sdf"]}, "local_files"),
        ({"protein_id": "6lu7", "ligand_files": ["/u/a.sdf"]}, "folder"),
        ({"protein_id": "6lu7", "ligand_folder": "/data/ligs"}, "folder"),
        ({"protein_file": "/u/r.pdb", "ligand_ids": ["ATP"]}, "mixed"),
        ({"protein_file": "/u/r.pdb", "ligand_ids": ["ATP"], "ligand_files": ["/u/a.sdf"]}, "mixed"),
        ({"protein_id": "6lu7", "ligand_ids": ["ATP"], "ligand_files": ["/u/a.sdf"]}, "mixed"),
        ({"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0], "ph": 7.4}, "rcsb"),
        # A Protein ID together with a protein file is a conflict in every mode.
        ({"protein_id": "6lu7", "protein_file": "/u/r.pdb", "ligand_ids": ["ATP"]}, None),
        # A ligand folder together with ligand files: Batch Processing's conflict, and no other mode has a folder.
        ({"protein_id": "6lu7", "ligand_folder": "/data/ligs", "ligand_files": ["/u/a.sdf"]}, None),
        ({"protein_file": "/u/r.pdb", "ligand_folder": "/data/ligs"}, None),
    ],
)
def test_mode_for_source_is_the_first_mode_that_covers_the_source(params, mode):
    """EC3/EC10: `mode_for_source` returns the first mode, in table order, whose keys cover every
    set source key with no conflict, or None."""
    from ui.core.form import mode_for_source

    assert mode_for_source(params) == mode


# ---------------------------------------------------------------------------
# EC1: switching the mode switches the source
# ---------------------------------------------------------------------------

def test_after_a_protein_upload_rcsb_ids_runs_6lu7_and_local_files_runs_the_upload_again(
    output_base, upload_dir, factory
):
    """EC1: "After a protein upload, switching to RCSB IDs and entering 6LU7 runs with `protein_id`
    6LU7 and no `protein_file`. Switching back to Local Files runs with the upload again, without a
    new upload." The first checkpoint holds the same source as the run (real-data example, step 4)."""
    state = new_state()
    protein_path = _upload_protein(state, upload_dir)
    ligand_paths = _upload_ligands(state, upload_dir, "a.sdf")

    rcsb_form(state, protein="6LU7", ligands="ATP")
    outcome = run_control.run_docking(state, output_base, factory)

    assert outcome.error is None, outcome
    params = run_parameters(factory.started[-1])
    assert params["protein_id"] == "6LU7"
    assert params["ligand_ids"] == ["ATP"]
    assert source_keys(params) == {"protein_id", "ligand_ids"}
    checkpoint = WorkflowStateManager(output_base / state.job_id).load_latest_parameters()
    assert checkpoint["protein_id"] == "6LU7"
    assert source_keys(checkpoint) == {"protein_id", "ligand_ids"}

    form.start_new_session(state)  # keeps the form and the uploads
    state.form["input_mode"] = "local_files"
    outcome = run_control.run_docking(state, output_base, factory)

    assert outcome.error is None, outcome
    params = run_parameters(factory.started[-1])
    assert params["protein_file"] == protein_path
    assert params["ligand_files"] == ligand_paths
    assert source_keys(params) == {"protein_file", "ligand_files"}


def test_a_redock_plan_carries_only_the_new_modes_source(output_base, upload_dir, factory):
    """EC1: the Parameters "a redock plan … uses carry only the source keys the input mode uses"."""
    state = new_state()
    _upload_protein(state, upload_dir)
    _upload_ligands(state, upload_dir, "a.sdf")
    fill_box(state)
    assert run_control.run_docking(state, output_base, factory).error is None
    assert state.interactive_session.has_active_job()

    state.form.update(input_mode="rcsb", param_protein_id="6LU7", param_ligand_ids_text="ATP")
    outcome = run_control.run_docking(state, output_base, factory)

    assert outcome.error is None, outcome
    staged = state.pending_rerun
    assert staged is not None
    assert staged["params"]["protein_id"] == "6LU7"
    assert source_keys(staged["params"]) == {"protein_id", "ligand_ids"}


def test_save_session_writes_only_the_new_modes_source(output_base, upload_dir, factory):
    """EC1: the Parameters "Save Session uses carry only the source keys the input mode uses"."""
    state = new_state()
    _upload_protein(state, upload_dir)
    _upload_ligands(state, upload_dir, "a.sdf")
    fill_box(state)
    assert run_control.run_docking(state, output_base, factory).error is None
    state_manager = state.interactive_session.state_manager

    state.form.update(input_mode="rcsb", param_protein_id="6LU7", param_ligand_ids_text="ATP")
    outcome = run_control.save_session(state)

    assert outcome.error is None, outcome
    draft = state_manager.load_draft_parameters()
    assert draft is not None
    assert draft["protein_id"] == "6LU7"
    assert source_keys(draft) == {"protein_id", "ligand_ids"}


def test_the_summary_shows_the_source_the_run_would_use(upload_dir):
    """EC1: "The summary's Protein and Ligands lines come from the same keys" as the run."""
    state = new_state()
    _upload_protein(state, upload_dir)
    _upload_ligands(state, upload_dir, "a.sdf")

    summary = form.params_summary(state)  # Local Files, the default mode
    assert summary_line(summary, "Protein") == "receptor.pdb"
    assert summary_line(summary, "Ligands") == "a.sdf"

    state.form.update(input_mode="rcsb", param_protein_id="6LU7", param_ligand_ids_text="ATP")
    summary = form.params_summary(state)
    assert summary_line(summary, "Protein") == "6LU7"
    assert summary_line(summary, "Ligands") == "ATP"


def test_the_summary_shows_a_ligand_folder():
    """EC1: "… and a ligand folder appears there"."""
    state = new_state()
    state.form.update(input_mode="folder", param_protein_id="6lu7")
    state.params["ligand_folder"] = "/data/ligs_batch7"

    summary = form.params_summary(state)

    assert summary is not None
    assert summary_line(summary, "Protein") == "6lu7"
    assert "ligs_batch7" in summary_line(summary, "Ligands")


# ---------------------------------------------------------------------------
# EC2: Mixed
# ---------------------------------------------------------------------------

def test_mixed_runs_an_uploaded_protein_with_ligand_ids_and_uploaded_ligands(output_base, upload_dir, factory):
    """EC2: "An uploaded protein with ligand IDs and uploaded ligands runs with `protein_file`,
    `ligand_ids` and `ligand_files`" (real-data example, step 5)."""
    state = new_state()
    state.form["input_mode"] = "mixed"
    protein_path = _upload_protein(state, upload_dir)
    ligand_paths = _upload_ligands(state, upload_dir, "a.sdf")
    state.form["param_ligand_ids_text"] = "ATP"
    fill_box(state)

    summary = form.params_summary(state)
    assert summary_line(summary, "Protein") == "receptor.pdb"
    assert "ATP" in summary_line(summary, "Ligands")

    outcome = run_control.run_docking(state, output_base, factory)

    assert outcome.error is None, outcome
    params = run_parameters(factory.started[-1])
    assert params["protein_file"] == protein_path
    assert params["ligand_ids"] == ["ATP"]
    assert params["ligand_files"] == ligand_paths
    assert source_keys(params) == {"protein_file", "ligand_ids", "ligand_files"}


def test_a_protein_upload_in_mixed_clears_the_protein_id_field(upload_dir):
    """EC2 (design, upload rule): in Mixed a protein upload clears the Protein ID field, so the
    upload alone is the protein."""
    state = new_state()
    state.form.update(input_mode="mixed", param_protein_id="6LU7")

    _upload_protein(state, upload_dir)

    assert state.form["param_protein_id"] == ""
    assert form.run_source(state)["protein_file"]
    assert "protein_id" not in form.run_source(state)


def test_mixed_refuses_a_protein_id_together_with_a_protein_upload(output_base, upload_dir, factory):
    """EC2: "A Protein ID together with a protein upload is refused with an error naming the
    protein, and no run starts"."""
    from ui.core.form import FormError

    state = new_state()
    state.form["input_mode"] = "mixed"
    _upload_protein(state, upload_dir)
    state.form.update(param_protein_id="6LU7", param_ligand_ids_text="ATP")
    fill_box(state)

    with pytest.raises(FormError) as raised:
        form.run_source(state)
    assert raised.value.field == "Protein"

    outcome = run_control.run_docking(state, output_base, factory)

    assert outcome.error and "Protein" in outcome.error
    assert factory.made == []
    assert job_dirs(output_base) == []
    # The summary does not pick one of the two as if it were the source.
    summary = form.params_summary(state)
    assert summary_line(summary, "Protein") not in ("6LU7", "receptor.pdb")


# ---------------------------------------------------------------------------
# EC3: a chat message that names a source; a Load
# ---------------------------------------------------------------------------

def _chat(state, **named_params):
    parsed = {"services": list(WORKFLOW_STEPS), "parameters": dict(named_params)}
    chat.apply_parsed_message(state, parsed, set(named_params))


def test_a_named_protein_id_replaces_the_upload_and_switches_the_mode(upload_dir):
    """EC3: "A named `protein_id` replaces a protein upload", the mode becomes
    `mode_for_source(...)` and the reply says so."""
    state = new_state()  # Local Files
    _upload_protein(state, upload_dir)

    _chat(state, protein_id="6LU7")

    assert "protein_file" not in state.params
    assert state.form["input_mode"] == "rcsb"
    assert MODE_LABELS["rcsb"] in last_reply(state)
    assert form.run_source(state) == {"protein_id": "6LU7"}


def test_a_named_protein_id_with_uploaded_ligands_switches_to_batch_processing(upload_dir):
    """EC3: the new mode is `mode_for_source` of the keys still in use plus the named ones: the
    uploaded ligands stay, so Protein ID + ligand files is Batch Processing."""
    state = new_state()
    _upload_protein(state, upload_dir)
    ligand_paths = _upload_ligands(state, upload_dir, "a.sdf")

    _chat(state, protein_id="6LU7")

    assert "protein_file" not in state.params
    assert state.form["input_mode"] == "folder"
    assert MODE_LABELS["folder"] in last_reply(state)
    assert form.run_source(state) == {"protein_id": "6LU7", "ligand_files": ligand_paths}


def test_a_named_ligand_folder_replaces_uploaded_ligand_files(tmp_path, upload_dir):
    """EC3: "a named `ligand_folder` replaces uploaded ligand files"; Batch Processing uses a
    folder, so the mode stays."""
    folder = tmp_path / "ligs"
    folder.mkdir()
    state = new_state()
    state.form.update(input_mode="folder", param_protein_id="6lu7")
    _upload_ligands(state, upload_dir, "a.sdf", folder_mode=True)

    _chat(state, ligand_folder=str(folder))

    assert "ligand_files" not in state.params
    assert state.form["input_mode"] == "folder"
    assert form.run_source(state) == {"protein_id": "6lu7", "ligand_folder": str(folder)}


def test_named_ligand_ids_replace_a_ligand_folder_and_switch_the_mode(tmp_path):
    """EC3: "named `ligand_ids` replace a ligand folder", and the mode follows."""
    folder = tmp_path / "ligs"
    folder.mkdir()
    state = new_state()
    state.form.update(input_mode="folder", param_protein_id="6lu7", param_ligand_folder_path=str(folder))
    state.params["ligand_folder"] = str(folder)

    _chat(state, ligand_ids=["ATP"])

    assert "ligand_folder" not in state.params
    assert state.form["input_mode"] == "rcsb"
    assert MODE_LABELS["rcsb"] in last_reply(state)
    assert form.run_source(state) == {"protein_id": "6lu7", "ligand_ids": ["ATP"]}


def test_a_named_source_the_mode_uses_does_not_switch_it():
    """EC3: only a source the current mode does not use switches the mode; otherwise no line."""
    state = new_state()
    state.form["input_mode"] = "rcsb"

    assert form.follow_named_source(state, {"protein_id"}) is None
    assert state.form["input_mode"] == "rcsb"


@pytest.mark.parametrize(
    ("source", "mode"),
    [
        ({"protein_id": "6lu7", "ligand_ids": ["ATP"]}, "rcsb"),
        ({"protein_file": "/u/r.pdb", "ligand_files": ["/u/a.sdf"]}, "local_files"),
        ({"protein_file": "/u/r.pdb", "ligand_ids": ["ATP"]}, "mixed"),
    ],
)
def test_a_load_sets_the_mode_from_the_loaded_parameters(tmp_path, source, mode):
    """EC3: "A Load sets the mode from the loaded Parameters"."""
    job_id = "job_20261205_000001_load01"
    state_manager = WorkflowStateManager(tmp_path / job_id)
    state_manager.save_parameters_checkpoint(
        {**source, "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}, source="initial_parse"
    )
    state = new_state()
    state.form["input_mode"] = "folder"

    loaded = sessions.resume_session(state, {"job_id": job_id, "job_dir": str(tmp_path / job_id)}, tmp_path)

    assert state.form["input_mode"] == mode
    assert state.job_id == job_id
    assert loaded is True
