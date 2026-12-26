"""
Unit tests for Ligand Preparer service.
"""
import sys
import pytest
import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch, Mock, MagicMock

# Check if RDKit is available
try:
    from rdkit import Chem
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False

# Skip all tests if RDKit not available
pytestmark = pytest.mark.skipif(not RDKIT_AVAILABLE, reason="RDKit not installed")

from services.ligand_preparer import LigandPreparer


@pytest.fixture
def preparer(tmp_path):
    """Create LigandPreparer instance with temp cache."""
    cache_dir = str(tmp_path / "cache")
    return LigandPreparer(cache_dir=cache_dir)


@pytest.fixture
def fixtures_dir():
    """Get path to test fixtures directory."""
    return Path(__file__).parent / "fixtures"


def test_read_ligand_sdf(preparer, fixtures_dir):
    """Test reading ligand from SDF file."""
    sdf_file = fixtures_dir / "benzene.sdf"
    if not sdf_file.exists():
        pytest.skip("Fixture file not available")
    
    mol = preparer.read_ligand(str(sdf_file))
    assert mol is not None
    assert mol.GetNumAtoms() == 6  # Benzene has 6 carbons


def test_read_ligand_unsupported_format(preparer, tmp_path):
    """Test reading ligand with unsupported format."""
    fake_file = tmp_path / "test.xyz"
    fake_file.write_text("fake content")
    
    with pytest.raises(ValueError, match="Unsupported file format"):
        preparer.read_ligand(str(fake_file))


def test_read_ligand_invalid_file(preparer, tmp_path):
    """Test reading invalid SDF file."""
    bad_sdf = tmp_path / "bad.sdf"
    bad_sdf.write_text("not a valid sdf")
    
    with pytest.raises(ValueError, match="No valid molecules|Failed to read"):
        preparer.read_ligand(str(bad_sdf))


def test_prepare_molecule_basic(preparer):
    """Test basic molecule preparation."""
    # Create a simple molecule (methane)
    mol = Chem.MolFromSmiles("C")
    
    prepared = preparer.prepare_molecule(mol, ph=7.4, add_hydrogens=True, generate_3d=True)
    
    assert prepared is not None
    assert prepared.GetNumAtoms() == 5  # 1 C + 4 H
    assert prepared.GetNumConformers() == 1  # Should have 3D coords


def test_prepare_molecule_no_3d(preparer):
    """Test molecule preparation without 3D generation."""
    mol = Chem.MolFromSmiles("C")
    
    prepared = preparer.prepare_molecule(mol, generate_3d=False)
    
    assert prepared is not None
    # May or may not have conformers depending on input


def test_prepare_molecule_with_existing_3d(preparer):
    """Test preparation with existing 3D coordinates."""
    mol = Chem.MolFromSmiles("CCO")
    from rdkit.Chem import AllChem
    AllChem.EmbedMolecule(mol)
    
    assert mol.GetNumConformers() == 1
    
    prepared = preparer.prepare_molecule(mol, generate_3d=False)
    assert prepared.GetNumConformers() == 1


def test_save_as_pdb(preparer, tmp_path):
    """Test saving molecule as PDB."""
    mol = Chem.MolFromSmiles("CCO")
    from rdkit.Chem import AllChem
    AllChem.EmbedMolecule(mol)
    mol = Chem.AddHs(mol, addCoords=True)
    
    pdb_file = tmp_path / "test.pdb"
    result = preparer.save_as_pdb(mol, str(pdb_file))
    
    assert os.path.exists(result)
    assert pdb_file.read_text().startswith("HETATM") or pdb_file.read_text().startswith("ATOM")


def test_there_is_no_hand_written_pdbqt_writer(preparer):
    """The hand-written fallback is gone. It produced a PDBQT with element-symbol atom
    types and no torsion tree, which the real docking engine refuses outright ("PDBQT
    parsing error: Unknown or inappropriate tag found in flex residue or ligand"), while
    the service reported the ligand as prepared."""
    assert not hasattr(preparer, "convert_to_pdbqt_manual")


@pytest.mark.parametrize(
    "fails_by_exception",
    [False, True],
    ids=["obabel-exits-nonzero", "obabel-missing"],
)
def test_a_failing_or_missing_obabel_is_a_typed_failure(preparer, tmp_path, fails_by_exception):
    """Both situations are the same from the caller's side -- no usable PDBQT -- and with
    no third fallback left, both must say so instead of writing something undockable."""
    mol = Chem.MolFromSmiles("C")
    from rdkit.Chem import AllChem
    AllChem.EmbedMolecule(mol)
    mol = Chem.AddHs(mol, addCoords=True)

    pdb_file = tmp_path / "test.pdb"
    preparer.save_as_pdb(mol, str(pdb_file))
    pdbqt_file = tmp_path / "test.pdbqt"

    if fails_by_exception:
        patched = {"side_effect": FileNotFoundError("obabel")}
    else:
        patched = {"return_value": Mock(returncode=1, stderr="obabel: conversion error")}

    with patch("services.ligand_preparer.subprocess.run", **patched):
        with pytest.raises(ValueError, match="no PDBQT converter available"):
            preparer.convert_to_pdbqt_obabel(str(pdb_file), str(pdbqt_file))

    assert not pdbqt_file.exists(), "a refused conversion left a file behind"


def test_a_hung_obabel_is_a_typed_failure_that_leaves_no_partial_file(preparer, tmp_path):
    """A timeout is the third way Open Babel can fail. It must name the tool like the other
    two, and remove whatever part of the PDBQT Open Babel wrote before it was stopped."""
    import subprocess

    pdb_file = tmp_path / "test.pdb"
    pdb_file.write_text("HETATM    1  C   LIG A   1       0.000   0.000   0.000  1.00  0.00  C\n")
    pdbqt_file = tmp_path / "test.pdbqt"

    def hang(cmd, **_kwargs):
        pdbqt_file.write_text("ROOT\n")  # what a stopped obabel leaves
        raise subprocess.TimeoutExpired(cmd, 30)

    with patch("services.ligand_preparer.subprocess.run", side_effect=hang):
        with pytest.raises(ValueError, match="no PDBQT converter available") as raised:
            preparer.convert_to_pdbqt_obabel(str(pdb_file), str(pdbqt_file))

    assert getattr(raised.value, "tool", None) == "openbabel"
    assert not pdbqt_file.exists(), "a timed-out conversion left a partial file behind"


def test_prepare_ligand_complete(preparer, fixtures_dir, tmp_path):
    """Test complete ligand preparation workflow."""
    sdf_file = fixtures_dir / "benzene.sdf"
    if not sdf_file.exists():
        pytest.skip("Fixture file not available")
    
    output_dir = tmp_path / "prepared"
    
    result = preparer.prepare_ligand(
        str(sdf_file),
        str(output_dir),
        ph=7.4
    )
    
    assert result["id"] == "benzene"
    assert "pdbqt_path" in result
    assert os.path.exists(result["pdbqt_path"])
    assert result["pdbqt_path"].endswith(".pdbqt")
    assert "checksum" in result
    assert "rotatable_bonds" in result
    assert result["conversion_method"] in ["meeko", "openbabel", "manual"]


def test_prepare_ligand_with_water(preparer, fixtures_dir, tmp_path):
    """Test preparing a simple molecule (water)."""
    water_file = fixtures_dir / "water.sdf"
    if not water_file.exists():
        pytest.skip("Fixture file not available")
    
    output_dir = tmp_path / "prepared_water"
    
    result = preparer.prepare_ligand(
        str(water_file),
        str(output_dir)
    )
    
    assert result["id"] == "water"
    assert os.path.exists(result["pdbqt_path"])
    assert result["rotatable_bonds"] == 0  # Water has no rotatable bonds


def test_prepare_ligands_multiple(preparer, fixtures_dir, tmp_path):
    """Test preparing multiple ligands."""
    benzene_file = fixtures_dir / "benzene.sdf"
    water_file = fixtures_dir / "water.sdf"
    
    if not (benzene_file.exists() and water_file.exists()):
        pytest.skip("Fixture files not available")
    
    output_dir = tmp_path / "multi_prep"
    
    result = preparer.prepare_ligands(
        [str(benzene_file), str(water_file)],
        str(output_dir),
        ph=7.4
    )
    
    assert result["status"] == "ok"
    assert result["total"] == 2
    assert result["successful"] == 2
    assert result["failed"] == 0
    assert len(result["prepared_ligands"]) == 2
    
    # Check metadata was saved
    metadata_file = output_dir / "preparation_meta.json"
    assert metadata_file.exists()


def test_prepare_ligands_with_failure(preparer, tmp_path):
    """Test preparing ligands with some failures."""
    # Create a good file
    good_sdf = tmp_path / "good.sdf"
    mol = Chem.MolFromSmiles("C")
    writer = Chem.SDWriter(str(good_sdf))
    writer.write(mol)
    writer.close()
    
    # Create a bad file
    bad_sdf = tmp_path / "bad.sdf"
    bad_sdf.write_text("invalid sdf content")
    
    output_dir = tmp_path / "mixed_prep"
    
    result = preparer.prepare_ligands(
        [str(good_sdf), str(bad_sdf)],
        str(output_dir)
    )
    
    assert result["total"] == 2
    assert result["successful"] == 1
    assert result["failed"] == 1
    assert len(result["errors"]) == 1
    # A batch that lost a ligand cannot report plain success.
    assert result["status"] == "partial"


def test_prepare_ligands_all_fail(preparer, tmp_path):
    """Test preparing ligands when all fail."""
    bad_sdf = tmp_path / "bad.sdf"
    bad_sdf.write_text("invalid")
    
    output_dir = tmp_path / "fail_prep"
    
    result = preparer.prepare_ligands(
        [str(bad_sdf)],
        str(output_dir)
    )
    
    assert result["status"] == "failed"
    assert result["successful"] == 0
    assert result["failed"] == 1


def test_prepare_ligands_from_file_single_molecule_sdf_unchanged_naming(preparer, fixtures_dir, tmp_path):
    """A single-molecule SDF through prepare_ligands_from_file() keeps the
    same id/filenames as prepare_ligand() — no "_1" suffix added."""
    sdf_file = fixtures_dir / "benzene.sdf"
    if not sdf_file.exists():
        pytest.skip("Fixture file not available")

    output_dir = tmp_path / "single_via_multi"
    results, errors = preparer.prepare_ligands_from_file(str(sdf_file), str(output_dir))

    assert errors == []
    assert len(results) == 1
    assert results[0]["id"] == "benzene"
    assert os.path.exists(results[0]["pdbqt_path"])


def test_prepare_ligands_from_file_multi_molecule_sdf(preparer, fixtures_dir, tmp_path):
    """A multi-molecule SDF expands into one prepared ligand per molecule,
    each with a unique id and output files."""
    sdf_file = fixtures_dir / "multi_ligand.sdf"
    if not sdf_file.exists():
        pytest.skip("Fixture file not available")

    output_dir = tmp_path / "multi_expand"
    results, errors = preparer.prepare_ligands_from_file(str(sdf_file), str(output_dir))

    assert errors == []
    assert len(results) == 3

    ids = [r["id"] for r in results]
    assert ids == ["multi_ligand_1", "multi_ligand_2", "multi_ligand_3"]

    pdbqt_paths = [r["pdbqt_path"] for r in results]
    assert len(set(pdbqt_paths)) == 3, "prepared ligands must have unique output files"
    for path in pdbqt_paths:
        assert os.path.exists(path)

    for i, r in enumerate(results, start=1):
        assert r["molecule_index"] == i
        assert r["molecule_count"] == 3
        assert r["source_file"] == str(sdf_file)

    # First record's title line is "benzene"; water.sdf's title line is
    # blank (name lives in an SD tag we don't read), so it falls back to None.
    assert results[0]["sdf_title"] == "benzene"
    assert results[1]["sdf_title"] is None
    assert results[2]["sdf_title"] == "methane"


def test_prepare_ligands_from_file_reports_an_unreadable_record_by_its_position(
        preparer, fixtures_dir, tmp_path):
    """A record RDKit cannot read is reported by its position in the file, and the records
    after it keep theirs: an id names the record it came from (the fixture's second record of
    three is the malformed one)."""
    sdf_file = fixtures_dir / "multi_ligand_with_unparseable.sdf"
    if not sdf_file.exists():
        pytest.skip("Fixture file not available")

    output_dir = tmp_path / "multi_with_garbage"
    results, errors = preparer.prepare_ligands_from_file(str(sdf_file), str(output_dir))

    assert [r["id"] for r in results] == [
        "multi_ligand_with_unparseable_1",
        "multi_ligand_with_unparseable_3",
    ]
    assert [r["molecule_index"] for r in results] == [1, 3]
    assert [r["molecule_count"] for r in results] == [3, 3]
    assert len(errors) == 1
    assert "molecule 2/3" in errors[0]["ligand"], errors


def test_prepare_ligands_from_file_partial_failure(preparer, fixtures_dir, tmp_path):
    """If one molecule fails during preparation, the others still succeed
    and the failure is reported with its position in the file."""
    sdf_file = fixtures_dir / "multi_ligand.sdf"
    if not sdf_file.exists():
        pytest.skip("Fixture file not available")

    output_dir = tmp_path / "multi_partial_fail"

    with patch.object(preparer, "_prepare_mol") as mock_prepare_mol:
        mock_prepare_mol.side_effect = [
            {"id": "multi_ligand_1"},
            RuntimeError("simulated preparation failure"),
            {"id": "multi_ligand_3"},
        ]
        results, errors = preparer.prepare_ligands_from_file(str(sdf_file), str(output_dir))

    assert len(results) == 2
    assert [r["id"] for r in results] == ["multi_ligand_1", "multi_ligand_3"]
    assert len(errors) == 1
    assert "molecule 2/3" in errors[0]["ligand"]
    assert "simulated preparation failure" in errors[0]["error"]


def test_prepare_ligands_multiple_with_multi_molecule_sdf(preparer, fixtures_dir, tmp_path):
    """The MCP-facing batch method expands multi-molecule SDFs too, while
    'total' keeps counting input files and 'total_ligands' reflects the
    post-expansion molecule count."""
    multi_file = fixtures_dir / "multi_ligand.sdf"
    benzene_file = fixtures_dir / "benzene.sdf"
    if not (multi_file.exists() and benzene_file.exists()):
        pytest.skip("Fixture files not available")

    output_dir = tmp_path / "batch_with_expansion"
    result = preparer.prepare_ligands(
        [str(multi_file), str(benzene_file)],
        str(output_dir),
    )

    assert result["status"] == "ok"
    assert result["total"] == 2  # input files
    assert result["total_ligands"] == 4  # 3 from multi_ligand.sdf + 1 from benzene.sdf
    assert result["successful"] == 4
    assert result["failed"] == 0
    assert len(result["prepared_ligands"]) == 4

    pdbqt_paths = [r["pdbqt_path"] for r in result["prepared_ligands"]]
    assert len(set(pdbqt_paths)) == 4, "no two prepared ligands may share an output file"


def test_count_rotatable_bonds_from_pdbqt(preparer, tmp_path):
    """Test extracting TORSDOF from PDBQT."""
    pdbqt_file = tmp_path / "test.pdbqt"
    pdbqt_file.write_text("ATOM      1  C   LIG A   1\nTORSDOF 5\n")
    
    count = preparer._count_rotatable_bonds_from_pdbqt(str(pdbqt_file))
    assert count == 5


def test_prepare_molecule_optimization(preparer):
    """Test molecule optimization."""
    mol = Chem.MolFromSmiles("CCCC")  # Butane - has rotatable bonds
    
    prepared = preparer.prepare_molecule(mol, optimize=True)
    
    assert prepared is not None
    assert prepared.GetNumConformers() == 1


def test_prepare_molecule_no_optimization(preparer):
    """Test molecule without optimization."""
    mol = Chem.MolFromSmiles("C")
    
    prepared = preparer.prepare_molecule(mol, optimize=False, generate_3d=True)
    
    assert prepared is not None


@pytest.mark.parametrize("ph", [5.0, 7.4, 9.0])
def test_prepare_molecule_different_ph(preparer, ph):
    """Test preparation at different pH values."""
    mol = Chem.MolFromSmiles("CC(=O)O")  # Acetic acid

    prepared = preparer.prepare_molecule(mol, ph=ph)

    assert prepared is not None
    # Note: Current implementation doesn't actually change protonation by pH
    # For full pH-dependent protonation, tools like Dimorphite-DL would be needed


# ---------------------------------------------------------------------------
# Meeko conversion tests (A1) — meeko module is injected via sys.modules
# ---------------------------------------------------------------------------

def _make_mock_meeko(rotatable_bonds=None):
    """Build a minimal mock meeko module for convert_to_pdbqt_meeko tests."""
    mock_meeko = MagicMock()
    mock_setup = MagicMock()
    if rotatable_bonds is not None:
        mock_setup.rotatable_bonds = rotatable_bonds
    else:
        mock_setup.rotatable_bonds = []
    mock_meeko.MoleculePreparation.return_value.prepare.return_value = [mock_setup]
    # The real `write_string` returns `(text, success, error)`; a fake returning a bare
    # string would hide a refused ligand written as a 0-byte 'success'. TORSDOF is in
    # the text because that is where the torsion count is read from.
    mock_meeko.PDBQTWriterLegacy.write_string.return_value = (
        f"REMARK MEEKO OUTPUT\nATOM...\nTORSDOF {len(mock_setup.rotatable_bonds)}\n",
        True,
        "",
    )
    return mock_meeko


def _minimal_pdb(path: Path) -> None:
    path.write_text(
        "ATOM      1  CA  ALA A   1       1.000   2.000   3.000  1.00  0.00           C\nEND\n"
    )


def test_convert_to_pdbqt_meeko_success(preparer, tmp_path):
    """Happy path: meeko path writes PDBQT and reports method='meeko'."""
    pdb_path = tmp_path / "lig.pdb"
    _minimal_pdb(pdb_path)
    output_path = str(tmp_path / "lig.pdbqt")

    with patch.dict(sys.modules, {"meeko": _make_mock_meeko(rotatable_bonds=[])}):
        result = preparer.convert_to_pdbqt_meeko(str(pdb_path), output_path)

    assert result["method"] == "meeko"
    assert result["rotatable_bonds"] == 0
    assert os.path.exists(output_path)


def test_a_failed_hydrogen_completion_is_reported_not_swallowed(preparer, tmp_path):
    """A read-back PDB with implicit hydrogens gets them made explicit before Meeko. When
    that fails, the PDBQT is still written -- but the result must say its hydrogens may be
    incomplete, rather than logging it at debug level only."""
    pdb_path = tmp_path / "lig.pdb"
    pdb_path.write_text(
        "HETATM    1  C   LIG A   1       0.000   0.000   0.000  1.00  0.00           C\nEND\n"
    )
    output_path = str(tmp_path / "lig.pdbqt")

    with patch.dict(sys.modules, {"meeko": _make_mock_meeko(rotatable_bonds=[])}), \
            patch("services.ligand_preparer.Chem.AddHs", side_effect=RuntimeError("valence")):
        result = preparer.convert_to_pdbqt_meeko(str(pdb_path), output_path)

    assert any("hydrogen" in w and "valence" in w for w in result.get("warnings", []))


def test_convert_to_pdbqt_meeko_reports_rotatable_bonds(preparer, tmp_path):
    """Rotatable bond count from setup should appear in the result dict."""
    pdb_path = tmp_path / "lig.pdb"
    _minimal_pdb(pdb_path)
    output_path = str(tmp_path / "lig.pdbqt")

    with patch.dict(sys.modules, {"meeko": _make_mock_meeko(rotatable_bonds=[1, 2, 3])}):
        result = preparer.convert_to_pdbqt_meeko(str(pdb_path), output_path)

    assert result["rotatable_bonds"] == 3


def test_convert_to_pdbqt_meeko_reports_an_unknown_torsion_count_as_none(preparer, tmp_path):
    """A PDBQT with no TORSDOF line tells us nothing about the torsion count, so the count
    is None. It used to be 0, which is indistinguishable from a genuinely rigid ligand."""
    pdb_path = tmp_path / "lig.pdb"
    _minimal_pdb(pdb_path)
    output_path = str(tmp_path / "lig.pdbqt")

    mock_meeko = _make_mock_meeko()
    mock_meeko.PDBQTWriterLegacy.write_string.return_value = (
        "REMARK MEEKO OUTPUT\nATOM...\n", True, ""
    )

    with patch.dict(sys.modules, {"meeko": mock_meeko}):
        result = preparer.convert_to_pdbqt_meeko(str(pdb_path), output_path)

    assert result["rotatable_bonds"] is None


@pytest.mark.parametrize(
    "triple, expected",
    [
        (("", False, "atom number 4 has None type"), "atom number 4 has None type"),
        (("", True, ""), "empty PDBQT"),
    ],
    ids=["success-false", "empty-text"],
)
def test_convert_to_pdbqt_meeko_refuses_both_failure_shapes(
    preparer, tmp_path, triple, expected
):
    """R0-2: only `[0]` of the triple was read, so a refusal became a 0-byte file reported
    as prepared. Both shapes are failures now, and neither leaves a file behind."""
    pdb_path = tmp_path / "lig.pdb"
    _minimal_pdb(pdb_path)
    output_path = tmp_path / "lig.pdbqt"

    mock_meeko = _make_mock_meeko()
    mock_meeko.PDBQTWriterLegacy.write_string.return_value = triple

    with patch.dict(sys.modules, {"meeko": mock_meeko}):
        with pytest.raises(ValueError, match=expected):
            preparer.convert_to_pdbqt_meeko(str(pdb_path), str(output_path))

    assert not output_path.exists()


def test_convert_to_pdbqt_meeko_falls_back_to_obabel_on_import_error(preparer, tmp_path):
    """ImportError from meeko should trigger the obabel fallback path."""
    pdb_path = tmp_path / "lig.pdb"
    _minimal_pdb(pdb_path)
    output_path = str(tmp_path / "lig.pdbqt")

    with patch.dict(sys.modules, {"meeko": None}):
        with patch.object(preparer, "convert_to_pdbqt_obabel", return_value={"method": "obabel"}) as mock_ob:
            result = preparer.convert_to_pdbqt_meeko(str(pdb_path), output_path)

    assert mock_ob.call_args.args == (str(pdb_path), output_path)
    # The fallback is labelled: the result must be able to say why Meeko did not run.
    assert "Meeko is not available" in mock_ob.call_args.kwargs["fallback_reason"]
    assert result["method"] == "obabel"


# ---------------------------------------------------------------------------
# Docked-pose -> SDF conversion tests (for the 3Dmol.js viewer)
# ---------------------------------------------------------------------------

def _make_docked_pose_pdbqt(tmp_path: Path, n_poses: int = 2) -> Path:
    """Build a realistic multi-MODEL docked-pose PDBQT: a real Meeko-prepared
    single-pose PDBQT (with its REMARK SMILES header, needed for the bond-order
    round trip), duplicated into MODEL/ENDMDL blocks the way Vina/Moldina wrap
    each pose in their docked-output file."""
    from meeko import MoleculePreparation, PDBQTWriterLegacy
    from rdkit.Chem import AllChem

    mol = Chem.MolFromSmiles("CCO")
    mol = Chem.AddHs(mol)
    AllChem.EmbedMolecule(mol, randomSeed=42)
    mol.GetConformer().Set3D(True)

    setups = MoleculePreparation().prepare(mol)
    pdbqt_string = PDBQTWriterLegacy.write_string(setups[0])
    if isinstance(pdbqt_string, tuple):
        pdbqt_string = pdbqt_string[0]
    pose_lines = pdbqt_string.strip("\n").split("\n")

    blocks = []
    for i in range(1, n_poses + 1):
        blocks.append("\n".join([f"MODEL {i}"] + pose_lines + ["ENDMDL"]))

    pose_path = tmp_path / "ethanol_out.pdbqt"
    pose_path.write_text("\n".join(blocks) + "\n")
    return pose_path


def test_convert_docked_poses_meeko_round_trip(preparer, tmp_path):
    """Real (non-mocked) PDBQT -> RDKit round trip for a 2-pose docked ligand,
    writing all default formats (sdf, pdb, mol2) from a single parse: bond
    orders must be restored (not just atom positions), each pose's
    affinity/RMSD from the docking log must land on its SDF record, and the
    PDB/MOL2 outputs must contain one record per pose too."""
    pytest.importorskip("meeko")
    pose_path = _make_docked_pose_pdbqt(tmp_path, n_poses=2)

    pose_results = [{
        "ligand_id": "ethanol",
        "output_path": str(pose_path),
        "modes": [
            {"mode": 1, "affinity": -5.1, "rmsd_lb": 0.0, "rmsd_ub": 0.0},
            {"mode": 2, "affinity": -4.8, "rmsd_lb": 1.2, "rmsd_ub": 2.3},
        ],
    }]

    result = preparer.convert_docked_poses(pose_results, str(tmp_path / "viz"))

    assert result["status"] == "ok"
    assert result["errors"] == []
    assert len(result["converted"]) == 1
    entry = result["converted"][0]
    assert entry["ligand_id"] == "ethanol"
    assert entry["conversion_method"] == "meeko"
    assert entry["num_poses"] == 2
    assert os.path.exists(entry["sdf_path"])
    assert os.path.exists(entry["pdb_path"])
    assert os.path.exists(entry["mol2_path"])

    mols = [m for m in Chem.SDMolSupplier(entry["sdf_path"]) if m is not None]
    assert len(mols) == 2

    # Bond orders restored via the embedded REMARK SMILES -- ethanol (C-C-O)
    # has 2 heavy-atom bonds; a plain distance-based reader wouldn't reliably
    # recover this from a PDBQT alone.
    assert mols[0].GetNumBonds() >= 2
    assert mols[0].GetProp("mode_index") == "1"
    assert mols[0].GetProp("affinity") == "-5.1"
    assert mols[1].GetProp("mode_index") == "2"
    assert mols[1].GetProp("affinity") == "-4.8"
    assert mols[1].GetProp("rmsd_lb") == "1.2"
    assert mols[1].GetProp("rmsd_ub") == "2.3"

    pdb_text = Path(entry["pdb_path"]).read_text()
    assert pdb_text.count("MODEL") == 2
    assert pdb_text.count("ENDMDL") == 2

    mol2_text = Path(entry["mol2_path"]).read_text()
    assert mol2_text.count("@<TRIPOS>MOLECULE") == 2


def test_convert_docked_poses_only_requested_formats_are_written(preparer, tmp_path):
    """A caller asking for a subset of formats shouldn't get the others."""
    pytest.importorskip("meeko")
    pose_path = _make_docked_pose_pdbqt(tmp_path, n_poses=1)
    pose_results = [{"ligand_id": "ethanol", "output_path": str(pose_path), "modes": []}]

    result = preparer.convert_docked_poses(pose_results, str(tmp_path / "viz"), formats=("pdb",))

    entry = result["converted"][0]
    assert "pdb_path" in entry
    assert "sdf_path" not in entry
    assert "mol2_path" not in entry
    # No stray temp SDF left behind in the output dir either.
    assert list((tmp_path / "viz").glob("*.sdf")) == []


def test_convert_docked_poses_mol2_derived_from_sdf_not_pdbqt(preparer, tmp_path):
    """MOL2 must be converted from the SDF this call just wrote (which
    carries Meeko's restored bond orders), not straight from the PDBQT
    (which would lose them to OpenBabel's weaker geometry-based guess)."""
    pytest.importorskip("meeko")
    pose_path = _make_docked_pose_pdbqt(tmp_path, n_poses=1)
    pose_results = [{"ligand_id": "ethanol", "output_path": str(pose_path), "modes": []}]

    real_run = subprocess.run
    obabel_calls = []

    def spy_run(cmd, *args, **kwargs):
        if cmd[0] == "obabel":
            obabel_calls.append(cmd)
        return real_run(cmd, *args, **kwargs)

    with patch("services.ligand_preparer.subprocess.run", side_effect=spy_run):
        result = preparer.convert_docked_poses(
            pose_results, str(tmp_path / "viz"), formats=("sdf", "mol2")
        )

    assert result["status"] == "ok"
    assert len(obabel_calls) == 1
    cmd = obabel_calls[0]
    assert cmd[1].endswith(".sdf"), f"obabel should convert from the SDF, not the PDBQT: {cmd}"
    assert cmd[1] != str(pose_path)


def test_convert_docked_poses_falls_back_to_obabel_on_meeko_failure(preparer, tmp_path):
    """A ligand Meeko can't round-trip (e.g. no REMARK SMILES) should still
    produce usable (lower-fidelity) files via the OpenBabel fallback rather
    than dropping the ligand from the viewer/downloads entirely."""
    pose_path = tmp_path / "bad_out.pdbqt"
    pose_path.write_text(
        "MODEL 1\nATOM      1  C   LIG A   1       0.000   0.000   0.000  1.00  0.00     0.000 C\nENDMDL\n"
    )
    pose_results = [{"ligand_id": "bad", "output_path": str(pose_path), "modes": []}]

    with patch.object(preparer, "_write_poses_meeko", side_effect=ValueError("no SMILES")):
        with patch.object(preparer, "_write_poses_obabel", return_value="openbabel") as mock_ob:
            result = preparer.convert_docked_poses(pose_results, str(tmp_path / "viz"))

    mock_ob.assert_called_once()
    called_output_paths = mock_ob.call_args[0][1]
    assert set(called_output_paths) == {"sdf", "pdb", "mol2"}
    assert result["status"] == "ok"
    assert result["converted"][0]["conversion_method"] == "openbabel"


def test_convert_docked_poses_records_error_when_both_conversions_fail(preparer, tmp_path):
    pose_path = tmp_path / "bad_out.pdbqt"
    pose_path.write_text(
        "MODEL 1\nATOM      1  C   LIG A   1       0.000   0.000   0.000  1.00  0.00     0.000 C\nENDMDL\n"
    )
    pose_results = [{"ligand_id": "bad", "output_path": str(pose_path), "modes": []}]

    with patch.object(preparer, "_write_poses_meeko", side_effect=ValueError("no SMILES")):
        with patch.object(preparer, "_write_poses_obabel", side_effect=RuntimeError("obabel missing")):
            result = preparer.convert_docked_poses(pose_results, str(tmp_path / "viz"))

    assert result["status"] == "failed"
    assert result["converted"] == []
    assert len(result["errors"]) == 1
    assert result["errors"][0]["ligand_id"] == "bad"


def test_convert_docked_poses_names_a_pose_file_it_cannot_read(preparer, tmp_path):
    """R0-76: both shapes were a bare `continue` with an empty `errors`, so a job whose
    docked poses never reached the viewer still reported itself without a word about them."""
    missing = tmp_path / "nope.pdbqt"
    pose_results = [
        {"ligand_id": "no_path", "output_path": None, "modes": []},
        {"ligand_id": "missing_file", "output_path": str(missing), "modes": []},
    ]

    result = preparer.convert_docked_poses(pose_results, str(tmp_path / "viz"))

    assert result["converted"] == []
    assert result["status"] == "failed"
    assert {error["ligand_id"] for error in result["errors"]} == {"no_path", "missing_file"}
    assert str(missing) in result["errors"][1]["error"]
    for error in result["errors"]:
        assert error["error"].strip()


def _pose_without_meeko_smiles(tmp_path: Path, n_poses: int = 2) -> Path:
    """A real docked-pose PDBQT whose REMARK SMILES lines are gone, as from a
    ligand not prepared by Meeko: Meeko's round trip really fails on it."""
    pose_path = _make_docked_pose_pdbqt(tmp_path, n_poses=n_poses)
    lines = [l for l in pose_path.read_text().splitlines() if not l.startswith("REMARK SMILES")]
    pose_path.write_text("\n".join(lines) + "\n")
    return pose_path


def test_convert_docked_poses_openbabel_fallback_writes_every_format(preparer, tmp_path):
    """No mocks: Meeko refuses the pose, and the real obabel writes all three
    formats, one file per format, every pose in each."""
    pytest.importorskip("meeko")
    if shutil.which("obabel") is None:
        pytest.skip("OpenBabel (obabel) is not installed")
    pose_path = _pose_without_meeko_smiles(tmp_path, n_poses=2)
    pose_results = [{"ligand_id": "ethanol", "output_path": str(pose_path), "modes": []}]

    real_run = subprocess.run
    obabel_calls = []

    def spy_run(cmd, *args, **kwargs):
        if cmd[0] == "obabel":
            obabel_calls.append(cmd)
        return real_run(cmd, *args, **kwargs)

    with patch("services.ligand_preparer.subprocess.run", side_effect=spy_run):
        result = preparer.convert_docked_poses(pose_results, str(tmp_path / "viz"))

    assert result["status"] == "ok", result
    assert result["errors"] == []
    entry = result["converted"][0]
    assert entry["conversion_method"] == "openbabel"
    assert entry["num_poses"] is None  # no per-pose scores were passed
    # Each format converted straight from the docked PDBQT.
    assert [c[1] for c in obabel_calls] == [str(pose_path)] * 3
    viz = tmp_path / "viz"
    assert entry["sdf_path"] == str(viz / "ethanol_poses.sdf")
    assert entry["pdb_path"] == str(viz / "ethanol_poses.pdb")
    assert entry["mol2_path"] == str(viz / "ethanol_poses.mol2")
    assert Path(entry["sdf_path"]).read_text().count("$$$$") == 2
    assert Path(entry["mol2_path"]).read_text().count("@<TRIPOS>MOLECULE") == 2
    assert Path(entry["pdb_path"]).read_text().count("MODEL") >= 2


def test_convert_docked_poses_openbabel_exit_zero_without_a_file_is_a_failure(preparer, tmp_path):
    """obabel can exit 0 having written nothing (e.g. 0 molecules converted):
    that ligand is reported as failed, not as converted."""
    pose_path = tmp_path / "bad_out.pdbqt"
    pose_path.write_text("MODEL 1\nENDMDL\n")
    pose_results = [{"ligand_id": "bad", "output_path": str(pose_path), "modes": []}]

    silent = Mock(returncode=0, stdout="", stderr="0 molecules converted\n")
    with patch.object(preparer, "_write_poses_meeko", side_effect=ValueError("no SMILES")):
        with patch("services.ligand_preparer.subprocess.run", return_value=silent):
            result = preparer.convert_docked_poses(pose_results, str(tmp_path / "viz"))

    assert result["status"] == "failed"
    assert result["converted"] == []
    assert result["errors"] == [{
        "ligand_id": "bad",
        "error": "OpenBabel pose conversion to sdf failed (exit 0): 0 molecules converted\n",
    }]


# ---------------------------------------------------------------------------
# Already-prepared .pdbqt ligands
# ---------------------------------------------------------------------------

# Shaped like a Meeko-written ligand: REMARK SMILES, a torsion tree, TORSDOF.
LIGAND_PDBQT = """REMARK SMILES CCO
REMARK SMILES IDX 1 1 2 2 3 3
ROOT
ATOM      1  C   UNL     1       0.000   0.000   0.000  1.00  0.00    +0.000 C
ATOM      2  C   UNL     1       1.500   0.000   0.000  1.00  0.00    +0.000 C
ENDROOT
BRANCH   2   3
ATOM      3  O   UNL     1       2.000   1.400   0.000  1.00  0.00    -0.300 OA
ENDBRANCH   2   3
TORSDOF 1
"""

RECEPTOR_PDBQT = (
    "ATOM      1  N   ASP A   1      37.433  20.702  -4.362  1.00  0.00    +0.000 NA\n"
    "ATOM      2  CA  ASP A   1      37.801  19.271  -4.257  1.00  0.00    +0.000 C\n"
)


def _write(path, text):
    path.write_text(text)
    return str(path)


def test_pdbqt_ligand_is_used_as_is(preparer, tmp_path):
    (tmp_path / "in").mkdir()
    src = _write(tmp_path / "in" / "ethanol.pdbqt", LIGAND_PDBQT)
    out_dir = tmp_path / "prepared"

    with patch.object(preparer, "prepare_molecule") as rdkit_step:
        result = preparer.prepare_ligands([src], output_dir=str(out_dir))

    rdkit_step.assert_not_called()
    assert result["status"] == "ok"
    assert result["errors"] == []
    lig = result["prepared_ligands"][0]
    assert lig["id"] == "ethanol"
    assert lig["conversion_method"] == "provided"
    assert lig["pdb_path"] is None
    assert lig["rotatable_bonds"] == 1
    assert lig["pdbqt_path"] == str(out_dir / "ethanol.pdbqt")
    assert (out_dir / "ethanol.pdbqt").read_text() == LIGAND_PDBQT


def test_pdbqt_ligand_already_in_the_output_dir_is_not_copied_onto_itself(preparer, tmp_path):
    src = _write(tmp_path / "ethanol.pdbqt", LIGAND_PDBQT)

    result = preparer.prepare_ligands([src], output_dir=str(tmp_path))

    assert result["errors"] == []
    assert result["prepared_ligands"][0]["pdbqt_path"] == src
    assert (tmp_path / "ethanol.pdbqt").read_text() == LIGAND_PDBQT


def test_pdbqt_with_several_models_is_refused(preparer, tmp_path):
    src = _write(
        tmp_path / "poses.pdbqt",
        f"MODEL 1\n{LIGAND_PDBQT}ENDMDL\nMODEL 2\n{LIGAND_PDBQT}ENDMDL\n",
    )

    result = preparer.prepare_ligands([src], output_dir=str(tmp_path / "prepared"))

    assert result["status"] == "failed"
    assert result["prepared_ligands"] == []
    assert "contains 2 poses" in result["errors"][0]["error"]


def test_receptor_pdbqt_is_refused_as_a_ligand(preparer, tmp_path):
    src = _write(tmp_path / "receptor.pdbqt", RECEPTOR_PDBQT)

    result = preparer.prepare_ligands([src], output_dir=str(tmp_path / "prepared"))

    assert result["prepared_ligands"] == []
    assert "not a ligand PDBQT" in result["errors"][0]["error"]


def test_pdbqt_and_sdf_ligands_prepare_together(preparer, tmp_path, fixtures_dir):
    sdf = tmp_path / "benzene.sdf"
    sdf.write_bytes((fixtures_dir / "benzene.sdf").read_bytes())
    pdbqt = _write(tmp_path / "ethanol.pdbqt", LIGAND_PDBQT)

    result = preparer.prepare_ligands([str(sdf), pdbqt], output_dir=str(tmp_path / "prepared"))

    assert result["errors"] == []
    assert [lig["id"] for lig in result["prepared_ligands"]] == ["benzene", "ethanol"]
    assert result["prepared_ligands"][1]["conversion_method"] == "provided"


def test_same_named_sdf_and_pdbqt_do_not_overwrite_each_other(preparer, tmp_path, fixtures_dir):
    sdf = tmp_path / "lig.sdf"
    sdf.write_bytes((fixtures_dir / "benzene.sdf").read_bytes())
    pdbqt = _write(tmp_path / "lig.pdbqt", LIGAND_PDBQT)
    out_dir = tmp_path / "prepared"

    result = preparer.prepare_ligands([str(sdf), pdbqt], output_dir=str(out_dir))

    assert [lig["input_path"] for lig in result["prepared_ligands"]] == [str(sdf)]
    assert result["failed"] == 1
    assert "would overwrite the prepared ligand" in result["errors"][0]["error"]
    # The first ligand's prepared file is the one on disk.
    assert (out_dir / "lig.pdbqt").read_text() != LIGAND_PDBQT


@pytest.mark.parametrize("bad_id", [None, "", ".", ".."], ids=["none", "empty", "dot", "dotdot"])
def test_convert_docked_poses_names_an_unusable_ligand_id_and_keeps_the_others(
    preparer, tmp_path, bad_id
):
    """An id that cannot become a file name is one entry's problem: the others' poses must
    still be converted, not lost with the whole call."""
    good = tmp_path / "GOOD_out.pdbqt"
    good.write_text(
        "MODEL 1\nATOM      1  C   LIG A   1       0.000   0.000   0.000  1.00  0.00     0.000 C\nENDMDL\n"
    )
    bad = tmp_path / "BAD_out.pdbqt"
    bad.write_text(good.read_text())
    pose_results = [
        {"ligand_id": bad_id, "output_path": str(bad), "modes": []},
        {"ligand_id": "GOOD", "output_path": str(good), "modes": []},
    ]

    with patch.object(preparer, "_write_poses_meeko", return_value="meeko"):
        result = preparer.convert_docked_poses(pose_results, str(tmp_path / "viz"))

    assert [entry["ligand_id"] for entry in result["converted"]] == ["GOOD"]
    assert len(result["errors"]) == 1
    assert result["errors"][0]["ligand_id"] == bad_id
    assert "file name" in result["errors"][0]["error"]


def _mol_file(path: Path, smiles: str = "CCO") -> str:
    from rdkit.Chem import AllChem
    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    AllChem.EmbedMolecule(mol, randomSeed=1)
    path.parent.mkdir(parents=True, exist_ok=True)
    Chem.MolToMolFile(mol, str(path))
    return str(path)


def test_a_mol_file_is_prepared_under_its_own_name(preparer, tmp_path):
    result = preparer.prepare_ligands([_mol_file(tmp_path / "ethanol.mol")], output_dir=str(tmp_path / "out"))

    assert result["errors"] == []
    assert [lig["id"] for lig in result["prepared_ligands"]] == ["ethanol"]
    assert (tmp_path / "out" / "ethanol.pdbqt").exists()


def test_same_named_mol_files_do_not_overwrite_each_other(preparer, tmp_path):
    first, second = (_mol_file(tmp_path / folder / "lig.mol", smiles) for folder, smiles in (("a", "CCO"), ("b", "CCN")))

    result = preparer.prepare_ligands([first, second], output_dir=str(tmp_path / "out"))

    assert [lig["input_path"] for lig in result["prepared_ligands"]] == [first]
    assert "would overwrite the prepared ligand" in result["errors"][0]["error"]


def test_a_record_of_a_many_molecule_sdf_does_not_overwrite_another_files_ligand(preparer, tmp_path, fixtures_dir):
    """`multi_ligand.sdf`'s first record is prepared as `multi_ligand_1`, the other file's own name."""
    other = _mol_file(tmp_path / "multi_ligand_1.mol")

    result = preparer.prepare_ligands([other, str(fixtures_dir / "multi_ligand.sdf")], output_dir=str(tmp_path / "out"))

    assert [lig["id"] for lig in result["prepared_ligands"]] == ["multi_ligand_1", "multi_ligand_2", "multi_ligand_3"]
    assert result["prepared_ligands"][0]["input_path"] == other
    assert len(result["errors"]) == 1 and "would overwrite" in result["errors"][0]["error"]


def test_a_pose_file_neither_converter_reads_does_not_stop_the_poses_after_it(preparer, tmp_path):
    bad, good = (_write(tmp_path / f"{name}_out.pdbqt", LIGAND_PDBQT) for name in ("BAD", "GOOD"))
    pose_results = [{"ligand_id": "BAD", "output_path": bad, "modes": []},
                    {"ligand_id": "GOOD", "output_path": good, "modes": []}]

    with patch.object(preparer, "_write_poses_meeko", side_effect=[RuntimeError("no SMILES"), "meeko"]), \
            patch.object(preparer, "_write_poses_obabel", side_effect=RuntimeError("cannot read")):
        result = preparer.convert_docked_poses(pose_results, str(tmp_path / "viz"))

    assert [entry["ligand_id"] for entry in result["converted"]] == ["GOOD"]
    assert [error["ligand_id"] for error in result["errors"]] == ["BAD"]
