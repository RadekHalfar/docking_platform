"""Stage 3 characterisation — `convert_docked_poses` as it behaves today.

What the stage must leave alone: the Meeko PDBQT->RDKit round trip and the per-pose
affinity/RMSD properties it writes, MOL2 derived from the SDF this call wrote rather than
straight from the PDBQT, the behaviour of a *supported* subset of formats, the Open Babel
fallback for a pose file Meeko cannot round-trip, and the entry shape
`ui/core/results_view.py:95-151` reads.

Chemistry tier, run with the rest of `tests/characterization/3` (see
`test_ligand_preparer_unchanged.py`'s header).

Deliberately **not** pinned — this stage changes them on purpose:

* a skipped pose file (no `output_path`, or the file is absent) being dropped from `errors`
  (R0-76);
* the batch `status` of a mixed run, which gains `partial`;
* the temporary SDF and the descriptor of a failed MOL2 conversion (R0-77).
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

pytest.importorskip("rdkit")
pytest.importorskip("meeko")

from rdkit import Chem  # noqa: E402

from services.ligand_preparer import LigandPreparer  # noqa: E402


@pytest.fixture
def preparer(tmp_path):
    return LigandPreparer(cache_dir=str(tmp_path / "cache"))


def docked_pose_file(path: Path, poses: int = 2) -> Path:
    """A multi-`MODEL` docked-pose PDBQT of ethanol, with Meeko's `REMARK SMILES` header —
    the shape Vina and Moldina write."""
    from meeko import MoleculePreparation, PDBQTWriterLegacy
    from rdkit.Chem import AllChem

    mol = Chem.AddHs(Chem.MolFromSmiles("CCO"))
    AllChem.EmbedMolecule(mol, randomSeed=42)
    mol.GetConformer().Set3D(True)
    written = PDBQTWriterLegacy.write_string(MoleculePreparation().prepare(mol)[0])
    text = written[0] if isinstance(written, tuple) else written
    lines = text.strip("\n").split("\n")

    blocks = [
        "\n".join([f"MODEL {index}"] + lines + ["ENDMDL"]) for index in range(1, poses + 1)
    ]
    path.write_text("\n".join(blocks) + "\n", encoding="utf-8")
    return path


def without_meeko_smiles(path: Path) -> Path:
    """The same file with its `REMARK SMILES` lines gone, as from a ligand that was not
    prepared by Meeko: the round trip really fails on it."""
    kept = [
        line for line in path.read_text(encoding="utf-8").splitlines()
        if not line.startswith("REMARK SMILES")
    ]
    path.write_text("\n".join(kept) + "\n", encoding="utf-8")
    return path


def logging_obabel(directory: Path, log: Path):
    """A wrapper first on PATH that records every `obabel` argv, then runs the real one."""
    import contextlib
    import os
    import stat

    real = shutil.which("obabel")
    assert real, "OpenBabel is not installed in this image"
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / "obabel"
    script.write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{log}"\nexec "{real}" "$@"\n',
        encoding="utf-8", newline="\n",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)

    @contextlib.contextmanager
    def on_path():
        old = os.environ.get("PATH", "")
        os.environ["PATH"] = f"{directory}{os.pathsep}{old}"
        try:
            yield
        finally:
            os.environ["PATH"] = old

    return on_path()


def pose_results(path, ligand_id="ethanol", poses=2):
    return [{
        "ligand_id": ligand_id,
        "output_path": str(path),
        "modes": [
            {"mode": index, "affinity": -5.0 - index / 10, "rmsd_lb": index - 1.0,
             "rmsd_ub": index + 0.3}
            for index in range(1, poses + 1)
        ],
    }]


# ---------------------------------------------------------------------------
# The Meeko round trip
# ---------------------------------------------------------------------------

def test_every_requested_format_comes_from_one_meeko_round_trip(preparer, tmp_path):
    """One parse, three files: SDF, PDB and MOL2, each holding every pose, with bond orders
    restored from the embedded SMILES and the per-pose scores on the SDF records."""
    pose = docked_pose_file(tmp_path / "ethanol_out.pdbqt")
    output = tmp_path / "viz"

    result = preparer.convert_docked_poses(pose_results(pose), str(output))

    assert result["status"] == "ok"
    assert result["errors"] == []
    entry = result["converted"][0]
    assert entry["ligand_id"] == "ethanol"
    assert entry["conversion_method"] == "meeko"
    assert entry["num_poses"] == 2
    assert entry["sdf_path"] == str(output / "ethanol_poses.sdf")
    assert entry["pdb_path"] == str(output / "ethanol_poses.pdb")
    assert entry["mol2_path"] == str(output / "ethanol_poses.mol2")

    molecules = [m for m in Chem.SDMolSupplier(entry["sdf_path"]) if m is not None]
    assert len(molecules) == 2
    assert molecules[0].GetNumBonds() >= 2  # C-C and C-O: not a distance guess
    assert molecules[0].GetProp("mode_index") == "1"
    assert molecules[0].GetProp("affinity") == "-5.1"
    assert molecules[1].GetProp("mode_index") == "2"
    assert molecules[1].GetProp("rmsd_lb") == "1.0"
    assert molecules[1].GetProp("rmsd_ub") == "2.3"

    assert Path(entry["pdb_path"]).read_text(encoding="utf-8").count("MODEL") == 2
    assert Path(entry["mol2_path"]).read_text(encoding="utf-8").count(
        "@<TRIPOS>MOLECULE"
    ) == 2


def test_mol2_is_derived_from_the_sdf_this_call_wrote(preparer, tmp_path):
    """Converting from the SDF keeps Meeko's restored bond orders; converting straight from
    the PDBQT would hand them to OpenBabel's geometry guess."""
    pose = docked_pose_file(tmp_path / "ethanol_out.pdbqt", poses=1)
    log = tmp_path / "obabel.log"

    with logging_obabel(tmp_path / "bin", log):
        result = preparer.convert_docked_poses(
            pose_results(pose, poses=1), str(tmp_path / "viz"), formats=("sdf", "mol2")
        )

    assert result["status"] == "ok", result
    calls = [line for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(calls) == 1, calls
    assert ".sdf" in calls[0].split()[0]
    assert str(pose) not in calls[0]


def test_only_the_requested_formats_are_written(preparer, tmp_path):
    """A caller asking for one format gets one file and no keys for the others."""
    pose = docked_pose_file(tmp_path / "ethanol_out.pdbqt", poses=1)
    output = tmp_path / "viz"

    result = preparer.convert_docked_poses(
        pose_results(pose, poses=1), str(output), formats=("pdb",)
    )

    entry = result["converted"][0]
    assert "pdb_path" in entry
    assert "sdf_path" not in entry
    assert "mol2_path" not in entry
    assert sorted(path.name for path in output.iterdir()) == ["ethanol_poses.pdb"]


def test_an_unrecognised_format_is_reported_and_is_never_replaced_by_the_others(
    preparer, tmp_path
):
    """An unrecognised `formats` value never produces nothing: the caller gets a named
    reason for it, and the formats it did not ask for are not written in its place.

    (Amended 2026-12-25 — Stage 24's EC7. The frozen row pinned the silent replacement:
    `formats=("xyz",)` yielded `sdf_path`, `pdb_path` and `mol2_path`. The standing promise,
    that an unrecognised value never leaves the caller without an answer, is re-pinned here
    as a named reason in the reply. The wording is left free, as Stage 24's own checks leave
    it; only that some string of the entry names the format.)
    """
    pose = docked_pose_file(tmp_path / "ethanol_out.pdbqt", poses=1)
    output = tmp_path / "viz"

    result = preparer.convert_docked_poses(
        pose_results(pose, poses=1), str(output), formats=("xyz",)
    )

    assert result["status"] != "ok", result
    assert len(result["errors"]) == 1, result["errors"]
    entry_text = " ".join(str(value) for value in result["errors"][0].values())
    assert "xyz" in entry_text, result["errors"][0]

    assert list(output.iterdir()) == [], "a format the caller did not ask for was written"
    converted = result["converted"][0]
    assert converted["ligand_id"] == "ethanol"
    assert {"sdf_path", "pdb_path", "mol2_path"}.isdisjoint(converted), converted


def test_a_mixed_request_writes_the_format_it_can_and_reports_the_one_it_cannot(
    preparer, tmp_path
):
    """The unrecognised value costs the caller only itself: the sdf of the same request is
    still written, beside the one report (Stage 24's EC7, the mixed case)."""
    pose = docked_pose_file(tmp_path / "ethanol_out.pdbqt", poses=1)
    output = tmp_path / "viz"

    result = preparer.convert_docked_poses(
        pose_results(pose, poses=1), str(output), formats=("xyz", "sdf")
    )

    assert result["status"] != "ok", result
    assert len(result["errors"]) == 1, result["errors"]
    assert "xyz" in " ".join(str(value) for value in result["errors"][0].values())

    converted = result["converted"][0]
    assert converted["sdf_path"] == str(output / "ethanol_poses.sdf")
    assert {"pdb_path", "mol2_path"}.isdisjoint(converted), converted
    assert sorted(path.name for path in output.iterdir()) == ["ethanol_poses.sdf"]
    assert len(
        [m for m in Chem.SDMolSupplier(converted["sdf_path"]) if m is not None]
    ) == 1


# ---------------------------------------------------------------------------
# The Open Babel fallback
# ---------------------------------------------------------------------------

def test_a_pose_file_meeko_cannot_round_trip_falls_back_to_open_babel(preparer, tmp_path):
    """No mocks: the ligand was not prepared by Meeko, so the round trip fails and the real
    `obabel` writes all three formats straight from the PDBQT — lower fidelity, and without
    per-pose scores, but the ligand still reaches the viewer."""
    pose = without_meeko_smiles(docked_pose_file(tmp_path / "ethanol_out.pdbqt"))
    output = tmp_path / "viz"
    log = tmp_path / "obabel.log"

    with logging_obabel(tmp_path / "bin", log):
        result = preparer.convert_docked_poses(pose_results(pose), str(output))

    assert result["status"] == "ok", result
    assert result["errors"] == []
    entry = result["converted"][0]
    assert entry["conversion_method"] == "openbabel"
    assert entry["num_poses"] == 2
    calls = [line for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(calls) == 3, calls
    assert all(str(pose) in call for call in calls)
    assert Path(entry["sdf_path"]).read_text(encoding="utf-8").count("$$$$") == 2
    assert Path(entry["mol2_path"]).read_text(encoding="utf-8").count(
        "@<TRIPOS>MOLECULE"
    ) == 2
    assert Path(entry["pdb_path"]).read_text(encoding="utf-8").count("MODEL") >= 2


def test_a_fallback_without_per_pose_scores_reports_no_pose_count(preparer, tmp_path):
    """`num_poses` comes from the docking log's modes, not from the file: with none passed
    it is None rather than a fabricated count."""
    pose = without_meeko_smiles(docked_pose_file(tmp_path / "ethanol_out.pdbqt"))

    result = preparer.convert_docked_poses(
        [{"ligand_id": "ethanol", "output_path": str(pose), "modes": []}],
        str(tmp_path / "viz"),
    )

    assert result["converted"][0]["num_poses"] is None


def test_open_babel_exiting_zero_without_a_file_is_a_failure(preparer, tmp_path):
    """`obabel` can exit 0 having converted nothing ("0 molecules converted"): that ligand
    is reported as failed, not as converted with a missing file.

    A stand-in `obabel` first on PATH reproduces that exit, which the real binary only does
    for inputs it also writes an empty file for.
    """
    import os
    import stat

    pose = tmp_path / "empty_out.pdbqt"
    pose.write_text("MODEL 1\nENDMDL\n", encoding="utf-8")
    silent = tmp_path / "bin"
    silent.mkdir()
    script = silent / "obabel"
    script.write_text(
        '#!/bin/sh\necho "0 molecules converted" >&2\nexit 0\n',
        encoding="utf-8", newline="\n",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)

    old_path = os.environ.get("PATH", "")
    os.environ["PATH"] = f"{silent}{os.pathsep}{old_path}"
    try:
        result = preparer.convert_docked_poses(
            [{"ligand_id": "empty", "output_path": str(pose), "modes": []}],
            str(tmp_path / "viz"),
        )
    finally:
        os.environ["PATH"] = old_path

    assert result["converted"] == []
    assert len(result["errors"]) == 1
    error = result["errors"][0]
    assert error["ligand_id"] == "empty"
    assert "openbabel" in str(error["error"]).lower()


def test_the_output_directory_is_created_and_nothing_else_is_written(preparer, tmp_path):
    pose = docked_pose_file(tmp_path / "ethanol_out.pdbqt", poses=1)
    output = tmp_path / "deep" / "viz"

    preparer.convert_docked_poses(pose_results(pose, poses=1), str(output))

    assert output.is_dir()
    assert sorted(path.name for path in output.iterdir()) == [
        "ethanol_poses.mol2", "ethanol_poses.pdb", "ethanol_poses.sdf"
    ]
