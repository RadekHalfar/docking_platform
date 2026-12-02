"""Ligand chemistry steps that run before the PDBQT is written.

Two steps live here, each a typed failure away from guessing:

- `repair_metal_ligated_charges`: a metal-coordinated N/O/S that carries a negative formal
  charge makes RDKit's valence model reject the atom, so Gasteiger charging fails and Meeko
  0.8 raises a bare `UnboundLocalError`. Moving that charge bookkeeping off the ligating
  atom is how the same components were written before the charge blocks appeared, and it is
  what lets a haem prepare and dock. Deliberately narrow: alkali counter-ions are not
  coordinating metals, so a salt still fails rather than being quietly made to pass.
- `protonate_at_ph`: dimorphite-dl decides the protonation state of the molecular graph at
  the requested pH, and the decision is written back onto the caller's molecule, so the
  heavy atoms keep the coordinates they arrived with.

Both are chemistry: RDKit and dimorphite-dl live in the preparer images, so these run in the
chemistry tier.
"""
from __future__ import annotations

import logging
from typing import Any, List, Tuple

from dimorphite_dl import protonate_smiles
from rdkit import Chem

logger = logging.getLogger(__name__)

#: Metals whose dative coordination of N/O/S this repair understands. Alkali and alkaline
#: counter-ions are **not** here: `[Na+]` beside a carboxylate is a salt, not a complex, and
#: a salt has no single-molecule PDBQT to write.
COORDINATING_METALS = frozenset({"Fe", "Zn", "Mg", "Mn", "Cu", "Co", "Ni", "Ca"})
LIGATING_ELEMENTS = frozenset({"N", "O", "S"})

#: The one repair name this module reports, for the result's `repairs` list.
METAL_LIGATED_CHARGE = "metal_ligated_charge"

#: dimorphite-dl enumerates an ensemble at its default precision (histamine gives two states
#: at pH 7.4). Zero asks for the single most probable state, so one input and one pH always
#: give one PDBQT.
SINGLE_STATE_PRECISION = 0.0

PH_METHOD = "dimorphite-dl"


class LigandChemistryError(ValueError):
    """A chemistry step refused the molecule, naming the tool that refused it."""

    def __init__(self, message: str, tool: str):
        super().__init__(message)
        self.tool = tool


def repair_metal_ligated_charges(mol: Any) -> Tuple[Any, List[str]]:
    """Neutralise negatively charged atoms that coordinate a metal.

    Returns the repaired copy and the names of the repairs applied (empty when the molecule
    needed none). The input is never mutated, so a caller can report what changed.
    """
    editable = Chem.RWMol(mol)
    touched = []
    for atom in editable.GetAtoms():
        if atom.GetSymbol() not in LIGATING_ELEMENTS or atom.GetFormalCharge() >= 0:
            continue
        if any(
            bond.GetOtherAtom(atom).GetSymbol() in COORDINATING_METALS
            for bond in atom.GetBonds()
        ):
            atom.SetFormalCharge(0)
            touched.append(atom.GetIdx())

    repaired = editable.GetMol()
    if not touched:
        return repaired, []

    logger.info(
        "Neutralised %d metal-coordinated atom(s) %s so the ligand can be typed and charged",
        len(touched), touched,
    )
    return repaired, [METAL_LIGATED_CHARGE]


def _neutral_canonical_order(mol: Any) -> Tuple[str, List[int]]:
    """A charge- and hydrogen-blind canonical form of *mol*, with its atom order.

    Stripping both molecules to the same skeleton is what makes the mapping an identity
    rather than a substructure guess: the canonical SMILES must come out equal, and then
    position *k* of each output order names the same atom in both molecules.
    """
    stripped = Chem.RWMol(mol)
    for atom in stripped.GetAtoms():
        atom.SetFormalCharge(0)
        atom.SetNumExplicitHs(0)
        atom.SetNoImplicit(False)
        atom.SetNumRadicalElectrons(0)
    plain = stripped.GetMol()
    # Valence checking and kekulization are both off on purpose: the stripped skeleton is
    # not meant to be a real molecule. An azole whose `[nH]` hydrogen has just been removed
    # cannot be kekulized, and an atom whose charge has just been zeroed may be overvalent;
    # neither matters for a canonical ordering of elements and bonds.
    Chem.SanitizeMol(
        plain,
        Chem.SanitizeFlags.SANITIZE_ALL
        ^ Chem.SanitizeFlags.SANITIZE_PROPERTIES
        ^ Chem.SanitizeFlags.SANITIZE_KEKULIZE,
    )
    smiles = Chem.MolToSmiles(plain)
    order = [
        int(index)
        for index in plain.GetProp("_smilesAtomOutputOrder").strip("[],").split(",")
        if index != ""
    ]
    return smiles, order


def protonate_at_ph(mol: Any, ph: float) -> Tuple[Any, List[str]]:
    """Apply the protonation state dimorphite-dl predicts at *ph* to *mol*.

    Returns the protonated copy -- heavy atoms, their coordinates and their order untouched,
    only formal charges and hydrogen counts changed -- and any warnings worth reporting.

    Raises:
        LigandChemistryError: if no state comes back, or if the state cannot be mapped onto
            this molecule atom for atom. Neither is skipped silently: a ligand whose
            protonation could not be decided must not be reported as prepared at that pH.
    """
    heavy = Chem.RemoveHs(Chem.Mol(mol))
    try:
        variants = protonate_smiles(
            Chem.MolToSmiles(heavy),
            ph_min=ph,
            ph_max=ph,
            precision=SINGLE_STATE_PRECISION,
            max_variants=1,
        )
    except Exception as failure:
        raise LigandChemistryError(
            f"dimorphite-dl could not protonate the ligand at pH {ph}: {failure}", PH_METHOD
        ) from failure

    if not variants:
        raise LigandChemistryError(
            f"dimorphite-dl returned no protonation state at pH {ph}", PH_METHOD
        )

    reference = Chem.MolFromSmiles(variants[0])
    if reference is None:
        raise LigandChemistryError(
            f"dimorphite-dl returned an unreadable SMILES at pH {ph}: {variants[0]!r}",
            PH_METHOD,
        )

    try:
        own_smiles, own_order = _neutral_canonical_order(heavy)
        reference_smiles, reference_order = _neutral_canonical_order(reference)
    except Exception as failure:
        raise LigandChemistryError(
            f"the protonated state at pH {ph} could not be compared with the input: {failure}",
            PH_METHOD,
        ) from failure

    if own_smiles != reference_smiles or len(own_order) != len(reference_order):
        raise LigandChemistryError(
            f"dimorphite-dl changed the molecule at pH {ph}, not only its protonation "
            f"({reference_smiles} against {own_smiles})",
            PH_METHOD,
        )

    protonated = Chem.RWMol(heavy)
    warnings: List[str] = []
    for own_index, reference_index in zip(own_order, reference_order, strict=True):
        target = protonated.GetAtomWithIdx(own_index)
        source = reference.GetAtomWithIdx(reference_index)
        if target.GetSymbol() != source.GetSymbol():
            raise LigandChemistryError(
                f"the protonated state at pH {ph} maps {source.GetSymbol()} onto "
                f"{target.GetSymbol()}; refusing to apply it",
                PH_METHOD,
            )
        target.SetFormalCharge(source.GetFormalCharge())
        target.SetNumExplicitHs(source.GetTotalNumHs())
        target.SetNoImplicit(True)

    result = protonated.GetMol()
    try:
        Chem.SanitizeMol(result)
    except Exception as failure:
        raise LigandChemistryError(
            f"the protonation state predicted at pH {ph} is not a valid molecule: {failure}",
            PH_METHOD,
        ) from failure
    return result, warnings
