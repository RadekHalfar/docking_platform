"""A real dock with the real Moldina binary, then its real poses converted.

The hermetic tests mock the binary, so only this one proves it still runs with
the flags the runner builds, and that its output parses. It needs no network or
running service, only the binary and RDKit (for the pose conversion). No single
service image has both, so CI runs it in the ligand-preparer image with the
repository's binary (the `image` marker keeps it out of the host tier):

    docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace \
        -e MOLDINA_PATH=/workspace/Moldina/moldina \
        mcp-ligand-preparer:latest python -m pytest tests/test_real_docking.py -m image -p no:cacheprovider

Self-skips only with no binary to run. With MOLDINA_PATH set, a missing binary
fails instead of skipping.
"""
import os
import shutil
from pathlib import Path

import pytest

from common.pdb_geometry import compute_protein_center_and_box
from services.moldina_runner import MoldinaRunner
from services.moldina_runner.pose_table import parse_mode_table

pytestmark = pytest.mark.image

MOLDINA = os.getenv("MOLDINA_PATH") or shutil.which("moldina")
FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def prepared(tmp_path_factory):
    if not MOLDINA:
        pytest.skip("no Moldina binary (set MOLDINA_PATH, or use the moldina-runner image)")
    from services.ligand_preparer import LigandPreparer
    from services.protein_preparer import ProteinPreparer

    work = tmp_path_factory.mktemp("prepared")
    ligands = LigandPreparer(cache_dir=str(work)).prepare_ligands([str(FIXTURES / "benzene.sdf")], str(work))
    proteins = ProteinPreparer(cache_dir=str(work)).prepare_proteins([str(FIXTURES / "mini_protein.pdb")], str(work))
    center, _ = compute_protein_center_and_box((FIXTURES / "mini_protein.pdb").read_text())
    return proteins["prepared_proteins"][0]["pdbqt_path"], ligands["prepared_ligands"][0]["pdbqt_path"], center


@pytest.mark.parametrize("algorithm", ["moldina", "vina"])
def test_real_dock_through_to_converted_poses(prepared, tmp_path, algorithm):
    from services.ligand_preparer import LigandPreparer

    receptor, ligand, center = prepared
    runner = MoldinaRunner(cache_dir=str(tmp_path), moldina_path=MOLDINA)
    # A low population and exhaustiveness: this checks the plumbing in seconds.
    docked = runner.run_moldina_docking(
        receptor_path=receptor,
        ligand_paths=[ligand],
        output_dir=str(tmp_path / "docking"),
        center=tuple(center),
        box_size=(40.0, 40.0, 40.0),  # the four atoms lie 15 A from the centre along z
        cpu=2,
        population=20,
        exhaustiveness=1,
        num_modes=3,
        docking_algorithm=algorithm,
    )

    assert docked["status"] == "ok"
    assert docked["docking_algorithm"] == algorithm
    assert docked["successful"] == 1
    result = docked["results"][0]

    # Scores came from the run's own stdout table, as its log keeps it.
    log = (tmp_path / "docking" / f"{result['ligand_id']}_moldina_output.log").read_text()
    stdout = log[len("=== STDOUT ===\n"):log.index("\n\n=== STDERR ===\n")]
    assert result["modes"] == parse_mode_table(stdout).as_result()["modes"]
    modes = result["modes"]
    assert 1 <= len(modes) <= 3
    assert result["num_modes_found"] == len(modes)
    assert [m["mode"] for m in modes] == list(range(1, len(modes) + 1))
    assert result["best_affinity"] == modes[0]["affinity"]
    assert modes[0]["rmsd_lb"] == 0.0

    # The parsed table and the pose file are the same result (PSO's table prints one decimal).
    pose_text = Path(result["output_path"]).read_text()
    pose_scores = [float(l.split()[3]) for l in pose_text.splitlines() if l.startswith("REMARK VINA RESULT")]
    assert len(pose_scores) == len(modes)
    assert pose_scores == pytest.approx([m["affinity"] for m in modes], abs=0.1)

    poses = LigandPreparer(cache_dir=str(tmp_path)).convert_docked_poses(
        pose_results=docked["results"], output_dir=str(tmp_path / "poses")
    )

    assert poses["status"] == "ok"
    assert poses["errors"] == []
    assert Path(poses["converted"][0]["sdf_path"]).stat().st_size > 0
