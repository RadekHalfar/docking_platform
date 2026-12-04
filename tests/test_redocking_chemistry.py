"""Unit tests for the chemistry half of `tools/redocking.py` (chemistry tier).

Seam 2 of the Stage 5 design. They need RDKit, so they skip on the host and run inside the
ligand-preparer image, in the CI `chemistry` job:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \\
      -e PYTHONPATH=/workspace mcp-ligand-preparer:<tag> \\
      python -m pytest tests/test_redocking_chemistry.py -p no:cacheprovider --fail-on-skip

The fixtures are real: benzamidine as deposited in 3PTB (nine heavy atoms, chain A residue 1)
with its RCSB ideal SDF. Benzamidine is the useful case for an RMSD seam — its phenyl ring and
its two amidine nitrogens are symmetry-equivalent, so a measurement that paired atoms by index
would report a number for a pose that has not moved at all.
"""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import pytest

pytest.importorskip("rdkit")

from rdkit import Chem  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures" / "redocking"
INSTANCE = (FIXTURES / "BEN_instance.pdb").read_text(encoding="utf-8")
IDEAL = (FIXTURES / "BEN_ideal.sdf").read_text(encoding="utf-8")


def _load():
    spec = importlib.util.spec_from_file_location("redocking_under_test", REPO / "tools" / "redocking.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


redocking = _load()


@pytest.fixture
def crystal():
    return redocking.crystal_ligand(INSTANCE, IDEAL, "BEN", "A", "1")


def shifted(mol, dx: float, dy: float = 0.0, dz: float = 0.0):
    """A copy moved bodily by (dx, dy, dz): the same conformation somewhere else."""
    moved = Chem.Mol(mol)
    conformer = moved.GetConformer()
    for index in range(moved.GetNumAtoms()):
        position = conformer.GetAtomPosition(index)
        conformer.SetAtomPosition(index, (position.x + dx, position.y + dy, position.z + dz))
    return moved


def relabelled(mol):
    """The same point set with the atoms relabelled along one of the molecule's automorphisms.

    Benzamidine's phenyl ring and its two amidine nitrogens are symmetry-equivalent, so there is
    a non-identity mapping of the molecule onto itself. Applying it to the coordinates produces a
    pose that occupies exactly the crystal pose's positions while pairing atom *i* of the pose
    with a different atom of the crystal: a symmetry-corrected RMSD must be 0, and one that
    paired atoms by index must not be.
    """
    automorphisms = mol.GetSubstructMatches(mol, uniquify=False, useChirality=False, maxMatches=100)
    identity = tuple(range(mol.GetNumAtoms()))
    mapping = next(match for match in automorphisms if match != identity)
    moved = Chem.Mol(mol)
    source = mol.GetConformer()
    target = moved.GetConformer()
    for index, partner in enumerate(mapping):
        target.SetAtomPosition(index, source.GetAtomPosition(partner))
    return moved


# ---------------------------------------------------------------------------
# crystal_ligand
# ---------------------------------------------------------------------------

def test_the_crystal_ligand_is_the_deposited_instance_with_the_ideal_sdfs_bond_orders(crystal):
    assert crystal.GetNumAtoms() == 9, Chem.MolToSmiles(crystal)
    assert {atom.GetSymbol() for atom in crystal.GetAtoms()} == {"C", "N"}

    conformer = crystal.GetConformer()
    xs = [conformer.GetAtomPosition(i).x for i in range(crystal.GetNumAtoms())]
    assert min(xs) < 0.0 < max(xs) or max(xs) < 0.0, xs
    # The deposited coordinates, not the ideal SDF's (which is centred near the origin).
    assert any(abs(conformer.GetAtomPosition(i).y - 14.311) < 0.01 for i in range(9)), \
        "the ideal SDF's coordinates were kept instead of the deposited ones"
    aromatic = sum(1 for bond in crystal.GetBonds() if bond.GetIsAromatic())
    double = sum(1 for bond in crystal.GetBonds() if bond.GetBondTypeAsDouble() == 2.0)
    assert aromatic >= 6 or double >= 3, "a PDB block carries no bond orders; the template's are missing"


def test_a_template_for_another_molecule_is_a_typed_setup_error():
    other = Chem.MolToMolBlock(Chem.AddHs(Chem.MolFromSmiles("CCO")), includeStereo=False)

    with pytest.raises(redocking.RedockingSetupError) as caught:
        redocking.crystal_ligand(INSTANCE, other, "BEN", "A", "1")
    assert "BEN" in str(caught.value)


def test_a_component_missing_from_the_structure_still_raises_lookup_error():
    with pytest.raises(LookupError):
        redocking.crystal_ligand(INSTANCE, IDEAL, "BEN", "Z", "1")


# ---------------------------------------------------------------------------
# centre_and_extent
# ---------------------------------------------------------------------------

def test_the_centre_and_extent_come_from_the_conformer(crystal):
    centre, extent = redocking.centre_and_extent(crystal)

    conformer = crystal.GetConformer()
    xs = [conformer.GetAtomPosition(i).x for i in range(crystal.GetNumAtoms())]
    assert centre[0] == pytest.approx(sum(xs) / len(xs), abs=0.001)
    assert extent[0] == pytest.approx(max(xs) - min(xs), abs=0.01)
    assert redocking.docking_box(extent) == [20.0, 20.0, 20.0], "benzamidine is small: the floor applies"


# ---------------------------------------------------------------------------
# heavy_skeleton
# ---------------------------------------------------------------------------

def test_the_skeleton_drops_hydrogens_and_charges_without_touching_the_original():
    amidinium = Chem.AddHs(Chem.MolFromSmiles("c1ccccc1C(=[NH2+])N"))
    Chem.rdDistGeom.EmbedMolecule(amidinium, randomSeed=20261204)

    skeleton = redocking.heavy_skeleton(amidinium)

    assert skeleton.GetNumAtoms() == 9
    assert Chem.GetFormalCharge(skeleton) == 0
    assert Chem.GetFormalCharge(amidinium) == 1, "heavy_skeleton changed the molecule it was given"
    assert amidinium.GetNumAtoms() > 9, "heavy_skeleton changed the molecule it was given"


# ---------------------------------------------------------------------------
# best_pose_rmsd
# ---------------------------------------------------------------------------

def test_a_pose_at_the_crystal_coordinates_measures_zero(crystal):
    assert redocking.best_pose_rmsd(Chem.Mol(crystal), crystal) == 0.0


@pytest.mark.parametrize("shift", [0.5, 1.5, 2.5, 6.2])
def test_a_displaced_pose_measures_its_displacement(crystal, shift):
    """In-place RMSD: a bodily shift *is* the RMSD. Under an aligned RMSD every one of these
    would be 0.0, and the 2.0 A gate could never fail — including the 6.2 A case the design
    measured for Vina's top-ranked X77 pose."""
    assert redocking.best_pose_rmsd(shifted(crystal, shift), crystal) == pytest.approx(shift, abs=0.002)


def test_a_symmetry_equivalent_pose_measures_zero(crystal):
    """A pose standing on the crystal pose's own atom positions, with symmetry-equivalent atoms
    swapped, has not moved — so the number must be 0 even though an index-paired RMSD is not."""
    flipped = relabelled(crystal)

    paired_by_index = math.sqrt(sum(
        (flipped.GetConformer().GetAtomPosition(i) - crystal.GetConformer().GetAtomPosition(i)).LengthSq()
        for i in range(crystal.GetNumAtoms())
    ) / crystal.GetNumAtoms())
    assert paired_by_index > 1.0, "the fixture no longer distinguishes the two measurements"
    assert redocking.best_pose_rmsd(flipped, crystal) == pytest.approx(0.0, abs=1e-6)


def test_a_protonated_pose_still_matches_the_neutral_crystal_record(crystal):
    """What Dimorphite-DL does to the ligand before docking must not change the measurement:
    benzamidine docks as the amidinium cation, the deposited record is neutral."""
    charged = Chem.RWMol(Chem.Mol(crystal))
    for atom in charged.GetAtoms():
        if atom.GetSymbol() == "N":
            atom.SetFormalCharge(1)
            break
    pose = charged.GetMol()

    assert Chem.GetFormalCharge(pose) == 1
    assert redocking.best_pose_rmsd(pose, crystal) == 0.0


def test_stray_hydrogens_do_not_enter_the_measurement(crystal):
    """A Meeko round trip places the pose's hydrogens itself; only the heavy atoms are compared."""
    with_hydrogens = Chem.AddHs(Chem.Mol(crystal), addCoords=True)
    moved = Chem.RWMol(with_hydrogens)
    conformer = moved.GetConformer()
    for atom in moved.GetAtoms():
        if atom.GetSymbol() == "H":
            position = conformer.GetAtomPosition(atom.GetIdx())
            conformer.SetAtomPosition(atom.GetIdx(), (position.x + 5.0, position.y, position.z))

    assert redocking.best_pose_rmsd(moved.GetMol(), crystal) == 0.0
