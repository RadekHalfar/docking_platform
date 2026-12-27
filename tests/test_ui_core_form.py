"""ui.core.form: the source rule, the field checks and the summary.

Pure state functions on a plain GuiSession; no files except where an upload path is needed.
"""
from __future__ import annotations

import pytest

from ui.core import form
from ui.core.form import FormError
from ui.core.state import GuiSession
from ui.worker_cap import WorkerCap


@pytest.fixture
def state():
    return GuiSession(worker_cap=WorkerCap(10, "compose"))


def _fill_box(state, values=("1", "2", "3", "20", "20", "20")):
    state.form.update(zip(form.BOX_FORM_KEYS, values, strict=True))


def _summary_line(summary: str, label: str) -> str:
    line = next(line for line in summary.splitlines() if line.startswith(f"**{label}:**"))
    return line[len(f"**{label}:**"):].strip()


# ---------------------------------------------------------------------------
# Field checks: the exact messages
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("key", "value", "message"), [
    ("param_center_y", "", "Center Y: empty while the other fields of its group are set."),
    ("param_box_x", "1,5", "Box X: '1,5' is not a number."),
    ("param_ph", "", "pH: enter a value."),
    ("param_ph", None, "pH: enter a value."),
    ("param_ph", "neutral", "pH: 'neutral' is not a number."),
    ("param_exhaustiveness", "8.5", "Exhaustiveness: '8.5' is not a whole number."),
    # A non-finite value is written into the Revision and the saved bundle as
    # JSON no other reader accepts (`{"ph": NaN}`).
    ("param_ph", "nan", "pH: 'nan' is not a number."),
    ("param_ph", "inf", "pH: 'inf' is not a number."),
    ("param_ph", "-Infinity", "pH: '-Infinity' is not a number."),
    ("param_box_x", "nan", "Box X: 'nan' is not a number."),
    ("param_center_x", "inf", "Center X: 'inf' is not a number."),
])
def test_a_bad_field_names_itself_and_the_problem(state, key, value, message):
    _fill_box(state)
    state.form[key] = value

    with pytest.raises(FormError) as raised:
        form.collect_form_params(state)

    assert str(raised.value) == message


def test_form_ph_reads_the_field_as_a_number(state):
    state.form["param_ph"] = " 6.5 "
    assert form.form_ph(state) == 6.5
    for value in ("", None, "acid"):
        state.form["param_ph"] = value
        assert form.form_ph(state) is None


# ---------------------------------------------------------------------------
# run_source and mode_for_source
# ---------------------------------------------------------------------------

def test_an_unset_input_mode_reads_as_local_files(state, tmp_path):
    state.form["input_mode"] = ""
    state.form["param_protein_id"] = "6lu7"
    state.params.update(protein_file="/u/r.pdb", ligand_files=["/u/a.sdf"])

    assert form.run_source(state) == {"protein_file": "/u/r.pdb", "ligand_files": ["/u/a.sdf"]}


def test_batch_refuses_a_ligand_folder_beside_ligand_files(state):
    state.form.update(input_mode="folder", param_protein_id="6lu7")
    state.params.update(ligand_folder="/data/ligs", ligand_files=["/u/a.sdf"])

    with pytest.raises(FormError) as raised:
        form.run_source(state)

    assert raised.value.field == "Ligands"
    assert str(raised.value) == "Ligands: both a ligand folder and ligand files are set — clear one."
    assert _summary_line(form.params_summary(state), "Ligands") == (
        "⚠️ both a ligand folder and ligand files — clear one"
    )


def test_mixed_refuses_a_protein_id_beside_an_upload_and_says_so(state):
    state.form.update(input_mode="mixed", param_protein_id="6lu7")
    state.params["protein_file"] = "/u/r.pdb"

    with pytest.raises(FormError) as raised:
        form.run_source(state)

    assert str(raised.value) == "Protein: both a Protein ID and a protein upload are set — clear one."
    assert _summary_line(form.params_summary(state), "Protein") == (
        "⚠️ both a Protein ID and a protein upload — clear one"
    )


def test_a_ligand_given_twice_is_refused_but_still_shown(state):
    state.form.update(input_mode="rcsb", param_protein_id="6lu7", param_ligand_ids_text="ATP, atp")

    with pytest.raises(FormError) as raised:
        form.run_source(state)

    assert str(raised.value) == "Ligands: ATP is given more than once; switch co-dock on to dock copies together, or give it once."
    summary = form.params_summary(state)
    assert _summary_line(summary, "Protein") == "6lu7"
    assert _summary_line(summary, "Ligands") == "⚠️ ATP is given more than once; switch co-dock on to dock copies together, or give it once."
    assert form.mode_for_source({"protein_id": "6lu7", "ligand_ids": ["ATP", "ATP"]}) == "rcsb"


def test_a_repeated_ligand_id_is_shown_as_text_in_the_warning(state):
    """The refusal names the IDs, which an LLM may have extracted: the summary
    is markdown, so a link or an image in one must reach the page as text."""
    hostile = "[click](http://e.t)"
    state.form.update(
        input_mode="rcsb", param_protein_id="6lu7",
        param_ligand_ids_text=f"{hostile}, {hostile}",
    )

    line = _summary_line(form.params_summary(state), "Ligands")

    assert r"\[click\]" in line  # the brackets are escaped, so markdown draws no link
    assert "click" in line


def test_a_protein_id_with_a_protein_file_alone_fits_no_mode():
    assert form.mode_for_source({"protein_id": "6lu7", "protein_file": "/u/r.pdb"}) is None


def test_the_summary_shows_dashes_for_a_missing_source(state):
    state.form["input_mode"] = "rcsb"
    _fill_box(state)

    summary = form.params_summary(state)

    assert _summary_line(summary, "Protein") == "—"
    assert _summary_line(summary, "Ligands") == "—"


# ---------------------------------------------------------------------------
# sync_form_into_params
# ---------------------------------------------------------------------------

def test_sync_keeps_the_id_fields_in_the_params(state):
    state.form.update(input_mode="rcsb", param_protein_id="6LU7", param_ligand_ids_text="ATP, HEM")
    _fill_box(state)

    form.sync_form_into_params(state)

    assert state.params["protein_id"] == "6LU7"
    assert state.params["ligand_ids"] == ["ATP", "HEM"]


def test_a_clear_co_dock_box_leaves_co_dock_out_of_the_run(state):
    state.params["co_dock"] = True
    state.form.update(input_mode="rcsb", param_protein_id="6LU7", param_ligand_ids_text="ATP")
    _fill_box(state)

    params = form.sync_form_into_params(state)

    assert "co_dock" not in params and "co_dock" not in state.params


def test_a_ticked_co_dock_box_runs_the_copies_together(state):
    state.form.update(input_mode="rcsb", param_protein_id="6LU7", param_ligand_ids_text="ATP, ATP",
                      param_co_dock=True)
    _fill_box(state)

    assert form.sync_form_into_params(state)["co_dock"] is True


# ---------------------------------------------------------------------------
# follow_named_source
# ---------------------------------------------------------------------------

def test_nothing_named_changes_nothing(state):
    state.params.update(protein_file="/u/r.pdb", ligand_folder="/data/ligs")
    state.form["param_protein_id"] = "6lu7"

    assert form.follow_named_source(state, set()) is None
    assert state.params == {"protein_file": "/u/r.pdb", "ligand_folder": "/data/ligs"}
    assert state.form["input_mode"] == "local_files"


def test_an_unset_input_mode_reads_as_local_files_for_a_named_source(state):
    state.form.update(input_mode="", param_protein_id="6LU7")
    state.params["protein_file"] = "/u/r.pdb"

    line = form.follow_named_source(state, {"protein_id"})

    assert "protein_file" not in state.params
    assert state.form["input_mode"] == "rcsb"
    assert line == "Switched the input to **RCSB IDs** to use what you named."


def test_a_named_source_no_mode_can_join_leaves_the_mode(state):
    # Mixed with an uploaded protein; a named ligand folder replaces the ligand
    # files, but no mode shows a protein file with a folder.
    state.form["input_mode"] = "mixed"
    state.params.update(protein_file="/u/r.pdb", ligand_files=["/u/a.sdf"], ligand_folder="/data/ligs")

    assert form.follow_named_source(state, {"ligand_folder"}) is None
    assert state.form["input_mode"] == "mixed"
    assert "ligand_files" not in state.params


def test_a_named_ligand_folder_replaces_the_ligand_ids(state):
    state.form.update(input_mode="rcsb", param_protein_id="6LU7", param_ligand_ids_text="ATP")
    state.params.update(ligand_ids=["ATP"], ligand_folder="/data/ligs")

    form.follow_named_source(state, {"ligand_folder"})

    assert form.run_source(state) == {"protein_id": "6LU7", "ligand_folder": "/data/ligs"}
    assert state.form["param_ligand_ids_text"] == "" and "ligand_ids" not in state.params


def test_a_named_protein_file_replaces_the_protein_id(state):
    state.form.update(input_mode="mixed", param_protein_id="6LU7")
    state.params.update(protein_id="6LU7", protein_file="/u/r.pdb")

    form.follow_named_source(state, {"protein_file"})

    assert form.run_source(state) == {"protein_file": "/u/r.pdb"}


def test_mixed_keeps_its_mode_for_a_protein_id_it_shows(state):
    # Mixed shows a Protein ID: naming one switches nothing, even though RCSB
    # IDs alone would also fit.
    state.form.update(input_mode="mixed", param_protein_id="6LU7")

    assert form.follow_named_source(state, {"protein_id"}) is None
    assert state.form["input_mode"] == "mixed"


def test_an_unset_input_mode_keeps_the_uploaded_ligands_in_play(state):
    state.form.update(input_mode="", param_protein_id="6LU7")
    state.params.update(protein_file="/u/r.pdb", ligand_files=["/u/a.sdf"])

    form.follow_named_source(state, {"protein_id"})

    assert state.form["input_mode"] == "folder"


def test_a_named_source_with_nothing_to_replace(state):
    state.params["protein_file"] = "/u/r.pdb"

    assert form.follow_named_source(state, {"protein_file"}) is None
    assert state.params == {"protein_file": "/u/r.pdb"}


def test_an_unknown_input_mode_uses_no_source(state):
    state.form.update(input_mode="bogus", param_protein_id="6lu7")

    assert form.run_source(state) == {}


def test_a_chat_reply_that_asks_to_co_dock_ticks_the_box(state):
    form.apply_parsed_params(state, {"ligand_ids": ["ATP", "ATP"], "co_dock": True})

    assert state.form["param_co_dock"] is True


def test_a_chat_reply_without_co_dock_leaves_the_box_alone(state):
    state.form["param_co_dock"] = True

    form.apply_parsed_params(state, {"ph": 6.5})

    assert state.form["param_co_dock"] is True


def test_the_co_dock_folder_refusal_is_not_read_as_two_sources(state):
    """Only the pairs CONTRADICTS lists are two sources excluding each other."""
    state.form.update(input_mode="folder", param_protein_id="6LU7", param_co_dock=True)
    state.params["ligand_folder"] = "/data/ligs"

    with pytest.raises(FormError) as raised:
        form.run_source(state)

    assert "cannot be co-docked" in str(raised.value)


def test_exhaustiveness_with_hundreds_of_digits_names_the_field_and_its_bounds(state):
    _fill_box(state)
    state.form["param_exhaustiveness"] = "9" * 400

    with pytest.raises(FormError) as raised:
        form.collect_form_params(state)

    assert str(raised.value) == "Exhaustiveness: exhaustiveness must be a number between 1 and 64."
