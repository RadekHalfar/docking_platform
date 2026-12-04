"""Stage 5 acceptance — the measurement itself: crystal ligand, skeleton, RMSD (chemistry tier).

Exit criteria proved here (docs/stages/5/stage.md):
- EC2 "puts the best-affinity pose within 2.0 Å **in-place** RMSD of the crystal pose": these
  checks pin what that sentence means, on molecules whose RMSD anyone can work out on paper —
  a pose shifted 1.5 Å from the crystal pose measures 1.500, and one shifted 2.5 Å measures
  2.500 and so misses the gate
- EC3 the ligand that gets docked is the *deposited* instance of the native ligand, given bond
  orders by the RCSB ideal SDF, whose own coordinates are never used
- the design's seam 2: symmetry equivalence is handled, and a protonation or hydrogen
  difference between the docked pose and the crystal record cannot change the number

Run it in the chemistry image (the `chemistry` CI job's command, plus this file):

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \\
      -e PYTHONPATH=/workspace mcp-ligand-preparer:<tag> \\
      python -m pytest tests/acceptance/5/test_stage5_rmsd_chemistry.py \\
      -p no:cacheprovider --fail-on-skip

The fixtures are literal text in `stage5_support.py`: a benzene hexagon of radius 1.39 Å (a 60°
turn maps it onto itself, so a symmetry-corrected RMSD is 0 where an atom-order RMSD is 1.390)
and acetic acid / acetate with the same four heavy atoms. Every expected number below was
measured against RDKit 2026.09.1 in `mcp-ligand-preparer:stage4` while these checks were written.
"""

from __future__ import annotations

import math

import pytest

pytest.importorskip("rdkit")

from rdkit import Chem  # noqa: E402
from stage5_support import (  # noqa: E402
    ACETATE_SDF,
    ACID_SDF,
    ACID_WITH_HYDROGENS_SDF,
    ACID_WITH_STRAY_HYDROGENS_SDF,
    BENZENE_TEMPLATE_SDF,
    HARD_GATE,
    STRAY_HYDROGEN_ALL_ATOM_RMSD,
    benzene_heavy_coordinates,
    benzene_pdb,
    load_redocking,
)

pytestmark = pytest.mark.acceptance

ACID_CENTRE = [1.425, 0.0, 0.0]
ACID_EXTENT = [2.1, 2.2, 0.0]
ROTATED_ATOM_ORDER_RMSD = 1.390


@pytest.fixture(scope="module")
def redocking():
    return load_redocking()


def coordinates(mol) -> list[tuple[float, float, float]]:
    conformer = mol.GetConformer()
    return [
        (round(conformer.GetAtomPosition(index).x, 3),
         round(conformer.GetAtomPosition(index).y, 3),
         round(conformer.GetAtomPosition(index).z, 3))
        for index in range(mol.GetNumAtoms())
    ]


def atom_order_rmsd(probe, reference) -> float:
    """RMSD with the atoms paired by index: what a measurement with no symmetry handling and no
    hydrogen blindness would report."""
    assert probe.GetNumAtoms() == reference.GetNumAtoms()
    one, two = probe.GetConformer(), reference.GetConformer()
    total = sum(
        (one.GetAtomPosition(index) - two.GetAtomPosition(index)).LengthSq()
        for index in range(probe.GetNumAtoms())
    )
    return math.sqrt(total / probe.GetNumAtoms())


def benzene(redocking, start_angle=0.0, shift=0.0):
    """The deposited benzene instance, through the published builder."""
    return redocking.crystal_ligand(
        benzene_pdb(start_angle=start_angle, shift=shift), BENZENE_TEMPLATE_SDF, "BNZ", "A", "501"
    )


# ---------------------------------------------------------------------------
# EC3 — the crystal ligand
# ---------------------------------------------------------------------------

def test_the_crystal_ligand_is_the_deposited_instance_with_the_templates_bond_orders(redocking):
    """EC3 and the design's step 2: "the ideal SDF is the bond-order template only; its
    coordinates are never docked".

    The template here sits 50 Å away from the instance, so a harness that kept the template's
    coordinates could not pass. The instance is handed over with its hydrogens still in it, as
    a real complex PDB carries them (6W63's X77 has 32), and comes back without them.
    """
    mol = benzene(redocking)

    assert mol.GetNumAtoms() == 6, Chem.MolToSmiles(mol)
    assert {atom.GetSymbol() for atom in mol.GetAtoms()} == {"C"}
    assert sorted(coordinates(mol)) == sorted(benzene_heavy_coordinates()), coordinates(mol)
    aromatic = sum(1 for bond in mol.GetBonds() if bond.GetIsAromatic())
    double = sum(1 for bond in mol.GetBonds() if bond.GetBondTypeAsDouble() == 2.0)
    assert aromatic == 6 or double == 3, (
        "the bond orders did not come from the template: a PDB block carries none, so every "
        f"bond would be single (aromatic={aromatic}, double={double})"
    )


def test_a_template_that_is_not_that_component_is_a_typed_setup_error(redocking):
    """The design's `crystal_ligand`: "Raises RedockingSetupError when the template and the
    instance do not match". RDKit raises a bare `ValueError("No matching found")` here, which
    says nothing about which complex went wrong."""
    with pytest.raises(redocking.RedockingSetupError):
        redocking.crystal_ligand(benzene_pdb(), ACID_SDF, "BNZ", "A", "501")


# ---------------------------------------------------------------------------
# The docking box, from a real conformer
# ---------------------------------------------------------------------------

def test_the_centre_and_extent_are_the_conformers_own_numbers(redocking):
    """The design's `centre_and_extent`: "The conformer's centroid and per-axis extent, rounded
    to 0.001 / 0.01", and step 3's box built from them.

    Acetic acid's four heavy atoms sit at (0,0,0), (1.5,0,0), (2.1,±1.1,0): centroid
    (1.425, 0, 0), extent (2.1, 2.2, 0).
    """
    mol = Chem.MolFromMolBlock(ACID_SDF)
    centre, extent = redocking.centre_and_extent(mol)

    assert list(centre) == pytest.approx(ACID_CENTRE, abs=1e-9)
    assert list(extent) == pytest.approx(ACID_EXTENT, abs=1e-9)
    assert redocking.docking_box(extent) == pytest.approx([20.0, 20.0, 20.0], abs=1e-9)


# ---------------------------------------------------------------------------
# The skeleton the RMSD is measured on
# ---------------------------------------------------------------------------

def test_the_heavy_skeleton_is_a_charge_and_hydrogen_blind_copy(redocking):
    """The design's `heavy_skeleton`: "A charge- and hydrogen-blind copy, for an atom match that
    survives protonation" — a copy, so the molecule handed in keeps its hydrogens and its
    charge, and the heavy-atom coordinates are untouched (they are what the RMSD measures)."""
    acid = Chem.MolFromMolBlock(ACID_WITH_HYDROGENS_SDF, removeHs=False)
    acetate = Chem.MolFromMolBlock(ACETATE_SDF)

    skeleton = redocking.heavy_skeleton(acid)
    assert skeleton.GetNumAtoms() == 4, Chem.MolToSmiles(skeleton)
    assert "H" not in {atom.GetSymbol() for atom in skeleton.GetAtoms()}
    assert sorted(coordinates(skeleton)) == sorted(coordinates(acid)[:4])
    assert acid.GetNumAtoms() == 8, "heavy_skeleton changed the molecule it was given"

    charged = redocking.heavy_skeleton(acetate)
    assert Chem.GetFormalCharge(charged) == 0, [atom.GetFormalCharge() for atom in charged.GetAtoms()]
    assert Chem.GetFormalCharge(acetate) == -1, "heavy_skeleton changed the molecule it was given"


# ---------------------------------------------------------------------------
# EC2 — what "within 2.0 A RMSD of the crystal pose" means
# ---------------------------------------------------------------------------

def test_a_symmetry_equivalent_pose_measures_zero(redocking):
    """Seam 2: "an RMSD that is not symmetry-corrected" must be caught. Turning the benzene ring
    60° maps it onto itself, so the pose *is* the crystal pose; pairing the atoms by index
    instead would report 1.390 Å."""
    crystal = benzene(redocking)
    turned = benzene(redocking, start_angle=60.0)

    assert atom_order_rmsd(turned, crystal) == pytest.approx(ROTATED_ATOM_ORDER_RMSD, abs=0.002), (
        "the fixture no longer distinguishes a symmetry-corrected RMSD from an atom-order one"
    )
    assert redocking.best_pose_rmsd(turned, crystal) == pytest.approx(0.0, abs=1e-6)


@pytest.mark.parametrize("shift", [1.5, 2.5])
def test_the_rmsd_is_measured_in_place_so_a_displaced_pose_cannot_pass(redocking, shift):
    """EC2: "within 2.0 Å **in-place** RMSD of the crystal pose", on a pose docked into the apo
    receptor — the pose is measured where it was docked, so the same conformation 1.5 Å off
    measures 1.500 and 2.5 Å off measures 2.500, missing the 2.0 Å gate.

    The design's step 8 says why, with the number measured while these checks were written
    (RDKit 2026.09.1): `rdMolAlign.CalcRMS` reports exactly the shift, while
    `rdMolAlign.GetBestRMS` superimposes the two molecules first and reports 0.000 for both
    shifts — under which no displaced pose could ever fail the gate.
    """
    crystal = benzene(redocking)
    moved = benzene(redocking, shift=shift)

    measured = redocking.best_pose_rmsd(moved, crystal)
    assert measured == pytest.approx(shift, abs=0.002), (
        f"a pose shifted {shift} A from the crystal pose measured {measured} A"
    )
    assert round(measured, 3) == pytest.approx(measured, abs=1e-9), "the RMSD is rounded to 0.001"
    if shift > HARD_GATE:
        assert measured > HARD_GATE, "the gate could not fail for this pose"
        assert redocking.rmsd_finding(measured, HARD_GATE) is not None, (
            "a pose outside the gate must produce a finding"
        )


def test_a_protonation_difference_does_not_break_the_atom_match(redocking):
    """Seam 2: the ligand is docked protonated at pH 7.4 while the crystal record is not, so the
    deprotonated pose and the neutral crystal ligand must still match atom for atom — here at
    identical heavy-atom coordinates, where the RMSD can only be 0."""
    acid = Chem.MolFromMolBlock(ACID_SDF)
    acetate = Chem.MolFromMolBlock(ACETATE_SDF)

    assert Chem.GetFormalCharge(acetate) == -1
    assert redocking.best_pose_rmsd(acetate, acid) == pytest.approx(0.0, abs=1e-6)


def test_the_hydrogens_do_not_enter_the_rmsd(redocking):
    """Seam 2, the other half: a Meeko round trip can place the hydrogens anywhere. Both
    molecules here carry four explicit hydrogens on the same heavy atoms; the pose's are 5 Å out
    of place, which an all-atom RMSD would report as 3.536 Å."""
    crystal = Chem.MolFromMolBlock(ACID_WITH_HYDROGENS_SDF, removeHs=False)
    pose = Chem.MolFromMolBlock(ACID_WITH_STRAY_HYDROGENS_SDF, removeHs=False)

    assert pose.GetNumAtoms() == crystal.GetNumAtoms() == 8
    assert atom_order_rmsd(pose, crystal) == pytest.approx(STRAY_HYDROGEN_ALL_ATOM_RMSD, abs=0.002), (
        "the fixture no longer distinguishes a heavy-atom RMSD from an all-atom one"
    )
    assert redocking.best_pose_rmsd(pose, crystal) == pytest.approx(0.0, abs=1e-6)
