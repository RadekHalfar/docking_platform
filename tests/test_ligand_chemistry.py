"""The ligand chemistry steps: the metal-ligated charge repair and the pH protonation.

Chemistry tier: needs RDKit and dimorphite-dl, so it runs in the ligand-preparer image.
These are the two seams the stage design names, tested directly rather than through
`prepare_ligands`, so a failure says which step is wrong.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

pytest.importorskip("rdkit")
pytest.importorskip("dimorphite_dl")

from pathlib import Path  # noqa: E402

from rdkit import Chem  # noqa: E402
from rdkit.Chem import AllChem  # noqa: E402

from services.ligand_preparer.chemistry import (  # noqa: E402
    METAL_LIGATED_CHARGE,
    LigandChemistryError,
    protonate_at_ph,
    repair_metal_ligated_charges,
)

HEM_IDEAL = Path(__file__).resolve().parent / "golden" / "3" / "HEM_ideal.sdf"


def read_sdf_unsanitized(path):
    mols = [m for m in Chem.SDMolSupplier(str(path), removeHs=False, sanitize=False) if m]
    assert mols, path
    return mols[0]


def embedded(smiles, seed=0xC0FFEE):
    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    params = AllChem.ETKDGv3()
    params.randomSeed = seed
    assert AllChem.EmbedMolecule(mol, params) == 0
    AllChem.MMFFOptimizeMolecule(mol, maxIters=200)
    return mol


def heavy_coordinates(mol):
    stripped = Chem.RemoveHs(Chem.Mol(mol))
    conformer = stripped.GetConformer()
    return [tuple(conformer.GetAtomPosition(i)) for i in range(stripped.GetNumAtoms())]


def anionic_oxygens(mol):
    return sum(
        1 for atom in mol.GetAtoms()
        if atom.GetSymbol() == "O" and atom.GetFormalCharge() == -1
    )


# ---------------------------------------------------------------------------
# The metal-ligated charge repair
# ---------------------------------------------------------------------------

def test_hem_s_iron_ligated_nitrogens_are_neutralised_and_the_repair_is_named():
    """Today's RCSB ideal SDF puts `M CHG -1` on the two Fe-coordinated pyrrole nitrogens,
    which makes RDKit's valence model reject them during Gasteiger charging."""
    mol = read_sdf_unsanitized(HEM_IDEAL)
    charged_before = [
        atom.GetIdx() for atom in mol.GetAtoms()
        if atom.GetSymbol() == "N" and atom.GetFormalCharge() < 0
    ]
    assert charged_before, "the fixture no longer carries the charges this repair exists for"

    repaired, applied = repair_metal_ligated_charges(mol)

    assert applied == [METAL_LIGATED_CHARGE]
    assert all(
        repaired.GetAtomWithIdx(index).GetFormalCharge() == 0 for index in charged_before
    )
    Chem.SanitizeMol(repaired)  # raises if the repair left an impossible molecule
    assert repaired.GetNumAtoms() == mol.GetNumAtoms()


def test_a_carboxylate_with_no_metal_is_left_alone():
    mol = Chem.MolFromSmiles("CC(=O)[O-]")

    repaired, applied = repair_metal_ligated_charges(mol)

    assert applied == []
    assert anionic_oxygens(repaired) == 1


def test_an_alkali_counter_ion_is_not_a_coordinating_metal():
    """The repair must stay narrow enough that counter-ion salts still fail: sodium acetate
    is the stage's R0-2 case and must not be quietly made to pass."""
    mol = Chem.MolFromSmiles("CC(=O)[O-].[Na+]")

    repaired, applied = repair_metal_ligated_charges(mol)

    assert applied == []
    assert anionic_oxygens(repaired) == 1


def test_the_repair_does_not_mutate_its_input():
    mol = read_sdf_unsanitized(HEM_IDEAL)
    before = [atom.GetFormalCharge() for atom in mol.GetAtoms()]

    repair_metal_ligated_charges(mol)

    assert [atom.GetFormalCharge() for atom in mol.GetAtoms()] == before


# ---------------------------------------------------------------------------
# The pH protonation
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "ph, formal_charge, anionic",
    [(2.0, 0, 0), (7.4, -1, 1)],
    ids=["ph-2.0", "ph-7.4"],
)
def test_ibuprofens_carboxyl_follows_the_ph(ph, formal_charge, anionic):
    mol = embedded("CC(C)Cc1ccc(cc1)C(C)C(=O)O")

    protonated, _ = protonate_at_ph(mol, ph)

    assert Chem.GetFormalCharge(protonated) == formal_charge
    assert anionic_oxygens(protonated) == anionic


def test_the_protonation_keeps_every_heavy_atom_where_it_was():
    """The step changes formal charges and hydrogen counts, never geometry: it is the reason
    a ligand handed in at its crystal pose keeps that pose."""
    mol = embedded("CC(C)Cc1ccc(cc1)C(C)C(=O)O")
    before = heavy_coordinates(mol)

    protonated, _ = protonate_at_ph(mol, 7.4)

    after = heavy_coordinates(protonated)
    assert len(after) == len(before)
    for first, second in zip(before, after, strict=True):
        assert max(abs(a - b) for a, b in zip(first, second, strict=True)) < 1e-6


def test_a_ligand_with_nothing_to_titrate_comes_back_unchanged():
    mol = embedded("c1ccccc1")

    protonated, warnings = protonate_at_ph(mol, 7.4)

    assert Chem.GetFormalCharge(protonated) == 0
    assert warnings == []
    assert Chem.MolToSmiles(Chem.RemoveHs(protonated)) == "c1ccccc1"


def test_four_of_atps_phosphate_oxygens_deprotonate_at_physiological_ph():
    mol = embedded("Nc1ncnc2c1ncn2[C@@H]1O[C@H](COP(=O)(O)OP(=O)(O)OP(=O)(O)O)[C@@H](O)[C@H]1O")

    acidic, _ = protonate_at_ph(mol, 2.0)
    neutral, _ = protonate_at_ph(mol, 7.4)

    assert anionic_oxygens(acidic) == 1
    assert anionic_oxygens(neutral) == 4


def test_the_same_input_and_ph_always_give_the_same_state():
    """`precision=0.0` asks dimorphite for one state, so the pipeline is reproducible."""
    mol = embedded("NCCc1c[nH]cn1")

    first, _ = protonate_at_ph(mol, 7.4)
    second, _ = protonate_at_ph(mol, 7.4)

    assert Chem.MolToSmiles(first) == Chem.MolToSmiles(second)


def test_a_protonation_that_produces_nothing_is_a_typed_failure():
    """No silent skip: if the state cannot be decided, the ligand fails with a reason."""
    mol = embedded("CC(=O)O")

    with patch(
        "services.ligand_preparer.chemistry.protonate_smiles", return_value=[]
    ):
        with pytest.raises(LigandChemistryError) as failure:
            protonate_at_ph(mol, 7.4)

    assert failure.value.tool == "dimorphite-dl"
    assert str(failure.value).strip()


def test_a_state_that_cannot_be_mapped_back_is_a_typed_failure():
    """The mapping is an identity check, not a guess: a returned molecule with a different
    skeleton must be refused rather than applied to the wrong atoms."""
    mol = embedded("CC(=O)O")

    with patch(
        "services.ligand_preparer.chemistry.protonate_smiles", return_value=["CCCCN"]
    ):
        with pytest.raises(LigandChemistryError) as failure:
            protonate_at_ph(mol, 7.4)

    assert failure.value.tool == "dimorphite-dl"
