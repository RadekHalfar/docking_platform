"""
Ligand Preparer Service

This MCP server provides tools to prepare ligand molecules for AutoDock Vina docking.

Preparation steps (following AutoDock Vina best practices):
1. Read ligand from SDF/MOL/MOL2 file
2. Add explicit hydrogens at specified pH
3. Assign partial charges (Gasteiger)
4. Generate 3D conformer if needed
5. Detect and mark rotatable bonds
6. Convert to PDBQT format

An already-prepared ligand .pdbqt skips all of this and is used as-is.

Tool: prepare_ligands
- Prepares ligands for docking with AutoDock Vina
- Outputs PDBQT format with proper charges and rotatable bonds
"""
from __future__ import annotations
import os
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    from rdkit import Chem

try:
    from rdkit import Chem
    from rdkit.Chem import AllChem
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False
    Chem = None  # type: ignore

from common.utils import (
    ensure_directory, compute_file_checksum,
    sanitize_filename
)
from common.file_io import atomic_write_json
from common.tool_errors import MCPToolError
from services.ligand_preparer.status import (
    batch_status,
    empty_request_error,
    pose_status,
    skipped_pose_error,
    unusable_ligand_id_error,
    unwritable_format_error,
)

logger = logging.getLogger(__name__)

#: The version of this preparation pipeline. A result with no `preparation_version` key
#: predates versioning: readers treat it as unknown (None), not comparable with these, and
#: the Comparison view warns across versions.
PREPARATION_VERSION = 2

#: What Meeko and Open Babel both compute for a ligand. Vina's scoring function has no
#: electrostatic term and ignores this column, but a `nan` or a fabricated `0.000` would be a
#: lie about what was computed, and `ad4`/`vinardo` do read it.
CHARGE_METHOD = "gasteiger"

#: An already-prepared PDBQT the caller handed in: we did not compute its charges.
CHARGES_UNKNOWN = "unknown"

NO_CONVERTER_MESSAGE = "no PDBQT converter available"


class LigandPreparationError(ValueError):
    """A step refused the ligand, naming the tool that refused it."""

    def __init__(self, message: str, tool: str):
        super().__init__(message)
        self.tool = tool


def _tool_versions() -> Dict[str, str]:
    """The versions of the tools that really ran, for the result's provenance."""
    versions: Dict[str, str] = {}
    for module_name, reported_as in (
        ("rdkit", "rdkit"), ("meeko", "meeko"), ("dimorphite_dl", "dimorphite-dl")
    ):
        try:
            module = __import__(module_name)
        except ImportError:
            continue
        version = getattr(module, "__version__", "") or getattr(module, "VERSION", "")
        if version:
            versions[reported_as] = str(version)
    return versions


def _error_entry(ligand: Any, failure: Exception) -> Dict[str, Any]:
    """One `errors` entry: what failed, why, and which tool refused it.

    `tool` lets a caller tell a chemistry refusal from a missing converter without parsing
    the message; a failure that names no tool says so rather than guessing one.
    """
    return {
        "ligand": ligand,
        "error": str(failure),
        "tool": getattr(failure, "tool", "unknown"),
    }


def _remove_quietly(path: Optional[str]) -> None:
    """Delete a temporary file on the way out of a `finally`, without replacing the failure
    that sent us there with an error about the cleanup."""
    if not path:
        return
    try:
        os.remove(path)
    except OSError as failure:
        logger.warning("Could not remove the temporary file %s: %s", path, failure)


def _torsdof_of(text: str) -> Optional[int]:
    """The `TORSDOF` value of a PDBQT body, or None when it carries no such line.

    None means "unknown", never 0: a ligand really has zero rotatable bonds (water, benzene)
    and a converter that wrote no `TORSDOF` told us nothing, so reporting the second as 0
    would claim a fact nobody measured.
    """
    for line in text.splitlines():
        if line.startswith("TORSDOF"):
            try:
                return int(line.split()[1])
            except (IndexError, ValueError):
                return None
    return None


class LigandPreparer:
    """
    Prepares ligand molecules for AutoDock Vina docking.
    
    Uses RDKit for molecule processing and Meeko/OpenBabel for PDBQT conversion.
    Follows AutoDock Vina preparation guidelines.
    """
    
    def __init__(self, cache_dir: Optional[str] = None):
        """
        Initialize the ligand preparer.

        Args:
            cache_dir: Currently unused -- no caching is implemented for
                prepared ligands (unlike RCSBDownloader, which does cache).
                Accepted for constructor consistency with the other MCP
                services; the directory is still created if provided.
        """
        if not RDKIT_AVAILABLE:
            raise RuntimeError("RDKit is required but not installed. Install with: pip install rdkit")

        self.cache_dir = cache_dir  # write-only: never read anywhere in this class
        if cache_dir:
            ensure_directory(cache_dir)
    
    def _read_sdf_records(self, file_path: str) -> List[Any]:
        """
        Read every molecule record of an SDF file, in file order.

        Unlike read_ligand(), this does not discard extra records — an SDF
        with multiple `$$$$`-delimited molecules yields one entry per record,
        `None` where RDKit cannot read it, so a caller can name the record by
        its position in the file and keep the positions of the records after
        it.

        Raises:
            LigandPreparationError: If no record can be read
        """
        supplier = Chem.SDMolSupplier(file_path, removeHs=False)
        mols = list(supplier)
        if not any(mol is not None for mol in mols):
            # RDKit drops a record it cannot sanitize, so this is also how a chemistry
            # failure in the input arrives. It stays a typed failure naming the file.
            raise LigandPreparationError(f"No valid molecules in {file_path}", "rdkit")
        return mols

    def read_ligand(self, file_path: str) -> Any:
        """
        Read a single representative ligand molecule from file.

        For multi-molecule SDF files this intentionally returns only the
        first record — use prepare_ligands_from_file() to process every
        molecule in a multi-molecule SDF.

        Args:
            file_path: Path to ligand file (SDF, MOL, MOL2). A .pdbqt is not
                read into RDKit; prepare_ligands_from_file() uses it as-is.

        Returns:
            RDKit molecule object (Chem.Mol)

        Raises:
            ValueError: If file cannot be read or format unsupported
        """
        file_ext = Path(file_path).suffix.lower()

        if file_ext == '.sdf':
            mol = self._read_sdf_records(file_path)[0]
        elif file_ext == '.mol':
            mol = Chem.MolFromMolFile(file_path, removeHs=False)
        elif file_ext == '.mol2':
            mol = Chem.MolFromMol2File(file_path, removeHs=False)
        else:
            raise LigandPreparationError(f"Unsupported file format: {file_ext}", "rdkit")

        if mol is None:
            raise LigandPreparationError(
                f"Failed to read molecule from {file_path}", "rdkit"
            )

        return mol
    
    def prepare_molecule(
        self,
        mol: Any,
        ph: float = 7.4,
        add_hydrogens: bool = True,
        generate_3d: bool = True,
        optimize: bool = True
    ) -> Any:
        """
        Prepare molecule for docking.

        Args:
            mol: RDKit molecule (Chem.Mol)
            ph: pH the protonation state is predicted for
            add_hydrogens: Add explicit hydrogens (and with them, apply the pH)
            generate_3d: Generate 3D coordinates if missing
            optimize: Optimize 3D structure with MMFF

        Returns:
            Prepared RDKit molecule (Chem.Mol). It has a conformer whenever the input had
            one or ``generate_3d`` is true; ``generate_3d`` fills only a *missing* conformer,
            so a 2D input conformer is kept as it is.

        Raises:
            LigandPreparationError: the molecule cannot be sanitized, is more than one
                fragment, or could not be given 3D coordinates.
            LigandPreparationError: the protonation state at *ph* could not be decided.
        """
        prepared, _ = self._prepare_molecule_reported(
            mol, ph, add_hydrogens, generate_3d, optimize
        )
        return prepared

    def _prepare_molecule_reported(
        self,
        mol: Any,
        ph: float,
        add_hydrogens: bool,
        generate_3d: bool,
        optimize: bool,
    ) -> Tuple[Any, Dict[str, Any]]:
        """`prepare_molecule`, plus what it had to do to the molecule.

        The report is what the result reports: which repairs were applied, whether the pH
        really reached this molecule and by what method, and anything the caller should know.
        """
        # Imported here, not at module level: this package must stay importable without the
        # chemistry stack, so `status.py`'s pure rule is testable on the host.
        from services.ligand_preparer.chemistry import (
            PH_METHOD,
            protonate_at_ph,
            repair_metal_ligated_charges,
        )

        report: Dict[str, Any] = {
            "repairs": [], "ph_applied": False, "ph_method": None, "warnings": [],
        }
        mol = Chem.Mol(mol)  # never mutate the caller's molecule

        try:
            Chem.SanitizeMol(mol)
        except Exception as failure:
            raise LigandPreparationError(
                f"RDKit cannot sanitize the ligand: {failure}", "rdkit"
            ) from failure

        mol, repairs = repair_metal_ligated_charges(mol)
        report["repairs"] = repairs
        if repairs:
            try:
                Chem.SanitizeMol(mol)
            except Exception as failure:
                raise LigandPreparationError(
                    f"the ligand is not valid after the metal-charge repair: {failure}",
                    "rdkit",
                ) from failure

        fragments = Chem.GetMolFrags(mol)
        if len(fragments) > 1:
            # A salt or a counter-ion pair. Meeko refuses it too ("RDKit molecule has N
            # fragments. Must have 1."), and there is no single-molecule PDBQT to write.
            raise LigandPreparationError(
                f"the ligand is {len(fragments)} fragments. Must have 1: a salt or "
                "counter-ion pair has no single-molecule PDBQT; split it or give the "
                "ion-free molecule",
                "rdkit",
            )

        if add_hydrogens:
            mol = protonate_at_ph(mol, ph)
            report["ph_applied"] = True
            report["ph_method"] = PH_METHOD
            mol = Chem.AddHs(mol, addCoords=(mol.GetNumConformers() > 0))
        else:
            report["warnings"].append(
                f"pH {ph} was not applied: add_hydrogens is false, and a protonation state "
                "cannot be expressed without placing its hydrogens"
            )

        if mol.GetNumConformers() == 0 and generate_3d:
            logger.info("Generating 3D coordinates")
            params = AllChem.ETKDGv3()
            params.randomSeed = 42
            if AllChem.EmbedMolecule(mol, params) != 0:
                logger.warning("ETKDG failed, using basic embedding")
                AllChem.EmbedMolecule(mol, randomSeed=42, useRandomCoords=True)
            if mol.GetNumConformers() == 0:
                # Both attempts failed. Returning the molecule anyway would write a PDB of
                # nothing and report it as prepared.
                raise LigandPreparationError(
                    "RDKit could not generate 3D coordinates for the ligand", "rdkit"
                )

        if optimize and mol.GetNumConformers() > 0:
            try:
                AllChem.MMFFOptimizeMolecule(mol, maxIters=200)
            except Exception as mmff_failure:
                logger.warning(f"MMFF optimization failed: {mmff_failure}")
                try:
                    AllChem.UFFOptimizeMolecule(mol, maxIters=200)
                except Exception as uff_failure:
                    logger.warning(f"UFF optimization also failed: {uff_failure}")
                    report["warnings"].append(
                        f"geometry was not optimised (MMFF: {mmff_failure}; "
                        f"UFF: {uff_failure}); the input conformer is used as given"
                    )

        try:
            AllChem.ComputeGasteigerCharges(mol)
        except Exception as failure:
            # Meeko computes its own charges, so this is not fatal -- but it is not silent.
            logger.warning(f"Gasteiger charge calculation failed: {failure}")
            report["warnings"].append(f"RDKit could not compute Gasteiger charges: {failure}")

        return mol, report
    
    def save_as_pdb(self, mol: Any, output_path: str) -> str:
        """
        Save molecule as PDB file.
        
        Args:
            mol: RDKit molecule (Chem.Mol)
            output_path: Output PDB file path
            
        Returns:
            Path to saved file
        """
        Chem.MolToPDBFile(mol, output_path)
        return output_path
    
    def convert_to_pdbqt_meeko(self, pdb_path: str, output_path: str) -> Dict[str, Any]:
        """
        Convert PDB to PDBQT using Meeko.

        Meeko is the modern tool for preparing ligands for AutoDock Vina,
        replacing the old prepare_ligand4.py from MGLTools.

        Args:
            pdb_path: Input PDB file
            output_path: Output PDBQT file

        Returns:
            Dictionary with conversion info

        Raises:
            LigandPreparationError: Meeko refused the molecule, or produced no PDBQT. The
                output file is not written, so no caller ever sees a 0-byte "prepared"
                ligand reported as a success.
        """
        warnings: List[str] = []
        try:
            text = self._meeko_pdbqt_text(pdb_path, warnings)
        except ImportError as missing:
            logger.warning("Meeko is not available (%s); falling back to Open Babel", missing)
            return self.convert_to_pdbqt_obabel(
                pdb_path,
                output_path,
                fallback_reason=f"Meeko is not available ({missing}), so Open Babel "
                                "prepared this ligand instead",
            )

        self._write_pdbqt(output_path, text, "meeko")
        return {
            "method": "meeko",
            "rotatable_bonds": _torsdof_of(text),
            "charges": CHARGE_METHOD,
            "warnings": warnings,
        }

    def _meeko_pdbqt_text(self, pdb_path: str, warnings: List[str]) -> str:
        """The PDBQT Meeko makes of *pdb_path*, or a typed failure.

        `PDBQTWriterLegacy.write_string` returns `(text, success, error)`. Reading only
        `[0]` would turn a refused ligand into a 0-byte file reported as prepared, so both
        halves of the answer are honoured: `success` false **and** empty text are failures,
        each carrying Meeko's own message.
        """
        from meeko import MoleculePreparation, PDBQTWriterLegacy

        mol = Chem.MolFromPDBFile(pdb_path, removeHs=False)
        if mol is None:
            raise LigandPreparationError(
                f"RDKit could not read back the prepared PDB {pdb_path}", "rdkit"
            )

        if mol.GetNumAtoms() > 0:
            try:
                has_implicit = any(
                    atom.GetTotalNumHs() > atom.GetNumExplicitHs() for atom in mol.GetAtoms()
                )
                if has_implicit:
                    mol = Chem.AddHs(mol, addCoords=True)
            except Exception as failure:
                # Not fatal: Meeko can still type the heavy atoms. But the PDBQT may lack
                # polar hydrogens, so the result says so.
                logger.warning("AddHs failed for %s: %s", pdb_path, failure)
                warnings.append(
                    f"implicit hydrogens could not be made explicit before Meeko ran "
                    f"({failure}), so the PDBQT may lack polar hydrogens"
                )

        if mol.GetNumConformers() > 0:
            mol.GetConformer().Set3D(True)  # avoids Meeko's "2D molecule" warning

        preparator = MoleculePreparation()
        try:
            setups = preparator.prepare(mol)
        except Exception as failure:
            raise LigandPreparationError(f"Meeko refused the ligand: {failure}", "meeko") from failure
        if not setups:
            raise LigandPreparationError("Meeko produced no molecule setup", "meeko")

        text, succeeded, message = self._write_string_triple(
            PDBQTWriterLegacy.write_string(setups[0])
        )
        if not succeeded:
            raise LigandPreparationError(
                f"Meeko could not write a PDBQT: {message or 'no reason given'}", "meeko"
            )
        if not text.strip():
            raise LigandPreparationError(
                "Meeko reported success but produced an empty PDBQT"
                + (f": {message}" if message else ""),
                "meeko",
            )
        return text

    @staticmethod
    def _write_string_triple(answer: Any) -> Tuple[str, bool, str]:
        """Meeko's `(text, success, error)`, tolerant of the shorter shapes."""
        if isinstance(answer, tuple):
            text = answer[0] if len(answer) > 0 else ""
            succeeded = bool(answer[1]) if len(answer) > 1 else True
            message = str(answer[2]) if len(answer) > 2 and answer[2] else ""
            return str(text or ""), succeeded, message
        return str(answer or ""), True, ""

    @staticmethod
    def _write_pdbqt(output_path: str, text: str, tool: str) -> None:
        """Write a PDBQT, and never leave an empty file behind if it turns out to be one."""
        with open(output_path, 'w') as handle:
            handle.write(text)
        if os.path.getsize(output_path) == 0:
            os.remove(output_path)
            raise LigandPreparationError(f"{tool} produced an empty PDBQT", tool)

    def convert_to_pdbqt_obabel(
        self, pdb_path: str, output_path: str, fallback_reason: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Convert PDB to PDBQT using OpenBabel.

        Open Babel is a labelled fallback for a missing Meeko, not a second-choice
        converter: it is called without `-p`, because the protonation state was already
        decided at the requested pH upstream and `-p 7.4` would overwrite it.

        Args:
            pdb_path: Input PDB file
            output_path: Output PDBQT file
            fallback_reason: why Meeko did not run, reported in the result

        Returns:
            Dictionary with conversion info

        Raises:
            LigandPreparationError: Open Babel is missing, refused the file or did not
                finish. There is no further fallback: a PDBQT written by hand would carry no
                torsion tree, which the docking engine refuses outright ("PDBQT parsing
                error: Unknown or inappropriate tag found in flex residue or ligand").
        """
        cmd = ["obabel", pdb_path, "-O", output_path]
        try:
            completed = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        except FileNotFoundError as missing:
            raise LigandPreparationError(
                f"{NO_CONVERTER_MESSAGE}: Meeko did not run and Open Babel is not "
                f"installed ({missing})",
                "openbabel",
            ) from missing
        except subprocess.TimeoutExpired as hung:
            _remove_quietly(output_path)
            raise LigandPreparationError(
                f"{NO_CONVERTER_MESSAGE}: Meeko did not run and Open Babel did not finish "
                f"within {hung.timeout} s",
                "openbabel",
            ) from hung

        if completed.returncode != 0 or not os.path.exists(output_path):
            logger.error(
                "OpenBabel failed (exit %s): %s", completed.returncode, completed.stderr
            )
            if os.path.exists(output_path):
                os.remove(output_path)
            raise LigandPreparationError(
                f"{NO_CONVERTER_MESSAGE}: Meeko did not run and Open Babel failed "
                f"(exit {completed.returncode}): {completed.stderr.strip()}",
                "openbabel",
            )

        if os.path.getsize(output_path) == 0:
            os.remove(output_path)
            raise LigandPreparationError(
                f"{NO_CONVERTER_MESSAGE}: Open Babel exited 0 but wrote an empty PDBQT",
                "openbabel",
            )

        info = {
            "method": "openbabel",
            "rotatable_bonds": self._count_rotatable_bonds_from_pdbqt(output_path),
            "charges": CHARGE_METHOD,
        }
        if fallback_reason:
            info["fallback_reason"] = fallback_reason
        return info


    _SUPPORTED_POSE_FORMATS = ("sdf", "pdb", "mol2")

    def convert_docked_poses(
        self,
        pose_results: List[Dict[str, Any]],
        output_dir: str,
        formats: Tuple[str, ...] = _SUPPORTED_POSE_FORMATS,
    ) -> Dict[str, Any]:
        """
        Convert each ligand's docked-pose PDBQT (all Vina/Moldina modes) into
        one multi-pose file per requested format (default: SDF, PDB, MOL2 --
        PDBQT itself is never included here since it's already the native,
        unconverted file the `dock` step wrote).

        Uses Meeko's PDBQT->RDKit round trip (the REMARK SMILES Meeko embeds
        when it originally wrote the ligand PDBQT) to restore proper bond
        orders/aromaticity -- something the PDBQT file alone doesn't carry --
        parsing the PDBQT once and writing every requested format from the
        same in-memory molecule. Falls back to OpenBabel (no per-pose
        affinity/RMSD metadata, and formats converted independently straight
        from the PDBQT) if the Meeko round trip fails, e.g. for ligands that
        weren't prepared by Meeko originally.

        Args:
            pose_results: Per-ligand docking result dicts as produced by
                MoldinaRunner (``ligand_id``, ``output_path`` pointing at the
                multi-model docked-pose PDBQT, and ``modes`` -- a list of
                {mode, affinity, rmsd_lb, rmsd_ub} in pose order).
            output_dir: Directory to write ``<ligand_id>_poses.<format>``
                files to.
            formats: Which formats to write. A name this service cannot write
                is reported in ``errors``, never replaced by the ones it can,
                so a caller that asked for ``pdbqt`` is not handed sdf, pdb
                and mol2 in silence.

        Returns:
            Dictionary with per-ligand conversion results and any errors.
        """
        ensure_directory(output_dir)
        unwritable = tuple(f for f in formats if f not in self._SUPPORTED_POSE_FORMATS)
        formats = tuple(f for f in formats if f in self._SUPPORTED_POSE_FORMATS)

        converted = []
        errors: List[Dict[str, Any]] = []

        # A format this service cannot write is reported, never replaced by the ones it can:
        # a caller that asked for `pdbqt` must not be handed sdf, pdb and mol2 in silence.
        errors.extend(unwritable_format_error(fmt, self._SUPPORTED_POSE_FORMATS)
                      for fmt in unwritable)

        if not pose_results:
            # One rule for an empty request: `failed` carrying the reason it is empty.
            errors.extend(empty_request_error("pose_results", "convert"))

        for pose in pose_results:
            ligand_id = pose.get("ligand_id")
            pose_path = pose.get("output_path")
            if not pose_path or not os.path.exists(pose_path):
                # Named in `errors`, so a job whose poses never reach the viewer does not
                # report `ok` with an empty `errors` list.
                errors.append(skipped_pose_error(ligand_id, pose_path))
                continue

            modes = pose.get("modes") or []
            try:
                clean_id = sanitize_filename(ligand_id)
            except (TypeError, ValueError):
                # One entry's unusable id is that entry's failure; raising here would lose
                # every other ligand's poses with the whole call.
                errors.append(unusable_ligand_id_error(ligand_id))
                continue
            output_paths = {
                fmt: os.path.join(output_dir, f"{clean_id}_poses.{fmt}") for fmt in formats
            }

            try:
                method = self._write_poses_meeko(pose_path, modes, output_paths)
            except Exception as e:
                logger.warning(f"Meeko pose conversion failed for {ligand_id}: {e}; falling back to OpenBabel")
                try:
                    method = self._write_poses_obabel(pose_path, output_paths)
                except Exception as e2:
                    logger.error(f"OpenBabel pose conversion also failed for {ligand_id}: {e2}")
                    errors.append({"ligand_id": ligand_id, "error": str(e2)})
                    continue

            entry = {
                "ligand_id": ligand_id,
                "num_poses": len(modes) or None,
                "conversion_method": method,
            }
            for fmt, path in output_paths.items():
                if os.path.exists(path):
                    entry[f"{fmt}_path"] = path
            converted.append(entry)

        return {
            "converted": converted,
            "errors": errors,
            "status": pose_status(converted, errors),
        }

    def _write_poses_meeko(
        self,
        pose_pdbqt_path: str,
        modes: List[Dict[str, Any]],
        output_paths: Dict[str, str]
    ) -> str:
        """
        Round-trip a docked-pose PDBQT back to RDKit once (bond orders
        restored via the embedded Meeko REMARK SMILES), then write every
        requested format from that single parse: SDF/PDB directly (one pose
        per record/MODEL, tagged with its affinity/RMSD from the parsed
        docking log -- PDB has no property mechanism to carry it, only SDF
        does), and MOL2 derived from the SDF this call just wrote (OpenBabel
        has no bond-order perception of its own to lose that way, unlike
        converting straight from PDBQT).
        """
        from meeko import PDBQTMolecule, RDKitMolCreate

        pdbqt_mol = PDBQTMolecule.from_file(pose_pdbqt_path, skip_typing=True)
        mol_list = RDKitMolCreate.from_pdbqt_mol(pdbqt_mol)
        if not mol_list:
            raise ValueError("Meeko produced no RDKit molecules from pose file")
        mol = RDKitMolCreate.combine_rdkit_mols(mol_list)

        # MOL2 has no RDKit writer -- it's derived below from an SDF, so one
        # must exist even if the caller didn't request "sdf" as an output.
        sdf_path = output_paths.get("sdf")
        temp_sdf_fd = None
        if sdf_path is None and "mol2" in output_paths:
            base_dir = os.path.dirname(next(iter(output_paths.values())))
            temp_sdf_fd, sdf_path = tempfile.mkstemp(suffix=".sdf", dir=base_dir)
        pdb_path = output_paths.get("pdb")

        # Everything that can raise after `mkstemp` lives inside this `try`, so a refused
        # MOL2 conversion releases the descriptor and removes the temporary file.
        try:
            self._write_pose_records(mol, modes, sdf_path, pdb_path)
            if "mol2" in output_paths:
                self._sdf_to_mol2(sdf_path, output_paths["mol2"])
        finally:
            if temp_sdf_fd is not None:
                os.close(temp_sdf_fd)
                _remove_quietly(sdf_path)

        return "meeko"

    def _write_pose_records(
        self,
        mol: Any,
        modes: List[Dict[str, Any]],
        sdf_path: Optional[str],
        pdb_path: Optional[str],
    ) -> None:
        """Write one record per docked pose to whichever of the two writers was asked for,
        each pose tagged with its affinity and RMSD from the parsed docking log."""
        sdf_writer = Chem.SDWriter(sdf_path) if sdf_path else None
        pdb_writer = Chem.PDBWriter(pdb_path, flavor=1) if pdb_path else None
        try:
            for conformer in mol.GetConformers():
                conf_id = conformer.GetId()
                mode = modes[conf_id] if conf_id < len(modes) else {}
                mol.SetProp("mode_index", str(mode.get("mode", conf_id + 1)))
                mol.SetProp("affinity", str(mode.get("affinity", "")))
                mol.SetProp("rmsd_lb", str(mode.get("rmsd_lb", "")))
                mol.SetProp("rmsd_ub", str(mode.get("rmsd_ub", "")))
                if sdf_writer:
                    sdf_writer.write(mol, confId=conf_id)
                if pdb_writer:
                    pdb_writer.write(mol, confId=conf_id)
        finally:
            if sdf_writer:
                sdf_writer.close()
            if pdb_writer:
                pdb_writer.close()

    def _sdf_to_mol2(self, sdf_path: str, mol2_path: str) -> None:
        """Derive MOL2 from an already-written SDF (which carries the
        Meeko-restored bond orders) rather than letting OpenBabel re-derive
        connectivity from the raw PDBQT on its own."""
        cmd = ["obabel", sdf_path, "-O", mol2_path]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if result.returncode != 0 or not os.path.exists(mol2_path):
            raise MCPToolError(
                f"OpenBabel SDF->MOL2 conversion failed (exit {result.returncode}): {result.stderr}"
            )

    def _write_poses_obabel(self, pose_pdbqt_path: str, output_paths: Dict[str, str]) -> str:
        """
        Fallback pose conversion via OpenBabel when the Meeko round trip
        fails. No per-pose affinity/RMSD metadata (OpenBabel doesn't know
        about it) -- the viewer falls back to showing poses without per-pose
        scores. Each requested format is converted independently straight
        from the PDBQT (there's no shared RDKit mol to derive them from, the
        way the Meeko path does).
        """
        for fmt, path in output_paths.items():
            cmd = ["obabel", pose_pdbqt_path, "-O", path]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if result.returncode != 0 or not os.path.exists(path):
                raise MCPToolError(
                    f"OpenBabel pose conversion to {fmt} failed (exit {result.returncode}): {result.stderr}"
                )
        return "openbabel"

    def _count_rotatable_bonds_from_pdbqt(self, pdbqt_path: str) -> Optional[int]:
        """The PDBQT's `TORSDOF`, or None when the file does not carry one.

        None, not 0: a ligand with no rotatable bonds really reports `TORSDOF 0`, and a
        converter that wrote no line at all told us nothing. The caller turns None into a
        warning rather than a count nobody computed.
        """
        try:
            with open(pdbqt_path, 'r') as handle:
                return _torsdof_of(handle.read())
        except OSError as failure:
            logger.warning("Cannot read %s for its TORSDOF: %s", pdbqt_path, failure)
            return None
    
    def _prepare_mol(
        self,
        mol: Any,
        ligand_id: str,
        input_path: str,
        output_dir: str,
        ph: float,
        add_hydrogens: bool,
        generate_3d: bool,
        optimize: bool,
        extra: Optional[Dict[str, Any]] = None,
        claimed: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """
        Prepare an already-read RDKit Mol into PDB + PDBQT + a result dict.

        Shared by prepare_ligand() (single molecule per file) and
        prepare_ligands_from_file() (one or more molecules per file).
        """
        ligand_id_clean = sanitize_filename(ligand_id)
        pdbqt_path = os.path.join(output_dir, f"{ligand_id_clean}.pdbqt")
        self._check_output_free(claimed, pdbqt_path, input_path, ligand_id)

        logger.info(f"Preparing {ligand_id}")
        mol, report = self._prepare_molecule_reported(
            mol, ph, add_hydrogens, generate_3d, optimize
        )

        # Save intermediate PDB. The PDBQT is made from this file rather than from the
        # molecule directly: RDKit's PDB reader re-perceives bond orders and metal
        # coordination, which is lossless for ordinary ligands and the only route a
        # metal-containing one survives.
        pdb_path = os.path.join(output_dir, f"{ligand_id_clean}_prepared.pdb")
        self.save_as_pdb(mol, pdb_path)

        # Convert to PDBQT
        conversion_info = self.convert_to_pdbqt_meeko(pdb_path, pdbqt_path)

        # Compute checksum
        checksum = compute_file_checksum(pdbqt_path)

        warnings = list(report["warnings"]) + list(conversion_info.get("warnings", []))
        rotatable_bonds = conversion_info.get("rotatable_bonds")
        if rotatable_bonds is None:
            warnings.append(
                "the converted PDBQT carries no TORSDOF line, so the rotatable-bond count "
                "is unknown"
            )

        result = {
            "id": ligand_id,
            "input_path": input_path,
            "pdb_path": pdb_path,
            "pdbqt_path": pdbqt_path,
            "checksum": checksum,
            "rotatable_bonds": rotatable_bonds,
            "conversion_method": conversion_info.get("method", "unknown"),
            "preparation_version": PREPARATION_VERSION,
            "charges": conversion_info.get("charges", CHARGE_METHOD),
            "ph_applied": report["ph_applied"],
            "ph_method": report["ph_method"],
            "repairs": report["repairs"],
            "warnings": warnings,
            "tool_versions": _tool_versions(),
            "preparation_params": {
                "ph": ph,
                "add_hydrogens": add_hydrogens,
                "generate_3d": generate_3d,
                "optimize": optimize
            }
        }
        if conversion_info.get("fallback_reason"):
            result["fallback_reason"] = conversion_info["fallback_reason"]
        if extra:
            result.update(extra)
        if claimed is not None:
            claimed[pdbqt_path] = input_path

        return result

    @staticmethod
    def _check_output_free(
        claimed: Optional[Dict[str, str]], pdbqt_path: str, input_path: str, ligand_id: str
    ) -> None:
        """Refuse to write *pdbqt_path* if another input of the same batch
        already produced it.

        The receptor batch renames a colliding output to `__<n>` with a warning
        (`protein_preparer.naming`); this one refuses, on purpose: the Workflow allocates
        ligand ids up front (``allocate_ligand_inputs``), and copies of one ligand share one
        input, which the Workflow prepares once, so only two *different* inputs can
        reach here with one id -- and docking them under one name would mix them up.

        Prepared files are named after the input's
        stem, so x.sdf and x.pdbqt (common in a folder that keeps both)
        would otherwise overwrite each other's prepared/x.pdbqt."""
        owner = (claimed or {}).get(pdbqt_path)
        if owner is not None and owner != input_path:
            raise ValueError(
                f"{input_path} would overwrite the prepared ligand from {owner} "
                f"(both named '{ligand_id}'); rename one"
            )

    def _use_prepared_pdbqt(
        self, input_path: str, output_dir: str, claimed: Optional[Dict[str, str]] = None
    ) -> Dict[str, Any]:
        """
        Take an already-prepared ligand PDBQT as-is: check that it holds one
        ligand, copy it next to the other prepared ligands, and describe it
        like _prepare_mol() does. pH/hydrogens/3D/optimize are not applied.

        Raises:
            ValueError: for multi-model files (docking output) and for files
                without a ligand torsion tree (e.g. a receptor PDBQT).
        """
        with open(input_path, "r", errors="replace") as f:
            records = [line.split(maxsplit=1)[0] for line in f if line.strip()]

        models = records.count("MODEL")
        if models:
            raise ValueError(
                f"{input_path} contains {models} poses (docking output?); "
                "give one prepared ligand per file"
            )
        if "ROOT" not in records or "TORSDOF" not in records:
            raise ValueError(
                f"{input_path} is not a ligand PDBQT (no ROOT/TORSDOF; a receptor?)"
            )
        if "ATOM" not in records and "HETATM" not in records:
            raise ValueError(f"{input_path} has no atoms")

        ligand_id = Path(input_path).stem
        pdbqt_path = os.path.join(output_dir, f"{sanitize_filename(ligand_id)}.pdbqt")
        self._check_output_free(claimed, pdbqt_path, input_path, ligand_id)
        if os.path.abspath(input_path) != os.path.abspath(pdbqt_path):
            shutil.copyfile(input_path, pdbqt_path)
        if claimed is not None:
            claimed[pdbqt_path] = input_path

        return {
            "id": ligand_id,
            "input_path": input_path,
            "pdb_path": None,
            "pdbqt_path": pdbqt_path,
            "checksum": compute_file_checksum(pdbqt_path),
            "rotatable_bonds": self._count_rotatable_bonds_from_pdbqt(pdbqt_path),
            "conversion_method": "provided",
            "preparation_version": PREPARATION_VERSION,
            # We did not protonate this file and did not compute its charges, so the result
            # claims neither.
            "charges": CHARGES_UNKNOWN,
            "ph_applied": False,
            "ph_method": None,
            "repairs": [],
            "warnings": [],
            "tool_versions": _tool_versions(),
            "preparation_params": {},
            "note": "used as-is; pH/hydrogens/3D/optimize not applied",
        }

    def prepare_ligand(
        self,
        input_path: str,
        output_dir: str,
        ph: float = 7.4,
        add_hydrogens: bool = True,
        generate_3d: bool = True,
        optimize: bool = True,
        claimed: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """
        Prepare a single ligand for docking.

        For multi-molecule SDF files this only prepares the first molecule —
        use prepare_ligands_from_file() to prepare every molecule in a file.

        Args:
            input_path: Path to input ligand file
            output_dir: Directory for output files
            ph: pH for protonation
            add_hydrogens: Add explicit hydrogens
            generate_3d: Generate 3D coordinates if missing
            optimize: Optimize geometry
            claimed: prepared PDBQT path -> input path, shared across one
                batch so same-named inputs don't overwrite each other

        Returns:
            Dictionary with prepared ligand info
        """
        ensure_directory(output_dir)

        logger.info(f"Reading ligand from {input_path}")
        mol = self.read_ligand(input_path)
        ligand_name = Path(input_path).stem

        return self._prepare_mol(
            mol, ligand_name, input_path, output_dir,
            ph, add_hydrogens, generate_3d, optimize, claimed=claimed
        )

    def prepare_ligands_from_file(
        self,
        input_path: str,
        output_dir: str,
        ph: float = 7.4,
        add_hydrogens: bool = True,
        generate_3d: bool = True,
        optimize: bool = True,
        claimed: Optional[Dict[str, str]] = None,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        Prepare every ligand molecule contained in a single input file.

        For .mol/.mol2 (always one molecule) and single-molecule SDF files,
        this behaves exactly like prepare_ligand() and returns one result
        with the same id/filenames as before. For an SDF containing multiple
        `$$$$`-delimited molecules, each valid molecule is prepared with a
        unique id ("{stem}_{index}") so output files never collide; a
        molecule that fails to prepare is recorded as an error without
        aborting the rest of the file. A .pdbqt is already prepared and is
        used as-is (see _use_prepared_pdbqt()).

        Returns:
            (results, errors) — results is a list of prepared-ligand dicts
            (possibly empty), errors is a list of {"ligand", "error"} dicts
            for molecules that failed to prepare.
        """
        ensure_directory(output_dir)

        file_ext = Path(input_path).suffix.lower()
        stem = Path(input_path).stem

        if file_ext == '.pdbqt':
            return [self._use_prepared_pdbqt(input_path, output_dir, claimed)], []

        if file_ext != '.sdf':
            result = self.prepare_ligand(
                input_path, output_dir, ph, add_hydrogens, generate_3d, optimize, claimed
            )
            return [result], []

        mols = self._read_sdf_records(input_path)

        if len(mols) == 1:
            result = self._prepare_mol(
                mols[0], stem, input_path, output_dir,
                ph, add_hydrogens, generate_3d, optimize, claimed=claimed
            )
            return [result], []

        results: List[Dict[str, Any]] = []
        errors: List[Dict[str, Any]] = []
        total = len(mols)
        for index, mol in enumerate(mols, start=1):
            ligand_id = f"{stem}_{index}"
            if mol is None:
                # A record RDKit cannot read is reported by its position in the file, and
                # the records after it keep theirs: an id names the record it came from.
                logger.error(f"Cannot read molecule {index}/{total} from {input_path}")
                errors.append(_error_entry(
                    f"{input_path} (molecule {index}/{total})",
                    LigandPreparationError("RDKit cannot read this record", "rdkit"),
                ))
                continue
            sdf_title = mol.GetProp("_Name") if mol.HasProp("_Name") else ""
            try:
                result = self._prepare_mol(
                    mol, ligand_id, input_path, output_dir,
                    ph, add_hydrogens, generate_3d, optimize,
                    extra={
                        "source_file": input_path,
                        "molecule_index": index,
                        "molecule_count": total,
                        "sdf_title": sdf_title or None,
                    },
                    claimed=claimed,
                )
                results.append(result)
            except Exception as e:
                logger.error(
                    f"Failed to prepare molecule {index}/{total} from {input_path}: {e}"
                )
                errors.append(
                    _error_entry(f"{input_path} (molecule {index}/{total})", e)
                )

        return results, errors

    def prepare_ligands(
        self,
        ligand_paths: List[str],
        output_dir: str = "./data/prepared",
        ph: float = 7.4,
        add_hydrogens: bool = True,
        generate_3d: bool = True,
        optimize: bool = True
    ) -> Dict[str, Any]:
        """
        Prepare multiple ligands for docking.

        This is the main tool method exposed via MCP. A single input path
        pointing at a multi-molecule SDF file expands into multiple prepared
        ligands — see prepare_ligands_from_file(). A path given more than
        once is prepared once per listing, rewriting its own file; the
        Workflow gives copies of a ligand once.

        Args:
            ligand_paths: List of paths to ligand files
            output_dir: Directory for output files
            ph: pH for protonation
            add_hydrogens: Add explicit hydrogens
            generate_3d: Generate 3D coordinates if missing
            optimize: Optimize geometry

        Returns:
            Dictionary with preparation results
        """
        ensure_directory(output_dir)

        prepared_ligands = []
        errors = []
        claimed: Dict[str, str] = {}  # prepared pdbqt_path -> input that wrote it

        if not ligand_paths:
            # Zero work is not success, and a failure always says why.
            errors.extend(empty_request_error("ligand_paths", "prepare"))

        for ligand_path in ligand_paths:
            try:
                mol_results, mol_errors = self.prepare_ligands_from_file(
                    ligand_path, output_dir, ph, add_hydrogens, generate_3d, optimize, claimed
                )
                prepared_ligands.extend(mol_results)
                errors.extend(mol_errors)
            except Exception as e:
                logger.error(f"Failed to prepare {ligand_path}: {e}")
                errors.append(_error_entry(ligand_path, e))

        # Prepare response
        response = {
            "prepared_ligands": prepared_ligands,
            "total": len(ligand_paths),
            "total_ligands": len(prepared_ligands),
            "successful": len(prepared_ligands),
            "failed": len(errors),
            "errors": errors,
            "status": batch_status(prepared_ligands, errors, total=len(ligand_paths)),
            "preparation_version": PREPARATION_VERSION,
        }
        
        # Save metadata
        metadata_path = os.path.join(output_dir, "preparation_meta.json")
        atomic_write_json(metadata_path, response)
        
        return response
