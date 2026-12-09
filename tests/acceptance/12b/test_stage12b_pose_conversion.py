"""Stage 12b, EC6: `convert_docked_poses` on a co-docked pose file writes
`complex_2xATP_poses.{sdf,pdb,mol2}` in which every pose record holds both copies.

Chemistry tier (RDKit, Meeko and Open Babel live only in the preparer images); skipped on the
host:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-ligand-preparer:<tag> python -m pytest \
      tests/acceptance/12b/test_stage12b_pose_conversion.py -p no:cacheprovider --fail-on-skip

The pose file is built here rather than committed as a binary fixture: Meeko writes each copy's
`REMARK SMILES` header itself, which is what the round trip reads, and the shape (one
`ROOT`/`TORSDOF` block per copy inside every `MODEL`) is the shape measured on Moldina's real
two-copy output on 2026-12-09 (design, Approach).
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("rdkit")
pytest.importorskip("meeko")

from rdkit import Chem  # noqa: E402

from services.ligand_preparer import LigandPreparer  # noqa: E402

pytestmark = pytest.mark.acceptance

ASSEMBLY = "complex_2xATP"


@pytest.fixture
def preparer(tmp_path):
    return LigandPreparer(cache_dir=str(tmp_path / "cache"))


def _ligand_block() -> list[str]:
    """One prepared ligand's PDBQT lines, Meeko's own output (with its `REMARK SMILES`)."""
    from meeko import MoleculePreparation, PDBQTWriterLegacy
    from rdkit.Chem import AllChem

    mol = Chem.AddHs(Chem.MolFromSmiles("CCO"))
    AllChem.EmbedMolecule(mol, randomSeed=42)
    mol.GetConformer().Set3D(True)
    written = PDBQTWriterLegacy.write_string(MoleculePreparation().prepare(mol)[0])
    text = written[0] if isinstance(written, tuple) else written
    return text.strip("\n").split("\n")


def _shifted(lines: list[str], serial_offset: int, dx: float) -> list[str]:
    """The same block with its atom serials continued and its copy moved along x."""
    out = []
    for line in lines:
        if line.startswith(("ATOM", "HETATM")):
            serial = int(line[6:11]) + serial_offset
            x = float(line[30:38]) + dx
            line = f"{line[:6]}{serial:>5}{line[11:30]}{x:8.3f}{line[38:]}"
        out.append(line)
    return out


def co_docked_pose_file(path: Path, copies: int = 2, poses: int = 3) -> Path:
    """A docked-pose PDBQT whose every `MODEL` holds *copies* ligand blocks, 8 A apart."""
    block = _ligand_block()
    atoms = sum(1 for line in block if line.startswith(("ATOM", "HETATM")))
    models = []
    for mode in range(1, poses + 1):
        body = [f"MODEL {mode}", f"REMARK VINA RESULT:    {-4.0 - mode:.3f}      0.000      0.000"]
        for copy in range(copies):
            body += _shifted(block, copy * atoms, copy * 8.0)
        models.append("\n".join(body + ["ENDMDL"]))
    path.write_text("\n".join(models) + "\n", encoding="utf-8")
    return path


def pose_result(path: Path, poses: int = 3, ligand_id: str = ASSEMBLY) -> list[dict]:
    """The dock result entry of a co-dock call, as `moldina-runner` reports it."""
    return [{
        "ligand_id": ligand_id,
        "ligand_ids": ["ATP", "ATP"],
        "co_dock": True,
        "affinity_scope": "assembly",
        "output_path": str(path),
        "modes": [{"mode": index, "affinity": -4.0 - index, "rmsd_lb": 0.0, "rmsd_ub": index + 0.3}
                  for index in range(1, poses + 1)],
    }]


def _records(sdf_path: str) -> list:
    return [mol for mol in Chem.SDMolSupplier(sdf_path, removeHs=False) if mol is not None]


def test_every_pose_record_holds_both_copies(preparer, tmp_path):
    """EC6: "every pose record holds both copies (two fragments, one record per mode)"."""
    pose = co_docked_pose_file(tmp_path / f"{ASSEMBLY}_out.pdbqt")
    output = tmp_path / "viz"

    result = preparer.convert_docked_poses(pose_result(pose), str(output))

    assert result["status"] == "ok" and result["errors"] == []
    [entry] = result["converted"]
    assert entry["ligand_id"] == ASSEMBLY and entry["conversion_method"] == "meeko"
    records = _records(entry["sdf_path"])
    assert len(records) == 3, "one record per mode"
    for record in records:
        assert len(Chem.GetMolFrags(record)) == 2, "both copies in the one record"
    single = len(Chem.AddHs(Chem.MolFromSmiles("CCO")).GetAtoms())
    assert all(record.GetNumAtoms() == 2 * single for record in records)


def test_the_files_are_named_for_the_assembly(preparer, tmp_path):
    """EC6: "writes `complex_2xATP_poses.{sdf,pdb,mol2}`"."""
    pose = co_docked_pose_file(tmp_path / f"{ASSEMBLY}_out.pdbqt")
    output = tmp_path / "viz"

    result = preparer.convert_docked_poses(pose_result(pose), str(output))

    [entry] = result["converted"]
    for fmt in ("sdf", "pdb", "mol2"):
        assert Path(entry[f"{fmt}_path"]).name == f"{ASSEMBLY}_poses.{fmt}"
        assert Path(entry[f"{fmt}_path"]).exists()
    assert sorted(p.name for p in output.iterdir()) == [
        f"{ASSEMBLY}_poses.mol2", f"{ASSEMBLY}_poses.pdb", f"{ASSEMBLY}_poses.sdf"
    ]


def test_each_record_keeps_its_own_affinity(preparer, tmp_path):
    """EC1 and EC6: one affinity per mode for the whole assembly, in pose order."""
    pose = co_docked_pose_file(tmp_path / f"{ASSEMBLY}_out.pdbqt")

    result = preparer.convert_docked_poses(pose_result(pose), str(tmp_path / "viz"))

    affinities = [float(record.GetProp("affinity")) for record in _records(result["converted"][0]["sdf_path"])]
    assert affinities == [-5.0, -6.0, -7.0]


def test_every_copy_reaches_the_pdb_file(preparer, tmp_path):
    """EC6 for the viewer's other format: each `MODEL` of the PDB holds both copies' atoms."""
    pose = co_docked_pose_file(tmp_path / f"{ASSEMBLY}_out.pdbqt")

    result = preparer.convert_docked_poses(pose_result(pose), str(tmp_path / "viz"))

    text = Path(result["converted"][0]["pdb_path"]).read_text(encoding="utf-8")
    models = [block for block in text.split("MODEL") if "ATOM" in block or "HETATM" in block]
    assert len(models) == 3
    single = len(Chem.AddHs(Chem.MolFromSmiles("CCO")).GetAtoms())
    for block in models:
        assert sum(1 for line in block.splitlines() if line.startswith(("ATOM", "HETATM"))) == 2 * single


def test_the_openbabel_fallback_still_writes_every_copy(preparer, tmp_path):
    """EC6: "and the OpenBabel fallback" -- a co-docked file Meeko cannot round-trip (no
    `REMARK SMILES`, e.g. a ligand prepared elsewhere) still converts, with both copies."""
    pose = co_docked_pose_file(tmp_path / f"{ASSEMBLY}_out.pdbqt")
    kept = [line for line in pose.read_text(encoding="utf-8").splitlines()
            if not line.startswith("REMARK SMILES")]
    pose.write_text("\n".join(kept) + "\n", encoding="utf-8")

    result = preparer.convert_docked_poses(pose_result(pose), str(tmp_path / "viz"))

    [entry] = result["converted"]
    assert entry["conversion_method"] == "openbabel" and result["errors"] == []
    assert Path(entry["sdf_path"]).name == f"{ASSEMBLY}_poses.sdf"
    records = _records(entry["sdf_path"])
    assert records, "the fallback wrote readable records"
    heavy = Chem.MolFromSmiles("CCO").GetNumAtoms()
    assert all(record.GetNumAtoms() >= 2 * heavy for record in records)


def test_four_copies_convert_too(preparer, tmp_path):
    """EC4 and EC6 at the cap: the largest assembly the runner allows (MAX_CO_DOCK_LIGANDS
    defaults to 4) still converts, with one record holding every copy."""
    assembly = "complex_4xATP"
    pose = co_docked_pose_file(tmp_path / f"{assembly}_out.pdbqt", copies=4, poses=1)

    result = preparer.convert_docked_poses(pose_result(pose, poses=1, ligand_id=assembly), str(tmp_path / "viz"))

    [entry] = result["converted"]
    [record] = _records(entry["sdf_path"])
    assert len(Chem.GetMolFrags(record)) == 4
