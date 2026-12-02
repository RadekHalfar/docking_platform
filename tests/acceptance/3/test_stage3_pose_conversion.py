"""Stage 3 acceptance — `convert_docked_poses`: no leaks, no silent skips (EC4, EC8).

Chemistry tier, run in the ligand-preparer image with the rest of the chemistry set (see
`test_stage3_ligand_chemistry.py`'s header for the command).

The pose file is a real Meeko-written ligand PDBQT wrapped in `MODEL`/`ENDMDL` blocks, the
way Vina and Moldina write a docked ligand, so the Meeko round trip really runs.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("rdkit")
pytest.importorskip("meeko")

from stage3_support import (  # noqa: E402
    OBABEL_FAILING,
    fake_obabel,
    open_descriptor_count,
    preparer,
)

pytestmark = pytest.mark.acceptance


def docked_pose_file(path: Path, poses: int = 2) -> Path:
    """A multi-`MODEL` docked-pose PDBQT of ethanol, with Meeko's `REMARK SMILES` header."""
    from meeko import MoleculePreparation, PDBQTWriterLegacy
    from rdkit import Chem
    from rdkit.Chem import AllChem

    mol = Chem.AddHs(Chem.MolFromSmiles("CCO"))
    AllChem.EmbedMolecule(mol, randomSeed=42)
    mol.GetConformer().Set3D(True)
    written = PDBQTWriterLegacy.write_string(MoleculePreparation().prepare(mol)[0])
    text = written[0] if isinstance(written, tuple) else written
    lines = text.strip("\n").split("\n")

    blocks = [
        "\n".join([f"MODEL {index}"] + lines + ["ENDMDL"])
        for index in range(1, poses + 1)
    ]
    path.write_text("\n".join(blocks) + "\n", encoding="utf-8")
    return path


def pose_entry(path, ligand_id="ethanol", poses=2):
    return {
        "ligand_id": ligand_id,
        "output_path": str(path) if path else None,
        "modes": [
            {"mode": index, "affinity": -5.1 - index, "rmsd_lb": 0.0, "rmsd_ub": 0.0}
            for index in range(1, poses + 1)
        ],
    }


# ---------------------------------------------------------------------------
# EC4 — a failed MOL2 conversion leaves nothing behind
# ---------------------------------------------------------------------------

def test_a_failed_mol2_conversion_leaves_no_temporary_file_or_descriptor(tmp_path):
    """EC4: "A failed MOL2 conversion leaves no `tmp*.sdf` in the output folder and no
    leaked descriptor (checked by file listing and a descriptor count in the test)."

    `formats=("mol2",)` is the case that needs an intermediate SDF, and the stand-in
    `obabel` refuses the conversion. Measured today (R0-77): `tmpqsiu_gz4.sdf` is left in
    the output folder and the open-descriptor count goes from 4 to 5.
    """
    pose = docked_pose_file(tmp_path / "ethanol_out.pdbqt", poses=1)
    output = tmp_path / "viz"

    before = open_descriptor_count()
    with fake_obabel(tmp_path / "bin", OBABEL_FAILING):
        result = preparer().convert_docked_poses(
            [pose_entry(pose, poses=1)], str(output), formats=("mol2",)
        )
    after = open_descriptor_count()

    leftovers = sorted(path.name for path in output.glob("*.sdf"))
    assert leftovers == [], f"temporary files left behind: {leftovers}"
    assert not any(path.name.startswith("tmp") for path in output.iterdir()), sorted(
        path.name for path in output.iterdir()
    )
    if before >= 0:
        assert after == before, f"{after - before} descriptor(s) leaked"
    assert result["converted"] == [], result
    assert result["errors"], "the refused conversion was not reported"


def test_a_requested_format_that_succeeds_still_leaves_no_temporary_file(tmp_path):
    """EC4, the passing path: the intermediate SDF of a successful MOL2 conversion is
    cleaned up too, so "no `tmp*.sdf`" is not a statement about failures only."""
    pose = docked_pose_file(tmp_path / "ethanol_out.pdbqt", poses=1)
    output = tmp_path / "viz"

    before = open_descriptor_count()
    result = preparer().convert_docked_poses(
        [pose_entry(pose, poses=1)], str(output), formats=("mol2",)
    )
    after = open_descriptor_count()

    assert result["status"] == "ok", result
    assert sorted(path.name for path in output.iterdir()) == ["ethanol_poses.mol2"]
    if before >= 0:
        assert after == before, f"{after - before} descriptor(s) leaked"


# ---------------------------------------------------------------------------
# EC8 — a skipped pose file is named, and the tool gains `partial`
# ---------------------------------------------------------------------------

def test_a_skipped_pose_file_is_named_in_errors(tmp_path):
    """EC8: "A pose file that `convert_docked_poses` skips is named in its `errors`
    (R0-76)". Today both of these are dropped silently and `errors` comes back empty."""
    missing_file = tmp_path / "nope.pdbqt"

    result = preparer().convert_docked_poses(
        [pose_entry(None, "no_path", poses=0), pose_entry(missing_file, "missing_file", 0)],
        str(tmp_path / "viz"),
    )

    assert result["converted"] == []
    named = {error.get("ligand_id") for error in result["errors"]}
    assert named == {"no_path", "missing_file"}, result["errors"]
    for error in result["errors"]:
        assert str(error.get("error") or "").strip(), error
    assert result["status"] == "failed", result


def test_convert_docked_poses_reports_partial_when_only_some_poses_converted(tmp_path):
    """EC8: "that tool gains the same `partial` status" — one ligand converted and one
    skipped is neither `ok` nor `failed`."""
    pose = docked_pose_file(tmp_path / "ethanol_out.pdbqt")

    result = preparer().convert_docked_poses(
        [pose_entry(pose), pose_entry(tmp_path / "gone.pdbqt", "lost", poses=0)],
        str(tmp_path / "viz"),
    )

    assert result["status"] == "partial", result
    assert [entry["ligand_id"] for entry in result["converted"]] == ["ethanol"]
    assert [error["ligand_id"] for error in result["errors"]] == ["lost"]


def test_a_fully_converted_batch_is_still_ok_and_keeps_its_entry_shape(tmp_path):
    """EC8's other side: the `converted` entries are unchanged, because
    `ui/core/results_view.py:95-151` reads them (the design's consumer check)."""
    pose = docked_pose_file(tmp_path / "ethanol_out.pdbqt")

    result = preparer().convert_docked_poses([pose_entry(pose)], str(tmp_path / "viz"))

    assert result["status"] == "ok", result
    assert result["errors"] == []
    entry = result["converted"][0]
    assert entry["ligand_id"] == "ethanol"
    assert entry["num_poses"] == 2
    assert entry["conversion_method"] == "meeko"
    for key in ("sdf_path", "pdb_path", "mol2_path"):
        assert Path(entry[key]).exists(), entry
