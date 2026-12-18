"""Stage 21, EC4, the chemistry half: `convert_docked_poses`, given the result `MoldinaRunner`
reports for a golden Mode table, tags SDF pose record *i* with mode *i*.

The tagging happens inside the Meeko/RDKit round trip, so this needs RDKit and Meeko: chemistry
tier, skipped on the host (run with `--fail-on-skip` in the ligand-preparer test image):

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-ligand-preparer-test:<tag> python -m pytest \
      tests/acceptance/21/test_stage21_pose_tags_chemistry.py -p no:cacheprovider --fail-on-skip

The docking result comes from the real runner around the harness's stand-in binary
(`harness.moldina_runner_printing`), which writes one `MODEL` per mode holding the ligand file's
text; the ligand is ethanol as Meeko writes it, so the pose file round-trips through Meeko as the
engine's real output does.
"""

from __future__ import annotations

import pytest

pytest.importorskip("rdkit")
pytest.importorskip("meeko")

from rdkit import Chem  # noqa: E402
from stage21_support import WITH_MODES, dock, golden, ligand_file  # noqa: E402

from services.ligand_preparer import LigandPreparer  # noqa: E402
from tests import harness  # noqa: E402

pytestmark = pytest.mark.acceptance


def _meeko_ethanol() -> str:
    from meeko import MoleculePreparation, PDBQTWriterLegacy
    from rdkit.Chem import AllChem

    mol = Chem.AddHs(Chem.MolFromSmiles("CCO"))
    AllChem.EmbedMolecule(mol, randomSeed=42)
    mol.GetConformer().Set3D(True)
    written = PDBQTWriterLegacy.write_string(MoleculePreparation().prepare(mol)[0])
    text = written[0] if isinstance(written, tuple) else written
    return text.strip("\n") + "\n"


@pytest.mark.parametrize("name", WITH_MODES)
def test_pose_i_is_tagged_with_mode_i(tmp_path, name):
    """EC4: "`convert_docked_poses` given that result tags pose *i* with mode *i*": each SDF
    record carries its mode's `mode_index`, `affinity`, `rmsd_lb` and `rmsd_ub`, in table
    order (`-0.0` included)."""
    table = golden(name)
    modes = table.expected["modes"]
    runner = harness.moldina_runner_printing(tmp_path / "runner", table.stdout, poses=len(modes))
    result = dock(runner, ligand_file(tmp_path / "ligands", text=_meeko_ethanol()),
                  tmp_path / "docking_results")
    [entry] = result["results"]
    preparer = LigandPreparer(cache_dir=str(tmp_path / "cache"))

    converted = preparer.convert_docked_poses([entry], str(tmp_path / "visualization"), formats=("sdf",))

    assert converted["errors"] == []
    [pose_entry] = converted["converted"]
    assert pose_entry["conversion_method"] == "meeko"
    records = list(Chem.SDMolSupplier(pose_entry["sdf_path"], removeHs=False))
    assert len(records) == len(modes)
    tags = [(r.GetProp("mode_index"), r.GetProp("affinity"), r.GetProp("rmsd_lb"), r.GetProp("rmsd_ub"))
            for r in records]
    assert tags == [(str(m["mode"]), str(m["affinity"]), str(m["rmsd_lb"]), str(m["rmsd_ub"]))
                    for m in modes]
