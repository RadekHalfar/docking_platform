"""Unit tests for the pure half of `tools/redocking.py` (host tier).

Extraction, box arithmetic, the finding functions, the pose-RMSD rule and the baseline
reader, none of which need RDKit, a service or Docker. The chemistry half has its own
tests in `tests/test_redocking_chemistry.py`, which run inside the ligand-preparer image.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


# Imported by its real module path, not by file path: mutation testing matches the module
# mutmut mutates against the module the tests import.
from tools import redocking  # noqa: E402


def atom(serial, name, res_name, chain, res_num, x, element):
    """One HETATM line in its real columns, element in 77-78."""
    return (
        f"HETATM{serial:>5} {name:<4} {res_name:>3} {chain}{res_num:>4}    "
        f"{x:>8.3f}{0.0:>8.3f}{0.0:>8.3f}{1.0:>6.2f}{0.0:>6.2f}          {element:>2}"
    )


LIGAND_PDB = "\n".join([
    "HEADER    FIXTURE",
    atom(1, "C1", "LIG", "B", "1", 1.0, "C"),
    atom(2, "O1", "LIG", "B", "1", 2.0, "O"),
    atom(3, "H1", "LIG", "B", "1", 3.0, "H"),
    atom(4, "C1", "LIG", "A", "1", 4.0, "C"),
    "END",
    "",
])


# ---------------------------------------------------------------------------
# crystal_ligand_block
# ---------------------------------------------------------------------------

def test_the_block_holds_the_components_heavy_atoms_verbatim():
    block = redocking.crystal_ligand_block(LIGAND_PDB, "LIG", "B", "1")

    atoms = [line for line in block.splitlines() if line.startswith("HETATM")]
    assert [line[12:16].strip() for line in atoms] == ["C1", "O1"]
    assert all(line in LIGAND_PDB for line in atoms), "the lines must be lifted, not rewritten"
    assert block.splitlines()[-1] == "END"


def test_a_hydrogen_is_dropped_by_the_element_column_not_by_its_name():
    """A mercury atom is named `HG`; dropping on the name's first letter would lose it."""
    text = "\n".join([atom(1, "HG", "LIG", "B", "1", 1.0, "HG"),
                      atom(2, "HD21", "LIG", "B", "1", 2.0, "H"),
                      atom(3, "D1", "LIG", "B", "1", 3.0, "D")])

    block = redocking.crystal_ligand_block(text, "LIG", "B", "1")

    assert [line[12:16].strip() for line in block.splitlines() if line.startswith("HETATM")] == ["HG"]


def test_an_element_column_left_blank_falls_back_to_the_atom_name():
    """Not every PDB writer fills columns 77-78; the shared parser's fallback must be used."""
    text = atom(1, "C1", "LIG", "B", "1", 1.0, "C")[:76] + "\n" + atom(2, "H1", "LIG", "B", "1", 2.0, "H")[:76]

    block = redocking.crystal_ligand_block(text, "LIG", "B", "1")

    assert [line[12:16].strip() for line in block.splitlines() if line.startswith("HETATM")] == ["C1"]


def test_only_hetatm_records_are_lifted():
    """A component modelled as ATOM records is a residue of the receptor, not a ligand this
    harness can redock (6LU7's N3 is why: half of it is ALA/VAL/LEU)."""
    text = atom(1, "C1", "LIG", "B", "1", 1.0, "C").replace("HETATM", "ATOM  ")

    with pytest.raises(LookupError):
        redocking.crystal_ligand_block(text, "LIG", "B", "1")


@pytest.mark.parametrize("comp_id, chain, res_num", [("XXX", "B", "1"), ("LIG", "Z", "1"), ("LIG", "B", "9")])
def test_a_component_that_is_not_there_raises_lookup_error(comp_id, chain, res_num):
    with pytest.raises(LookupError) as caught:
        redocking.crystal_ligand_block(LIGAND_PDB, comp_id, chain, res_num)
    assert comp_id in str(caught.value)


def test_a_component_with_only_hydrogens_raises_rather_than_returning_an_empty_block():
    text = atom(1, "H1", "LIG", "B", "1", 1.0, "H")

    with pytest.raises(LookupError):
        redocking.crystal_ligand_block(text, "LIG", "B", "1")


# ---------------------------------------------------------------------------
# docking_box
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "extent, expected",
    [
        ([14.9, 10.2, 7.3], [24.9, 20.2, 20.0]),
        ([0.0, 0.0, 0.0], [20.0, 20.0, 20.0]),
        ([14.86, 10.149, 3.0], [24.9, 20.1, 20.0]),
        ([30.0, 9.999, 10.04], [40.0, 20.0, 20.0]),
    ],
)
def test_the_box_is_the_extent_plus_padding_with_a_floor(extent, expected):
    assert redocking.docking_box(extent) == pytest.approx(expected, abs=1e-9)


def test_the_padding_and_floor_are_arguments():
    assert redocking.docking_box([5.0], padding=2.0, minimum=4.0) == pytest.approx([7.0])
    assert redocking.docking_box([1.0], padding=2.0, minimum=4.0) == pytest.approx([4.0])


# ---------------------------------------------------------------------------
# the two finding functions
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("measured", [-10.3, -11.3, -9.3])
def test_an_affinity_inside_its_tolerance_is_no_finding(measured):
    assert redocking.affinity_finding(measured, -10.3, 1.0) is None


@pytest.mark.parametrize("measured", [-11.35, -9.25, 30.4])
def test_an_affinity_outside_its_tolerance_names_the_numbers(measured):
    finding = redocking.affinity_finding(measured, -10.3, 1.0)

    assert finding and str(measured) in finding
    assert "-10.3" in finding and "1.0" in finding


@pytest.mark.parametrize("measured", [0.477, 1.996, 2.0])
def test_an_rmsd_inside_its_gate_is_no_finding(measured):
    assert redocking.rmsd_finding(measured, 2.0) is None


@pytest.mark.parametrize("measured", [2.001, 5.949, 7.83])
def test_an_rmsd_over_its_gate_names_both_numbers(measured):
    finding = redocking.rmsd_finding(measured, 2.0)

    assert finding and str(measured) in finding and "2.0" in finding


# ---------------------------------------------------------------------------
# load_baseline
# ---------------------------------------------------------------------------

BASELINE = REPO / "docs" / "benchmarks" / "redocking_baseline.json"


def test_load_baseline_accepts_a_path_or_a_string():
    assert redocking.load_baseline(BASELINE) == redocking.load_baseline(str(BASELINE))


def test_the_committed_baseline_carries_every_complexs_instance_and_runs():
    loaded = redocking.load_baseline(BASELINE)

    for entry in loaded["complexes"]:
        assert entry["chain"] and entry["res_num"]
        assert sorted(entry["runs"]) == ["moldina", "vina"]


@pytest.mark.parametrize("missing", ["complexes", "tier_repeats", "budget_seconds", "preparation_version"])
def test_a_baseline_missing_a_key_is_refused_by_name(tmp_path, missing):
    payload = json.loads(BASELINE.read_text(encoding="utf-8"))
    payload.pop(missing)
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(redocking.RedockingSetupError) as caught:
        redocking.load_baseline(path)
    assert missing in str(caught.value)


def test_a_baseline_whose_complex_lost_a_field_is_refused_by_name(tmp_path):
    payload = json.loads(BASELINE.read_text(encoding="utf-8"))
    payload["complexes"][0].pop("box_size")
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(redocking.RedockingSetupError) as caught:
        redocking.load_baseline(path)
    assert "box_size" in str(caught.value)


def test_a_file_that_is_not_json_is_refused(tmp_path):
    path = tmp_path / "baseline.json"
    path.write_text("{not json", encoding="utf-8")

    with pytest.raises(redocking.RedockingSetupError):
        redocking.load_baseline(path)


def test_a_missing_baseline_file_is_refused(tmp_path):
    with pytest.raises(redocking.RedockingSetupError):
        redocking.load_baseline(tmp_path / "nothing.json")


# ---------------------------------------------------------------------------
# Mutation survivors from the first run on this file: each of these killed one
# ---------------------------------------------------------------------------

UNWANTED_FIRST_PDB = "\n".join([
    atom(1, "C1", "OTH", "B", "1", 9.0, "C"),      # another component, before the wanted one
    atom(2, "H1", "LIG", "B", "1", 8.0, "H"),      # a hydrogen of the wanted one, before its heavy atoms
    atom(3, "C1", "LIG", "A", "1", 7.0, "C"),      # the right component in the wrong chain
    atom(4, "C1", "LIG", "B", "1", 1.0, "C"),
    atom(5, "O1", "LIG", "B", "1", 2.0, "O"),
    "END",
])


def test_atoms_that_come_after_rejected_lines_are_still_found():
    """The scan skips what does not match; it does not stop at the first mismatch. A deposited
    file puts the ligand wherever it likes — after the protein, after the waters, after another
    copy of itself in a different chain."""
    block = redocking.crystal_ligand_block(UNWANTED_FIRST_PDB, "LIG", "B", "1")

    assert [line[12:16].strip() for line in block.splitlines() if line.startswith("HETATM")] == ["C1", "O1"]


def test_the_lifted_lines_keep_their_trailing_columns():
    """Real RCSB lines carry trailing spaces after the element column, and the block is handed
    to RDKit as fixed-column text: trimming the line is rewriting it."""
    padded = atom(1, "C1", "LIG", "B", "1", 1.0, "C") + "  "

    block = redocking.crystal_ligand_block(padded + "\n", "LIG", "B", "1")

    assert block.splitlines()[0] == padded


def test_a_baseline_with_an_empty_complex_list_is_refused():
    """`complexes: []` would make every gate vacuous: nothing is measured, so nothing fails."""
    assert_refused({"complexes": []}, "no complexes")


def test_a_baseline_that_is_not_an_object_is_refused():
    assert_refused([], "not an object", replace_whole=True)


def test_a_run_block_that_is_not_an_object_is_refused():
    assert_refused({"_run": "not a block"}, "not an object")


def test_a_run_that_leaves_out_its_gate_is_refused():
    """A gate left out is not the same as a gate set to null: null means recorded-not-gated, a
    missing key means nobody said, and defaulting it would invent the hard gate."""
    assert_refused({"_pop_run_key": "rmsd_gate"}, "rmsd_gate")


def test_an_ungated_run_without_a_note_is_refused():
    """Recorded-not-gated is a decision, and a decision carries its reason."""
    assert_refused({"_ungate_without_note": True}, "note")


def test_a_complex_missing_a_field_is_named_by_its_pdb_id():
    """The error says which complex, not only which key: a baseline holds three."""
    payload = json.loads(BASELINE.read_text(encoding="utf-8"))
    pdb_id = payload["complexes"][1]["pdb_id"]
    payload["complexes"][1].pop("centre")

    with pytest.raises(redocking.RedockingSetupError) as caught:
        redocking.load_baseline(_write(payload))
    assert "centre" in str(caught.value) and pdb_id in str(caught.value)


def _write(payload, name="baseline.json"):
    path = Path(tempfile.mkdtemp()) / name
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def assert_refused(change, expected, replace_whole=False):
    """Apply `change` to a copy of the committed baseline and expect a named refusal."""
    payload = change if replace_whole else json.loads(BASELINE.read_text(encoding="utf-8"))
    if not replace_whole:
        if "_run" in change:
            payload["complexes"][0]["runs"]["moldina"] = change["_run"]
        elif "_pop_run_key" in change:
            payload["complexes"][0]["runs"]["moldina"].pop(change["_pop_run_key"])
        elif "_ungate_without_note" in change:
            run = payload["complexes"][0]["runs"]["moldina"]
            run["rmsd_gate"] = None
            run.pop("note", None)
        else:
            payload.update(change)

    with pytest.raises(redocking.RedockingSetupError) as caught:
        redocking.load_baseline(_write(payload))
    assert expected in str(caught.value), caught.value


# ---------------------------------------------------------------------------
# The tier's repeat counts
# ---------------------------------------------------------------------------

def test_the_repeat_counts_come_from_the_baseline():
    from tools import redocking_run

    baseline = {"tier_repeats": {"moldina": 3, "vina": 1}}
    assert redocking_run.tier_repeats(baseline, {}) == {"moldina": 3, "vina": 1}


def test_the_pso_repeats_can_be_overridden_for_a_quick_run():
    """`DOCKING_VALIDATION_REPEATS` is for a faster or longer look at the PSO spread; the Vina
    cross-check always runs once, and the committed baseline stays the default."""
    from tools import redocking_run

    baseline = {"tier_repeats": {"moldina": 3, "vina": 1}}
    assert redocking_run.tier_repeats(baseline, {"DOCKING_VALIDATION_REPEATS": "5"}) == \
        {"moldina": 5, "vina": 1}


@pytest.mark.parametrize("value", ["0", "-2", "", "three", "2.5"])
def test_an_override_that_is_not_a_positive_count_is_refused(value):
    """A silently ignored override would make the recorded repeat count a lie about the run."""
    from tools import redocking_run

    with pytest.raises(redocking.RedockingSetupError) as caught:
        redocking_run.tier_repeats({"tier_repeats": {"moldina": 3, "vina": 1}},
                                   {"DOCKING_VALIDATION_REPEATS": value})
    assert "DOCKING_VALIDATION_REPEATS" in str(caught.value)


# ---------------------------------------------------------------------------
# Which pose a repeat's RMSD belongs to, and whether it was searched at all
# ---------------------------------------------------------------------------

def test_the_best_affinity_rmsd_is_mode_one_and_the_best_mode_the_minimum():
    assert redocking.pose_rmsds([1.2, 0.4, 3.0], expected_modes=3, label="1HSG/moldina repeat 1") == (1.2, 0.4)


def test_an_unparsed_mode_one_is_a_measurement_failure_naming_it():
    with pytest.raises(redocking.RedockingSetupError, match=r"1HSG/moldina repeat 2.*mode 1"):
        redocking.pose_rmsds([None, 0.4, 3.0], expected_modes=3, label="1HSG/moldina repeat 2")


def test_a_pose_count_unlike_the_modes_count_is_a_measurement_failure():
    with pytest.raises(redocking.RedockingSetupError, match=r"2 poses.*3 modes"):
        redocking.pose_rmsds([1.2, 0.4], expected_modes=3, label="1STP/vina repeat 1")


def test_a_later_unparsed_mode_is_left_out_of_the_best_mode():
    assert redocking.pose_rmsds([1.2, None, 0.9], expected_modes=3, label="x") == (1.2, 0.9)


def test_poses_that_all_sit_on_the_input_are_an_echo_not_a_search():
    finding = redocking.echo_finding([0.001, 0.0, 0.002])
    assert finding is not None and "0.05" in finding


def test_one_searched_pose_clears_the_echo_check():
    assert redocking.echo_finding([0.001, 0.31, 0.002]) is None


def test_the_runner_refuses_to_run_outside_its_container(monkeypatch, tmp_path):
    from tools import redocking_run

    monkeypatch.delenv("DOCKING_VALIDATION_WORK", raising=False)
    monkeypatch.chdir(tmp_path)
    assert redocking_run.main() == 2
    assert list(tmp_path.iterdir()) == []


def test_a_pose_exactly_at_the_echo_floor_counts_as_searched():
    assert redocking.echo_finding([0.0, redocking.ECHO_FLOOR_A]) is None


def test_the_report_exists_before_the_first_complex_is_measured(monkeypatch, tmp_path):
    """A measurement that raises something the launcher does not catch leaves the report it has
    written so far. For the first complex there is nothing measured yet, so the report has to be
    on disk before the loop starts, or its reader finds no file at all."""
    import json
    import shutil

    from tools import redocking_run

    work = tmp_path / "report"
    work.mkdir(parents=True)
    shutil.copyfile("docs/benchmarks/redocking_baseline.json", work / "baseline.json")
    monkeypatch.setenv("DOCKING_VALIDATION_WORK", str(work))
    monkeypatch.delenv("DOCKING_VALIDATION_REPEATS", raising=False)
    monkeypatch.setattr(redocking_run, "WORK", work)
    monkeypatch.setattr(redocking_run, "SHARED", tmp_path / "shared")

    def measure(_complex_entry, _tier_repeats):
        raise ZeroDivisionError("nobody predicted this, on the very first complex")

    monkeypatch.setattr(redocking_run, "measure", measure)

    with pytest.raises(ZeroDivisionError):
        redocking_run.main()

    report = json.loads((work / "report.json").read_text(encoding="utf-8"))
    assert report["errors"] == []
    assert report["complexes"] == []
