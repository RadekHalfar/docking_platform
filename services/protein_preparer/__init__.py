"""
Protein Preparer Service

This service prepares protein structures for AutoDock Vina docking.

Preparation steps:
1. Read the protein from a PDB or mmCIF file (mmCIF is normalised with gemmi: first model
   only, chain names shortened)
2. Protonate at the requested pH with pdb2pqr and PROPKA, which predicts each titratable
   residue's pKa from its local environment, and which drops waters on request
3. Build a Meeko `Polymer` against Meeko's residue templates, giving real AutoDock atom
   types and AMBER partial charges
4. Write the receptor PDBQT, plus the matching all-hydrogen PDB the 3Dmol viewer and the
   Docking Box picker read

Steps 2 to 4 live in `receptor.py`. If any of them fails, the receptor falls back to the
hand-written rigid writer below, and the result says exactly that: `charges: "none"`,
`ph_applied: false` and a `fallback_reason`. There is no other route to the fallback, and a
batch containing one reports `status: "partial"` rather than `"ok"`.

Non-standard residues (ligands, cofactors, ions) are always dropped, because pdb2pqr has no
force-field parameters for them; they are named in `dropped_residues`.

Tool: prepare_proteins
- Prepares proteins/receptors for docking with AutoDock Vina
- Outputs PDBQT, and reports which chemistry really ran rather than which was requested
"""
from __future__ import annotations
import os
import logging
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Any, TYPE_CHECKING

if TYPE_CHECKING:
    from rdkit import Chem

try:
    from rdkit import Chem
    from rdkit.Chem import AllChem, Descriptors
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False
    Chem = None  # type: ignore

from common import batch_status as rule
from common.pdb_geometry import parse_pdb_atom_line
from common.utils import ensure_directory, compute_file_checksum
from services.protein_preparer.naming import allocate_output_paths, prepared_pdb_path
from services.protein_preparer.receptor import (
    CHARGE_METHOD_NAME,
    PH_METHOD_NAME,
    WATER_RESIDUES,
    ReceptorPreparationError,
    build_receptor,
    dropped_residue_ids,
    dropped_residue_names,
    renumber_insertion_codes,
    run_pdb2pqr,
    tool_versions,
    unhonoured_request_warnings,
)

logger = logging.getLogger(__name__)

CIF_EXTENSIONS = ('.cif', '.mmcif')

#: Version of the receptor preparation pipeline that produced a result. Bumped whenever the
#: chemistry changes in a way that makes affinities from different versions incomparable. A
#: result with no `preparation_version` key predates versioning: readers treat it as unknown
#: (None), not comparable with these.
PREPARATION_VERSION = 2

#: `conversion_method` of the trustworthy path and of the labelled fallback.
METHOD_POLYMER = "meeko_polymer"
METHOD_MANUAL = "manual_rigid"




def count_atom_lines(text: str) -> int:
    """``ATOM``/``HETATM`` records in PDB, PQR or PDBQT text."""
    return sum(1 for line in text.splitlines() if line.startswith(("ATOM", "HETATM")))


def _dropped_atom_count(
    source_text: str, dropped_residues: List[str], remove_waters: bool
) -> int:
    """Atoms of *source_text* that cleaning removed: waters plus the dropped residues.

    Counted from the input rather than derived from the atom totals, because the pipeline
    also adds hydrogens and then merges the non-polar ones, so no subtraction of the
    reported counts would mean anything.
    """
    unwanted = set(dropped_residues)
    if remove_waters:
        unwanted.update(WATER_RESIDUES)
    if not unwanted:
        return 0
    return sum(
        1
        for line in source_text.splitlines()
        if line.startswith(("ATOM", "HETATM")) and len(line) >= 20
        and line[17:20].strip() in unwanted
    )


def fallback_dropped_residue_names(
    source_text: str, remove_heteroatoms: bool, keep_residues: Optional[List[str]]
) -> List[str]:
    """The non-water residue names the fallback's cleaning removes from *source_text*.

    The same rule as ``clean_protein``: with ``remove_heteroatoms`` every ``HETATM`` residue
    not in ``keep_residues`` goes; without it nothing but water does.

    Revisit (R2-9 with R1-A-2, docs/reviews/R2-2026-12-04.md): this rule is stated three
    times (here, ``clean_protein``, ``receptor.dropped_residue_names``) and can drift. Fix:
    decide the kept residues once, on the source text, and have all three read that set.
    Trigger: the next change to receptor cleaning or to what a result reports as dropped.
    """
    if not remove_heteroatoms:
        return []
    kept = set(keep_residues or [])
    return sorted({
        record.res_name
        for record in map(parse_pdb_atom_line, source_text.splitlines())
        if record is not None and record.record_type == "HETATM"
        and record.res_name not in WATER_RESIDUES and record.res_name not in kept
    })


def batch_status(prepared: List[Dict[str, Any]], errors: List[Any], total: int) -> str:
    """The batch's ``status``: ``"ok"``, ``"partial"`` or ``"failed"``.

    ``"ok"`` means every requested receptor came through the Meeko ``Polymer`` path. A
    receptor that fell back to the hand-written writer makes the batch ``"partial"`` just as
    a failure does: the batch did not deliver the trustworthy receptor it was asked for.
    Zero requested work is ``"failed"``, not success on nothing.
    """
    return rule.batch_status(
        prepared, errors, total, trusted=lambda entry: entry.get("conversion_method") == METHOD_POLYMER
    )


def cif_to_pdb_text(file_path: str) -> str:
    """PDB-format text for the mmCIF file at *file_path* (via gemmi).

    Keeps the first model only (an NMR entry has several), and shortens
    chain names longer than the one character PDB allows, which large
    complexes in mmCIF use. Raises ValueError if gemmi can't read it.
    """
    import gemmi  # a requirement (Meeko needs it); imported here to keep startup light

    try:
        structure = gemmi.read_structure(file_path)
    except (RuntimeError, ValueError) as exc:
        raise ValueError(f"Failed to read mmCIF {file_path}: {exc}") from exc
    if len(structure) == 0:
        raise ValueError(f"Failed to read protein from {file_path}: no models")
    while len(structure) > 1:
        del structure[len(structure) - 1]
    structure.setup_entities()
    if any(len(chain.name) > 1 for chain in structure[0]):
        structure.shorten_chain_names()
    return structure.make_pdb_string(gemmi.PdbWriteOptions(minimal=True))


class ProteinPreparer:
    """Prepares protein structures for AutoDock Vina docking.

    `prepare_proteins` is the public entry point. It allocates one output path per input
    (so two inputs sharing a stem cannot overwrite each other), prepares each receptor
    through the Meeko `Polymer` path or the labelled fallback, and reports a batch status
    that is `ok` only when every receptor got the trustworthy path.

    The remaining methods -- `read_protein`, `clean_protein`, `prepare_protein`,
    `save_as_pdb`, `convert_to_pdbqt_manual` -- are the fallback's RDKit pipeline. They
    add hydrogens without regard to pH and assign Gasteiger charges that the manual writer
    does not write, so a receptor they produce carries no usable charges. That is why the
    fallback reports `charges: "none"`.
    """
    
    def __init__(self, cache_dir: Optional[str] = None):
        """
        Initialize protein preparer.

        Args:
            cache_dir: Currently unused -- no caching is implemented for
                prepared proteins (unlike RCSBDownloader, which does cache).
                Accepted for constructor consistency with the other MCP
                services; the directory is still created if provided.
        """
        if not RDKIT_AVAILABLE:
            raise RuntimeError("RDKit is required but not installed. Install with: pip install rdkit")

        self.cache_dir = cache_dir  # write-only: never read anywhere in this class
        #: Notes from the last `read_protein` that the caller should report (a swallowed
        #: sanitize failure). Reset on every read.
        self.last_read_warnings: List[str] = []
        if cache_dir:
            ensure_directory(cache_dir)
    
    def read_protein(self, file_path: str) -> Any:
        """
        Read protein from a PDB or mmCIF file.

        An mmCIF file (``.cif``/``.mmcif``) is converted to PDB text with
        gemmi first, so both formats go through the same RDKit PDB reader
        and keep the same residue and HETATM information the cleaning step
        relies on. Only the first model of a multi-model file is kept.

        Args:
            file_path: Path to a protein ``.pdb``, ``.cif`` or ``.mmcif`` file

        Returns:
            RDKit molecule object (Chem.Mol)

        Raises:
            ValueError: If file cannot be read or format unsupported
        """
        file_ext = Path(file_path).suffix.lower()

        if file_ext == '.pdb':
            mol = Chem.MolFromPDBFile(file_path, removeHs=False, sanitize=False)
        elif file_ext in CIF_EXTENSIONS:
            mol = Chem.MolFromPDBBlock(cif_to_pdb_text(file_path), removeHs=False, sanitize=False)
        else:
            raise ValueError(
                f"Unsupported file format: {file_ext}. Supported: .pdb, .cif, .mmcif."
            )

        if mol is None:
            raise ValueError(f"Failed to read protein from {file_path}")

        # A multi-model file (an NMR entry) reads as one conformer per
        # model, and every one of them would be written out, stacking all
        # models' atoms in the receptor PDBQT. Dock the first model only.
        extra_models = [conf.GetId() for conf in mol.GetConformers()][1:]
        if extra_models:
            logger.info(f"{file_path}: {len(extra_models) + 1} models, using the first")
            for conf_id in extra_models:
                mol.RemoveConformer(conf_id)

        # A structure RDKit cannot sanitize is still usable for a rigid receptor, so this
        # does not raise -- but it must not vanish either: the note travels with the
        # molecule so the caller can put it in the result's `warnings`.
        self.last_read_warnings = []
        try:
            Chem.SanitizeMol(mol)
        except Exception as e:
            note = f"RDKit could not sanitize {Path(file_path).name}: {e}"
            logger.warning("%s. Continuing with the unsanitized molecule.", note)
            self.last_read_warnings.append(note)

        return mol
    
    def clean_protein(
        self,
        mol: Any,
        remove_waters: bool = True,
        remove_heteroatoms: bool = False,
        keep_residues: Optional[List[str]] = None
    ) -> Any:
        """
        Clean protein structure by removing unwanted molecules.
        
        Args:
            mol: RDKit molecule (Chem.Mol)
            remove_waters: Remove water molecules
            remove_heteroatoms: Remove all heteroatoms (ligands, ions, etc.)
            keep_residues: List of residue names to keep (e.g., ['HEM', 'NAD'])
            
        Returns:
            Cleaned RDKit molecule (Chem.Mol)
        """
        mol = Chem.Mol(mol)
        
        # Get residue information
        atoms_to_remove = []
        keep_residues = keep_residues or []
        
        for atom in mol.GetAtoms():
            pdb_info = atom.GetPDBResidueInfo()
            if pdb_info:
                residue_name = pdb_info.GetResidueName().strip()
                is_hetero = pdb_info.GetIsHeteroAtom()
                
                # Remove waters
                if remove_waters and residue_name in WATER_RESIDUES:
                    atoms_to_remove.append(atom.GetIdx())
                    continue
                
                # Remove heteroatoms (but keep specified ones)
                if remove_heteroatoms and is_hetero:
                    if residue_name not in keep_residues:
                        atoms_to_remove.append(atom.GetIdx())
        
        # Remove atoms in reverse order
        if atoms_to_remove:
            logger.info(f"Removing {len(atoms_to_remove)} atoms (waters/heteroatoms)")
            editable_mol = Chem.EditableMol(mol)
            for idx in sorted(atoms_to_remove, reverse=True):
                editable_mol.RemoveAtom(idx)
            mol = editable_mol.GetMol()
        
        return mol
    
    def prepare_protein(
        self,
        mol: Any,
        ph: float = 7.4,
        add_hydrogens: bool = True,
        remove_waters: bool = True,
        remove_heteroatoms: bool = False,
        keep_residues: Optional[List[str]] = None
    ) -> Any:
        """
        Prepare protein for docking.
        
        Args:
            mol: RDKit molecule (Chem.Mol)
            ph: pH for protonation state
            add_hydrogens: Add explicit hydrogens
            remove_waters: Remove water molecules
            remove_heteroatoms: Remove heteroatoms (ligands, ions)
            keep_residues: Residue names to keep even if heteroatoms
            
        Returns:
            Prepared RDKit molecule (Chem.Mol)
        """
        mol = Chem.Mol(mol)
        
        # Step 1: Clean protein
        if remove_waters or remove_heteroatoms:
            mol = self.clean_protein(
                mol,
                remove_waters=remove_waters,
                remove_heteroatoms=remove_heteroatoms,
                keep_residues=keep_residues
            )
        
        # Step 2: Add hydrogens at specified pH
        if add_hydrogens:
            logger.info(f"Adding hydrogens at pH {ph}")
            mol = Chem.AddHs(mol, addCoords=True)
            
            # RDKit has no pH-dependent protonation. The trustworthy path gets it from
            # pdb2pqr/PROPKA; reaching here means that path failed, so the receptor is
            # protonated at RDKit's defaults and the entry reports `ph_applied: false`.
            logger.warning(
                "fallback path: pH %s was not applied, RDKit default protonation used", ph
            )
        
        # Step 3: Assign Gasteiger charges
        logger.info("Assigning Gasteiger partial charges")
        try:
            AllChem.ComputeGasteigerCharges(mol)
        except Exception as e:
            logger.warning(f"Failed to compute Gasteiger charges: {e}")
        
        return mol
    
    def save_as_pdb(self, mol: Any, output_path: str) -> str:
        """
        Save molecule as PDB file.
        
        Args:
            mol: RDKit molecule (Chem.Mol)
            output_path: Output PDB file path
            
        Returns:
            Path to saved file
        """
        ensure_directory(os.path.dirname(output_path))
        Chem.MolToPDBFile(mol, output_path)
        logger.info(f"Saved protein to {output_path}")
        return output_path
    
    def convert_to_pdbqt_manual(self, pdb_path: str, output_path: str) -> Dict[str, Any]:
        """
        Manual conversion from PDB to PDBQT for rigid receptor.
        
        Creates a simple PDBQT compatible with AutoDock/Vina/Moldina.
        For rigid receptors, we just need proper formatting with charges and atom types.
        
        Args:
            pdb_path: Input PDB file
            output_path: Output PDBQT file
            
        Returns:
            Dictionary with conversion info
        """
        logger.info("Using manual rigid receptor PDBQT conversion")
        
        # Read PDB file
        with open(pdb_path, 'r') as f:
            pdb_lines = f.readlines()
        
        # AutoDock atom type mapping
        def get_ad_type(element):
            mapping = {
                'H': 'HD', 'C': 'C', 'N': 'NA', 'O': 'OA',
                'S': 'SA', 'P': 'P', 'F': 'F', 'CL': 'Cl',
                'BR': 'Br', 'I': 'I', 'MG': 'Mg', 'CA': 'Ca',
                'MN': 'Mn', 'FE': 'Fe', 'ZN': 'Zn'
            }
            return mapping.get(element.upper(), 'C')
        
        # Write PDBQT
        ensure_directory(os.path.dirname(output_path))
        atom_count = 0
        
        with open(output_path, 'w') as out:
            # For rigid receptors, just ATOM lines with charges and types
            # No ROOT/ENDROOT/TORSDOF (those are for ligands)

            for line in pdb_lines:
                record = parse_pdb_atom_line(line)
                if record is None:
                    if line.startswith(('ATOM', 'HETATM')):
                        logger.warning(f"Skipping malformed line: {line.strip()}")
                    continue

                # Get AutoDock type
                ad_type = get_ad_type(record.element)

                # Rigid receptor: zero charge
                charge = 0.000

                # Write PDBQT line
                atom_count += 1
                out.write(f"ATOM  {atom_count:5d} {record.atom_name:>4s} {record.res_name:>3s} "
                         f"{record.chain}{record.res_num:>4s}    "
                         f"{record.x:8.3f}{record.y:8.3f}{record.z:8.3f}  1.00  0.00    {charge:+6.3f} {ad_type:>2s}\n")
        
        logger.info(f"Created rigid receptor PDBQT with {atom_count} atoms")
        return {
            "method": "manual_rigid",
            "success": True,
            "atom_count": atom_count
        }
    
    def normalised_pdb_text(self, protein_path: str) -> str:
        """The input structure as PDB text, whatever format it arrived in.

        mmCIF goes through gemmi (first model only, chain names shortened), which is the
        one normalisation route for both formats: feeding ``.cif`` straight to pdb2pqr
        works too, but then the ``.pdb`` and the ``.cif`` of one structure would travel
        through different readers and could disagree.
        """
        suffix = Path(protein_path).suffix.lower()
        if suffix in CIF_EXTENSIONS:
            return cif_to_pdb_text(protein_path)
        if suffix == '.pdb':
            return Path(protein_path).read_text(encoding='utf-8', errors='replace')
        raise ValueError(
            f"Unsupported file format: {suffix}. Supported: .pdb, .cif, .mmcif."
        )

    def prepare_protein_file(
        self,
        protein_path: str,
        output_path: str,
        ph: float = 7.4,
        add_hydrogens: bool = True,
        remove_waters: bool = True,
        remove_heteroatoms: bool = False,
        keep_residues: Optional[List[str]] = None,
        collided_with: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Prepare one receptor, through the trustworthy path or the labelled fallback.

        The result always says which chemistry really ran: ``conversion_method``,
        ``charges``, ``ph_applied`` and ``ph_method`` describe what was done rather than
        what was asked for, and ``preparation_version`` lets a reader tell results of this
        pipeline from older ones, whose affinities are not comparable with these.

        Raises only when neither path produced a receptor; the caller turns that into an
        entry in the batch's ``errors``.
        """
        logger.info(f"Preparing protein: {protein_path}")
        pdb_path = prepared_pdb_path(output_path)
        ensure_directory(os.path.dirname(output_path))
        warnings: List[str] = []
        if collided_with:
            warnings.append(
                f"output name disambiguated: {Path(protein_path).name} shares its stem "
                f"with {collided_with}, so this receptor was written to "
                f"{Path(output_path).name} rather than overwriting it"
            )

        source_text = self.normalised_pdb_text(protein_path)
        initial_atoms = count_atom_lines(source_text)

        entry: Dict[str, Any] = {
            "id": Path(protein_path).stem,
            "input_path": protein_path,
            "pdb_path": pdb_path,
            "pdbqt_path": output_path,
            "preparation_version": PREPARATION_VERSION,
            "initial_atoms": initial_atoms,
            "preparation_params": {
                "ph": ph,
                "add_hydrogens": add_hydrogens,
                "remove_waters": remove_waters,
                "remove_heteroatoms": remove_heteroatoms,
                "keep_residues": list(keep_residues) if keep_residues else [],
            },
            "tool_versions": tool_versions(),
        }

        try:
            self._prepare_through_polymer(
                source_text,
                entry,
                ph=ph,
                add_hydrogens=add_hydrogens,
                remove_waters=remove_waters,
                remove_heteroatoms=remove_heteroatoms,
                keep_residues=keep_residues,
                warnings=warnings,
            )
        except ReceptorPreparationError as exc:
            # The only route to the hand-written writer, and it is labelled as such: that
            # receptor has no partial charges and no applied pH, so it is never reported
            # as an ordinary success.
            logger.warning("%s: falling back to the manual writer: %s", protein_path, exc)
            self._prepare_through_fallback(
                protein_path, source_text, entry, warnings=warnings, reason=str(exc)
            )

        entry["final_atoms"] = count_atom_lines(
            Path(output_path).read_text(encoding="utf-8", errors="replace")
        )
        entry["atoms_removed"] = _dropped_atom_count(
            source_text, entry["dropped_residues"], remove_waters
        )
        entry["checksum"] = compute_file_checksum(output_path)
        entry["warnings"] = warnings
        return entry

    def _prepare_through_polymer(
        self, source_text, entry, *, ph, add_hydrogens, remove_waters, remove_heteroatoms,
        keep_residues, warnings
    ) -> None:
        """pdb2pqr/PROPKA, then Meeko's ``Polymer``. Raises ReceptorPreparationError."""
        with tempfile.TemporaryDirectory(prefix="receptor_") as scratch:
            normalised = Path(scratch) / "input.pdb"
            normalised.write_text(source_text, encoding="utf-8", newline="\n")
            pqr_text = run_pdb2pqr(
                normalised,
                Path(scratch) / "receptor.pqr",
                ph=ph,
                drop_water=remove_waters,
            )

        dropped = dropped_residue_names(source_text, pqr_text)
        dropped_ids = dropped_residue_ids(source_text, pqr_text)
        # Both read the PQR as pdb2pqr wrote it, so a dropped residue keeps its deposited
        # identity; only Meeko sees the renumbered text, because it is the one that reads the
        # residue field with int().
        for_meeko, renumbered = renumber_insertion_codes(pqr_text)
        build_receptor(for_meeko, entry["pdbqt_path"], entry["pdb_path"])

        warnings.extend(unhonoured_request_warnings(
            add_hydrogens=add_hydrogens,
            remove_heteroatoms=remove_heteroatoms,
            keep_residues=keep_residues,
            dropped=dropped,
        ))

        entry.update(
            conversion_method=METHOD_POLYMER,
            charges=CHARGE_METHOD_NAME,
            ph_applied=True,
            ph_method=PH_METHOD_NAME,
            dropped_residues=dropped,
            dropped_residue_ids=dropped_ids,
            renumbered_residues=renumbered,
        )

    def _prepare_through_fallback(
        self, protein_path, source_text, entry, *, warnings, reason
    ) -> None:
        """The hand-written rigid-receptor writer, reporting exactly what it did not do."""
        params = entry["preparation_params"]
        mol = self.read_protein(protein_path)
        warnings.extend(getattr(self, "last_read_warnings", []))
        mol = self.prepare_protein(
            mol,
            ph=params["ph"],
            add_hydrogens=params["add_hydrogens"],
            remove_waters=params["remove_waters"],
            remove_heteroatoms=params["remove_heteroatoms"],
            keep_residues=params["keep_residues"] or None,
        )
        self.save_as_pdb(mol, entry["pdb_path"])
        self.convert_to_pdbqt_manual(entry["pdb_path"], entry["pdbqt_path"])
        warnings.append(f"receptor prepared without charges and without applied pH: {reason}")
        entry.update(
            conversion_method=METHOD_MANUAL,
            charges="none",
            ph_applied=False,
            ph_method=None,
            dropped_residues=fallback_dropped_residue_names(
                source_text, params["remove_heteroatoms"], params["keep_residues"]
            ),
            fallback_reason=reason,
        )

    def prepare_proteins(
        self,
        protein_paths: List[str],
        output_dir: str,
        ph: float = 7.4,
        add_hydrogens: bool = True,
        remove_waters: bool = True,
        remove_heteroatoms: bool = False,
        keep_residues: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """Prepare several receptors, reporting honestly what each one got.

        Output paths are allocated before any work starts, so two inputs sharing a stem
        get two files instead of one silently overwriting the other.
        """
        ensure_directory(output_dir)

        results: List[Dict[str, Any]] = []
        errors: List[Dict[str, Any]] = []

        if not protein_paths:
            # One rule for an empty request: `failed` carrying the reason it is empty.
            errors.append(rule.empty_request_entry(["protein_paths"], "prepare"))

        for allocation in allocate_output_paths(protein_paths, output_dir):
            try:
                results.append(
                    self.prepare_protein_file(
                        protein_path=allocation.input_path,
                        output_path=allocation.pdbqt_path,
                        ph=ph,
                        add_hydrogens=add_hydrogens,
                        remove_waters=remove_waters,
                        remove_heteroatoms=remove_heteroatoms,
                        keep_residues=keep_residues,
                        collided_with=allocation.collided_with,
                    )
                )
            except Exception as e:
                logger.error(f"Error preparing {allocation.input_path}: {e}")
                errors.append({"protein": allocation.input_path, "error": str(e)})

        return {
            "status": batch_status(results, errors, total=len(protein_paths)),
            "prepared_proteins": results,
            "errors": errors,
            "successful": len(results),
            "failed": len(errors),
            "total": len(protein_paths),
            "preparation_version": PREPARATION_VERSION,
        }
