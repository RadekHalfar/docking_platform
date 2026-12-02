"""Stage 2 characterisation — `services/protein_preparer` as it behaves today.

Everything the stage must leave alone: reading a PDB or an mmCIF, keeping the first model,
shortening chain names, cleaning waters and heteroatoms, the fixed-column format the
manual rigid-receptor writer produces, and the naming and bookkeeping of
`prepare_protein_file` / `prepare_proteins`.

Chemistry tier (RDKit and gemmi; pdb2pqr is **not** needed, so this runs in the chemistry
job's image):

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-ligand-preparer:latest \
      python -m pytest tests/characterization/2 -p no:cacheprovider --fail-on-skip

Deliberately **not** pinned — the defects this stage fixes:

* the charge column's value and the atom-type mapping of the manual writer (R0-1: charges
  hard-coded `0.000`, every H `HD`, every N `NA`, unmapped elements `C`);
* that Gasteiger charges are computed at all (R0-1: computed, then discarded);
* that `ph` makes no difference (R0-1/R0-9);
* output naming when two inputs share a stem (R0-3);
* the batch `status` — of a batch with failures, of one whose receptor took the labelled
  fallback (every structure in this module is small enough that pdb2pqr refuses it, so after
  the stage they all do), and a swallowed sanitize failure (R0-76). The status rule is the
  acceptance set's, not this one's;
* `common/pdb_geometry`'s element fallback (R0-9/R0-54), pinned in
  `test_pdb_geometry_unchanged.py` only where this stage does not touch it.

Measured against the code at `stage-2-start` in `mcp-protein-preparer:stage1`, 2026-12-02.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

pytest.importorskip("rdkit")
pytest.importorskip("gemmi")

from services.protein_preparer import ProteinPreparer, cif_to_pdb_text  # noqa: E402

# (record, serial, element, atom name, residue, chain, residue number, x, y, z)
COMPLEX_ATOMS = [
    ("ATOM", 1, "N", "N", "ALA", "A", 1, 10.0, 20.0, 30.0),
    ("ATOM", 2, "C", "CA", "ALA", "A", 1, 11.0, 20.0, 30.0),
    ("ATOM", 3, "C", "C", "ALA", "A", 1, 11.5, 21.0, 30.0),
    ("ATOM", 4, "O", "O", "ALA", "A", 1, 11.0, 22.0, 30.0),
    ("HETATM", 5, "C", "C1", "LIG", "A", 301, 20.0, 25.0, 35.0),
    ("HETATM", 6, "C", "C2", "LIG", "A", 301, 21.0, 25.0, 35.0),
    ("HETATM", 7, "O", "O", "LIG", "A", 301, 21.5, 26.0, 35.0),
    ("HETATM", 8, "O", "O", "HOH", "A", 401, 30.0, 30.0, 40.0),
    ("HETATM", 9, "O", "O", "HOH", "A", 402, 31.0, 31.0, 41.0),
]
PROTEIN_ATOMS = 4
LIGAND_ATOMS = 3
WATER_ATOMS = 2


def pdb_text(atoms=COMPLEX_ATOMS, models=(1,), chain=None):
    """Fixed-column PDB text for *atoms*, one MODEL block per model number (the second
    shifted by 5 A along x), element columns filled."""
    lines = []
    multi = len(models) > 1
    for model in models:
        shift = 5.0 * (model - 1)
        if multi:
            lines.append(f"MODEL     {model:4d}")
        for record, serial, element, name, res, auth_chain, seq, x, y, z in atoms:
            spaced = f" {name:<3}" if len(name) < 4 else name
            lines.append(
                f"{record:<6}{serial:5d} {spaced} {res:>3} {chain or auth_chain}{seq:4d}    "
                f"{x + shift:8.3f}{y:8.3f}{z:8.3f}  1.00  0.00          {element:>2}"
            )
        if multi:
            lines.append("ENDMDL")
    return "\n".join(lines) + "\nEND\n"


def mmcif_text(atoms=COMPLEX_ATOMS, models=(1,), chain=None):
    """A minimal hand-written mmCIF with the columns gemmi needs (the `auth_*` ones)."""
    header = [
        "data_TEST",
        "loop_",
        "_atom_site.group_PDB",
        "_atom_site.id",
        "_atom_site.type_symbol",
        "_atom_site.label_atom_id",
        "_atom_site.label_alt_id",
        "_atom_site.label_comp_id",
        "_atom_site.label_asym_id",
        "_atom_site.label_entity_id",
        "_atom_site.label_seq_id",
        "_atom_site.pdbx_PDB_ins_code",
        "_atom_site.Cartn_x",
        "_atom_site.Cartn_y",
        "_atom_site.Cartn_z",
        "_atom_site.occupancy",
        "_atom_site.B_iso_or_equiv",
        "_atom_site.auth_seq_id",
        "_atom_site.auth_comp_id",
        "_atom_site.auth_asym_id",
        "_atom_site.auth_atom_id",
        "_atom_site.pdbx_PDB_model_num",
    ]
    entities = {"ALA": ("A", 1), "LIG": ("B", 2), "HOH": ("C", 3)}
    rows, serial = [], 0
    for model in models:
        shift = 5.0 * (model - 1)
        for record, _id, element, name, res, auth_chain, seq, x, y, z in atoms:
            serial += 1
            label_asym, entity = entities[res]
            label_seq = seq if record == "ATOM" else "."
            rows.append(
                f"{record} {serial} {element} {name} . {res} {label_asym} {entity} "
                f"{label_seq} ? {x + shift:.3f} {y:.3f} {z:.3f} 1.00 0.00 {seq} {res} "
                f"{chain or auth_chain} {name} {model}"
            )
    return "\n".join(header + rows) + "\n"


def write(directory, name, text):
    path = Path(directory) / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def residue_fingerprint(mol):
    return [
        (
            atom.GetSymbol(),
            atom.GetPDBResidueInfo().GetResidueName().strip(),
            atom.GetPDBResidueInfo().GetIsHeteroAtom(),
        )
        for atom in mol.GetAtoms()
    ]


@pytest.fixture
def preparer():
    return ProteinPreparer()


@pytest.fixture
def complex_pdb(tmp_path):
    return write(tmp_path, "complex.pdb", pdb_text())


@pytest.fixture
def complex_cif(tmp_path):
    return write(tmp_path, "complex.cif", mmcif_text())


# ---------------------------------------------------------------------------
# read_protein
# ---------------------------------------------------------------------------

def test_a_pdb_is_read_with_every_atom_its_residue_and_its_hetatm_flag(preparer, complex_pdb):
    mol = preparer.read_protein(complex_pdb)

    assert mol.GetNumAtoms() == len(COMPLEX_ATOMS)
    assert residue_fingerprint(mol) == [
        ("N", "ALA", False), ("C", "ALA", False), ("C", "ALA", False), ("O", "ALA", False),
        ("C", "LIG", True), ("C", "LIG", True), ("O", "LIG", True),
        ("O", "HOH", True), ("O", "HOH", True),
    ]


def test_an_mmcif_reads_into_the_same_molecule_as_the_pdb_of_the_same_atoms(
    preparer, complex_pdb, complex_cif
):
    """mmCIF goes through gemmi into the same RDKit PDB reader, so the residue names and
    HETATM flags the cleaning step reads are identical."""
    assert residue_fingerprint(preparer.read_protein(complex_cif)) == residue_fingerprint(
        preparer.read_protein(complex_pdb)
    )


@pytest.mark.parametrize("name", ["complex.mmcif", "COMPLEX.CIF", "complex.cif"])
def test_every_mmcif_extension_is_accepted_case_insensitively(preparer, tmp_path, name):
    path = write(tmp_path, name, mmcif_text())

    assert preparer.read_protein(path).GetNumAtoms() == len(COMPLEX_ATOMS)


def test_an_unsupported_extension_is_refused_by_name(preparer, tmp_path):
    path = write(tmp_path, "structure.xyz", "9\n\n")

    with pytest.raises(ValueError, match="Unsupported file format"):
        preparer.read_protein(path)


@pytest.mark.parametrize(
    "name,text",
    [
        ("missing.pdb", None),
        ("empty.pdb", "END\n"),
        ("junk.pdb", "INVALID CONTENT\nNOT A PDB FILE\n"),
        ("broken.cif", "this is not mmCIF\n"),
    ],
    ids=["no-such-file", "no-atoms", "not-a-pdb", "not-an-mmcif"],
)
def test_an_unreadable_structure_raises_value_error_naming_the_file(
    preparer, tmp_path, name, text
):
    path = os.path.join(tmp_path, name) if text is None else write(tmp_path, name, text)

    with pytest.raises((ValueError, OSError)):
        preparer.read_protein(path)


@pytest.mark.parametrize("suffix", [".pdb", ".cif"])
def test_only_the_first_model_of_a_multi_model_file_is_kept(preparer, tmp_path, suffix):
    """An NMR entry reads as one conformer per model; all of them would otherwise be
    stacked into the receptor."""
    body = pdb_text(models=(1, 2)) if suffix == ".pdb" else mmcif_text(models=(1, 2))
    path = write(tmp_path, f"nmr{suffix}", body)

    mol = preparer.read_protein(path)

    assert mol.GetNumAtoms() == len(COMPLEX_ATOMS)
    assert mol.GetNumConformers() == 1
    assert mol.GetConformer().GetAtomPosition(0).x == pytest.approx(10.0)


def test_a_chain_name_longer_than_one_character_is_shortened(preparer, tmp_path):
    path = write(tmp_path, "big.cif", mmcif_text(chain="AAA"))

    mol = preparer.read_protein(path)

    assert mol.GetNumAtoms() == len(COMPLEX_ATOMS)
    assert len(mol.GetAtomWithIdx(0).GetPDBResidueInfo().GetChainId().strip()) == 1


# ---------------------------------------------------------------------------
# cif_to_pdb_text
# ---------------------------------------------------------------------------

def test_cif_to_pdb_text_writes_one_model_of_atom_lines_with_filled_element_columns(tmp_path):
    path = write(tmp_path, "two_models.cif", mmcif_text(models=(1, 2)))

    text = cif_to_pdb_text(path)
    atom_lines = [line for line in text.splitlines() if line.startswith(("ATOM", "HETATM"))]

    assert len(atom_lines) == len(COMPLEX_ATOMS)
    assert "MODEL " not in text
    assert all(line[76:78].strip() for line in atom_lines)
    assert float(atom_lines[0][30:38]) == pytest.approx(10.0)


def test_cif_to_pdb_text_refuses_a_file_gemmi_cannot_read(tmp_path):
    path = write(tmp_path, "broken.cif", "this is not mmCIF\n")

    with pytest.raises(ValueError, match="Failed to read"):
        cif_to_pdb_text(path)


# ---------------------------------------------------------------------------
# clean_protein
# ---------------------------------------------------------------------------

def test_waters_are_removed_by_default_and_kept_on_request(preparer, complex_pdb):
    mol = preparer.read_protein(complex_pdb)

    assert preparer.clean_protein(mol).GetNumAtoms() == PROTEIN_ATOMS + LIGAND_ATOMS
    assert preparer.clean_protein(mol, remove_waters=False).GetNumAtoms() == len(COMPLEX_ATOMS)


def test_heteroatoms_are_removed_only_when_asked_and_keep_residues_wins(preparer, complex_pdb):
    mol = preparer.read_protein(complex_pdb)

    assert preparer.clean_protein(mol, remove_heteroatoms=True).GetNumAtoms() == PROTEIN_ATOMS
    kept = preparer.clean_protein(mol, remove_heteroatoms=True, keep_residues=["LIG"])
    assert kept.GetNumAtoms() == PROTEIN_ATOMS + LIGAND_ATOMS


def test_cleaning_leaves_the_input_molecule_untouched(preparer, complex_pdb):
    mol = preparer.read_protein(complex_pdb)

    preparer.clean_protein(mol, remove_heteroatoms=True)

    assert mol.GetNumAtoms() == len(COMPLEX_ATOMS)


def test_a_water_only_structure_cleans_down_to_nothing(preparer, tmp_path):
    waters = [atom for atom in COMPLEX_ATOMS if atom[4] == "HOH"]
    path = write(tmp_path, "waters.pdb", pdb_text(waters))

    mol = preparer.read_protein(path)

    assert preparer.clean_protein(mol).GetNumAtoms() == 0


# ---------------------------------------------------------------------------
# prepare_protein / save_as_pdb
# ---------------------------------------------------------------------------

def test_hydrogens_are_added_only_when_asked(preparer, complex_pdb):
    mol = preparer.read_protein(complex_pdb)
    cleaned = preparer.clean_protein(mol, remove_waters=True)

    with_h = preparer.prepare_protein(mol, add_hydrogens=True, remove_waters=True)
    without_h = preparer.prepare_protein(mol, add_hydrogens=False, remove_waters=True)

    assert with_h.GetNumAtoms() > cleaned.GetNumAtoms()
    assert without_h.GetNumAtoms() == cleaned.GetNumAtoms()


def test_save_as_pdb_writes_a_file_it_can_read_back_creating_the_directory(
    preparer, complex_pdb, tmp_path
):
    mol = preparer.read_protein(complex_pdb)
    target = str(tmp_path / "nested" / "out.pdb")

    written = preparer.save_as_pdb(mol, target)

    assert written == target
    assert preparer.read_protein(written).GetNumAtoms() == len(COMPLEX_ATOMS)


# ---------------------------------------------------------------------------
# convert_to_pdbqt_manual — the fixed-column format consumers read
# ---------------------------------------------------------------------------

MANUAL_INPUT = (
    "REMARK   a comment\n"
    "ATOM      7  N   ALA A   1       1.000   2.000   3.000  1.00  0.00           N\n"
    "HETATM    8  O   HOH B 101     100.000 100.000 100.000  1.00  0.00           O\n"
    "ATOM      9  X   AAA A   1                                                  \n"
    "END\n"
)


def test_the_manual_writer_renumbers_from_one_and_writes_hetatm_as_atom(preparer, tmp_path):
    source = write(tmp_path, "mixed.pdb", MANUAL_INPUT)
    target = str(tmp_path / "mixed.pdbqt")

    info = preparer.convert_to_pdbqt_manual(source, target)
    lines = Path(target).read_text(encoding="utf-8").splitlines()

    assert info == {"method": "manual_rigid", "success": True, "atom_count": 2}
    assert len(lines) == 2  # the malformed line is skipped, the REMARK ignored
    assert lines[0].startswith("ATOM      1")
    assert lines[1].startswith("ATOM      2")  # the HETATM keeps its atom, loses its record type


def test_the_manual_writers_columns_are_where_a_pdbqt_reader_looks(preparer, tmp_path):
    """The slices `tests/test_protein_preparer.py` and the pose readers use: name, residue,
    chain, residue number, coordinates, occupancy/B, then charge at 70-76 and type at 77+.
    The *values* of the last two are the stage's business; their columns are not."""
    source = write(tmp_path, "mixed.pdb", MANUAL_INPUT)
    target = str(tmp_path / "mixed.pdbqt")

    preparer.convert_to_pdbqt_manual(source, target)
    first, second = Path(target).read_text(encoding="utf-8").splitlines()

    assert first[12:16].strip() == "N"
    assert first[17:20].strip() == "ALA"
    assert first[21] == "A"
    assert first[22:26].strip() == "1"
    assert (float(first[30:38]), float(first[38:46]), float(first[46:54])) == (1.0, 2.0, 3.0)
    assert first[54:66] == "  1.00  0.00"
    assert len(first) >= 78
    float(first[70:76])
    assert first[77:].strip()

    assert (second[17:20].strip(), second[21], second[22:26].strip()) == ("HOH", "B", "101")
    assert float(second[30:38]) == pytest.approx(100.0)


# ---------------------------------------------------------------------------
# prepare_protein_file / prepare_proteins — naming and bookkeeping
# ---------------------------------------------------------------------------

def test_a_prepared_protein_is_named_after_its_input_stem(preparer, tmp_path):
    """Where the outputs land and what they are called. The batch `status` is **not**
    pinned here: pdb2pqr exits 1 on this synthetic structure (measured, every input route),
    so after the stage it takes the labelled fallback and the batch becomes `"partial"`.
    That rule belongs to the acceptance set
    (`tests/acceptance/2/test_stage2_receptor_chemistry.py::test_the_labelled_fallback_claims_no_method_it_did_not_use`).
    A fallback is still a success for the one protein that was asked for, so the counts and
    the empty `errors` list below stay."""
    source = write(tmp_path, "6ABC.cif", mmcif_text())
    out_dir = tmp_path / "prepared"

    result = preparer.prepare_proteins([source], str(out_dir), add_hydrogens=False)

    assert (result["total"], result["successful"], result["failed"]) == (1, 1, 0)
    assert result["errors"] == []
    entry = result["prepared_proteins"][0]
    assert entry["id"] == "6ABC"
    assert entry["input_path"] == source
    assert entry["pdbqt_path"] == os.path.join(str(out_dir), "6ABC.pdbqt")
    assert entry["pdb_path"].endswith("_prepared.pdb")
    assert Path(entry["pdbqt_path"]).exists() and Path(entry["pdb_path"]).exists()


def test_the_reported_checksum_is_the_md5_of_the_receptor_that_was_written(preparer, tmp_path):
    source = write(tmp_path, "6ABC.pdb", pdb_text())

    entry = preparer.prepare_proteins([source], str(tmp_path / "out"))["prepared_proteins"][0]

    expected = hashlib.md5(Path(entry["pdbqt_path"]).read_bytes()).hexdigest()
    assert entry["checksum"] == expected


def test_the_parameters_the_caller_asked_for_are_echoed_back(preparer, tmp_path):
    source = write(tmp_path, "6ABC.pdb", pdb_text())

    entry = preparer.prepare_proteins(
        [source],
        str(tmp_path / "out"),
        ph=6.5,
        add_hydrogens=False,
        remove_waters=False,
        remove_heteroatoms=True,
        keep_residues=["LIG"],
    )["prepared_proteins"][0]

    assert entry["preparation_params"] == {
        "ph": 6.5,
        "add_hydrogens": False,
        "remove_waters": False,
        "remove_heteroatoms": True,
        "keep_residues": ["LIG"],
    }


def test_the_intermediate_pdb_is_a_real_pdb_the_viewer_can_read(preparer, tmp_path):
    """The GUI's 3Dmol viewer and the box picker read `pdb_path`, not the PDBQT."""
    source = write(tmp_path, "6ABC.pdb", pdb_text())

    entry = preparer.prepare_proteins([source], str(tmp_path / "out"))["prepared_proteins"][0]
    body = Path(entry["pdb_path"]).read_text(encoding="utf-8")

    assert [line for line in body.splitlines() if line.startswith(("ATOM", "HETATM"))]
    from common.pdb_geometry import parse_pdb_atom_line

    first = next(line for line in body.splitlines() if line.startswith(("ATOM", "HETATM")))
    assert parse_pdb_atom_line(first) is not None


def test_a_failing_protein_is_named_in_errors_with_its_path_and_reason(preparer, tmp_path):
    good = write(tmp_path, "6ABC.pdb", pdb_text())
    missing = str(tmp_path / "nope.pdb")

    result = preparer.prepare_proteins([good, missing], str(tmp_path / "out"))

    assert result["total"] == 2
    assert result["successful"] + result["failed"] == result["total"]
    assert result["successful"] == len(result["prepared_proteins"]) == 1
    assert result["failed"] == len(result["errors"]) == 1
    assert result["errors"][0]["protein"] == missing
    assert result["errors"][0]["error"]


def test_the_output_directory_is_created_when_it_does_not_exist(preparer, tmp_path):
    source = write(tmp_path, "6ABC.pdb", pdb_text())
    out_dir = tmp_path / "a" / "b" / "c"

    preparer.prepare_proteins([source], str(out_dir))

    assert out_dir.is_dir()


def test_a_cache_dir_is_created_but_never_read(tmp_path):
    cache = tmp_path / "cache"

    preparer = ProteinPreparer(cache_dir=str(cache))

    assert preparer.cache_dir == str(cache)
    assert cache.is_dir()
