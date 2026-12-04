"""Unit tests for the pure half of `tools/redocking.py` (host tier).

Seam 1 of the Stage 5 design: extraction, box arithmetic, the two finding functions and the
baseline reader, none of which need RDKit, a service or Docker. The chemistry half has its own
tests in `tests/test_redocking_chemistry.py`, which run inside the ligand-preparer image.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def _load():
    """`tools/redocking.py` by path: tools/ is a script folder, not a package."""
    spec = importlib.util.spec_from_file_location("redocking_under_test", REPO / "tools" / "redocking.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


redocking = _load()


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
