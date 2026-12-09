"""Stage 12b, EC1 and EC6 against the real binary: two copies really dock in one invocation,
and the output it writes really parses and converts into one assembly of two copies.

Image tier (needs the Moldina binary and RDKit/Meeko, so the ligand-preparer image with the
repository's binary -- the same way `tests/test_real_docking.py` runs):

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace -e MOLDINA_PATH=/workspace/Moldina/moldina \
      mcp-ligand-preparer:<tag> python -m pytest tests/acceptance/12b/test_stage12b_real_dock.py \
      -m image -p no:cacheprovider

No affinity value is asserted: the PSO search spread measured during the design (-4.0 to -4.5
across two two-copy runs) means a number would be a flaky check. Shape, copy count and
parse-ability are what the binary can be held to.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from common.pdb_geometry import compute_protein_center_and_box
from services.moldina_runner import MoldinaRunner

pytestmark = [pytest.mark.image, pytest.mark.acceptance]

MOLDINA = os.getenv("MOLDINA_PATH") or shutil.which("moldina")
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


@pytest.fixture(scope="module")
def prepared(tmp_path_factory):
    """The repository's small fixtures, prepared by this platform: (receptor, ligand, centre)."""
    if not MOLDINA:
        pytest.skip("no Moldina binary (set MOLDINA_PATH, or use the moldina-runner image)")
    from services.ligand_preparer import LigandPreparer
    from services.protein_preparer import ProteinPreparer

    work = tmp_path_factory.mktemp("prepared")
    ligands = LigandPreparer(cache_dir=str(work)).prepare_ligands([str(FIXTURES / "benzene.sdf")], str(work))
    proteins = ProteinPreparer(cache_dir=str(work)).prepare_proteins([str(FIXTURES / "mini_protein.pdb")], str(work))
    center, _ = compute_protein_center_and_box((FIXTURES / "mini_protein.pdb").read_text())
    return (proteins["prepared_proteins"][0]["pdbqt_path"],
            ligands["prepared_ligands"][0]["pdbqt_path"], center)


@pytest.fixture(scope="module")
def co_docked(prepared, tmp_path_factory):
    """One real co-dock of two copies of the same prepared ligand."""
    receptor, ligand, center = prepared
    output = tmp_path_factory.mktemp("co_docked")
    runner = MoldinaRunner(cache_dir=str(output), moldina_path=MOLDINA)

    # A low population and exhaustiveness: this checks the binary's plumbing in seconds.
    return runner.run_moldina_docking(
        receptor_path=receptor,
        ligand_paths=[ligand, ligand],
        output_dir=str(output / "docking"),
        center=tuple(center),
        box_size=(24.0, 24.0, 24.0),
        cpu=2,
        population=20,
        exhaustiveness=1,
        num_modes=3,
        co_dock=True,
    ), ligand


def test_the_binary_docks_two_copies_in_one_invocation(co_docked):
    """EC1: "exactly one Moldina invocation, with both prepared paths on one `--ligand` flag"
    -- here with the committed binary, which accepts the argument list."""
    from services.moldina_runner import assembly_ligand_id

    docked, ligand = co_docked

    assert docked["status"] == "ok" and docked["co_dock"] is True
    assert (docked["total"], docked["successful"], docked["failed"]) == (1, 1, 0)
    [entry] = docked["results"]
    assert entry["ligand_id"] == assembly_ligand_id([ligand, ligand])
    assert entry["affinity_scope"] == "assembly" and entry["co_dock"] is True
    assert entry["ligand_paths"] == [ligand, ligand]
    assert isinstance(entry["best_affinity"], float) and entry["modes"]


def test_the_binary_wrote_one_pose_file_holding_both_copies(co_docked):
    """EC1 and EC6: the real output file holds two ligand blocks per `MODEL`."""
    docked, _ligand = co_docked

    text = Path(docked["results"][0]["output_path"]).read_text(encoding="utf-8", errors="replace")

    models = [block for block in text.split("MODEL")[1:]]
    assert models, text[:500]
    for block in models:
        assert block.count("TORSDOF") == 2, "each pose holds both copies"
        assert block.count("REMARK VINA RESULT") == 1, "one affinity for the pair"


def test_the_real_poses_convert_into_one_assembly_entry(co_docked, tmp_path):
    """EC6 end to end: the file the binary wrote converts, every record holding both copies."""
    pytest.importorskip("meeko")
    from rdkit import Chem

    from services.ligand_preparer import LigandPreparer

    docked, _ligand = co_docked
    entry = docked["results"][0]

    converted = LigandPreparer(cache_dir=str(tmp_path)).convert_docked_poses(
        [entry], str(tmp_path / "viz")
    )

    assert converted["errors"] == [] and converted["status"] == "ok"
    [one] = converted["converted"]
    assert Path(one["sdf_path"]).name == f"{entry['ligand_id']}_poses.sdf"
    records = [mol for mol in Chem.SDMolSupplier(one["sdf_path"], removeHs=False) if mol is not None]
    assert records
    assert all(len(Chem.GetMolFrags(record)) == 2 for record in records)
