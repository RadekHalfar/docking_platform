"""The trustworthy receptor path: pdb2pqr/PROPKA protonation, then Meeko's `Polymer`.

AutoDock Vina needs a receptor whose atoms carry real AutoDock types; the AD4 and Vinardo
scoring functions additionally read the partial charges. This module produces both:

1. ``pdb2pqr --ff=AMBER --titration-state-method=propka --with-ph=<ph>`` protonates the
   structure at the requested pH -- PROPKA predicts each titratable residue's pKa from its
   local environment -- and writes a PQR carrying AMBER partial charges.
2. Meeko's ``Polymer.from_pqr_string`` reads that PQR against Meeko's residue templates and
   assigns AutoDock atom types, which ``PDBQTWriterLegacy`` exports as the receptor PDBQT.
   ``Polymer.to_pdb`` writes the matching all-hydrogen PDB that the viewer and the Docking
   Box picker read, so they see the same atoms and protonation as the docked receptor.

pdb2pqr drops every non-standard residue, because it has no force-field parameters for one.
That is required when redocking a native ligand (the ligand must leave the pocket), but it
means a cofactor cannot be kept: the caller is told which residues were dropped rather than
left to discover it. Keeping a cofactor needs a Meeko residue template per cofactor.

Every failure here is typed, so the caller can fall back to the labelled hand-written writer
deliberately instead of returning a success-shaped default.
"""
from __future__ import annotations

import logging
import os
import subprocess
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from common.file_io import retry_while_busy
from common.tool_errors import MCPToolError

logger = logging.getLogger(__name__)

#: Force field for pdb2pqr. AMBER is the AutoDock-family standard, so its per-atom charges
#: are on the force field AD4's electrostatic term expects. PARSE targets Poisson-Boltzmann
#: electrostatics and CHARMM a different atom-naming convention.
FORCE_FIELD = "AMBER"
#: The only titration-state method pdb2pqr 3.8 offers, and the one that makes `ph` real.
TITRATION_METHOD = "propka"
PH_METHOD_NAME = "propka"
CHARGE_METHOD_NAME = "amber"

#: pdb2pqr on a 306-residue receptor takes ~2.5 s; the ceiling is for a pathological input.
PDB2PQR_TIMEOUT_SECONDS = 600

#: Residue names treated as water, dropped when `remove_waters` asks for it.
WATER_RESIDUES = ("HOH", "WAT", "H2O", "DOD")


class ReceptorPreparationError(MCPToolError):
    """A step of the trustworthy receptor path failed, with the reason it failed."""


class Pdb2pqrFailed(ReceptorPreparationError):
    """pdb2pqr could not protonate the structure."""


class PolymerBuildFailed(ReceptorPreparationError):
    """Meeko could not build a `Polymer` from the protonated structure."""


class ReceptorWriteFailed(ReceptorPreparationError):
    """Meeko built the `Polymer` but no receptor PDBQT came out of it."""


def run_pdb2pqr(
    input_path: Any,
    pqr_path: Any,
    ph: float,
    drop_water: bool,
) -> str:
    """Protonate *input_path* at *ph* and return the PQR text written to *pqr_path*.

    Raises :class:`Pdb2pqrFailed` on a non-zero exit **or** on an exit code of zero that
    produced no output file: a receptor that does not exist is never reported as made.
    """
    pqr_path = Path(pqr_path)
    command: List[str] = [
        "pdb2pqr",
        f"--ff={FORCE_FIELD}",
        f"--titration-state-method={TITRATION_METHOD}",
        f"--with-ph={ph}",
        "--keep-chain",
    ]
    if drop_water:
        command.append("--drop-water")
    command += [str(input_path), str(pqr_path)]

    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=PDB2PQR_TIMEOUT_SECONDS,
            check=False,
        )
    except OSError as exc:  # pdb2pqr missing from the image
        raise Pdb2pqrFailed(f"pdb2pqr could not be run: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise Pdb2pqrFailed(
            f"pdb2pqr timed out after {PDB2PQR_TIMEOUT_SECONDS}s"
        ) from exc

    if completed.returncode != 0:
        raise Pdb2pqrFailed(
            f"pdb2pqr exited {completed.returncode}: {_last_meaningful_line(completed.stderr)}"
        )
    if not pqr_path.exists() or pqr_path.stat().st_size == 0:
        raise Pdb2pqrFailed(
            "pdb2pqr exited 0 but wrote no PQR: "
            f"{_last_meaningful_line(completed.stderr) or 'no output'}"
        )
    return pqr_path.read_text(encoding="utf-8")


#: Line openings that mark pdb2pqr's own complaint in its chatty stderr.
_REASON_MARKERS = ("ERROR", "CRITICAL", "RuntimeError", "ValueError", "Traceback")


def _last_meaningful_line(stderr: str) -> str:
    """The most informative tail of pdb2pqr's chatty stderr, for a one-line reason.

    Its stderr ends in a traceback whose last line is often the bare exception class
    (``RuntimeError``, which pdb2pqr raises ``from err``), while the cause it was raised for
    sits above it — "Too few atoms present to reconstruct or cap residue PRO A 552 … missing
    backbone atoms", for example. A reason a reader can act on is the last marked line that
    carries a message of its own; a bare class is the fallback, and better than silence.
    """
    lines = [line.strip() for line in (stderr or "").splitlines() if line.strip()]
    marked = [line for line in lines if line.startswith(_REASON_MARKERS)]
    for line in reversed(marked):
        _marker, _colon, message = line.partition(":")
        if message.strip():
            return line
    if marked:
        return marked[-1]
    return lines[-1] if lines else ""


#: The residue-number field of an atom line: columns 23-26 hold the digits, 27 the insertion
#: code. Meeko 0.8 hands the whole field to `int()`, which is why a code has to go.
_RESIDUE_FIELD = slice(22, 27)
#: The largest number the residue-number field holds. The number is written right-aligned
#: across the whole field (columns 23-27), so four digits still leave the space that separates
#: it from the chain letter: Meeko reads a PQR row by splitting it on whitespace, and
#: ``LYS A4661`` would shift every field after it into the wrong place.
_MAX_RESIDUE_NUMBER = 9999


def _atom_line(line: str) -> bool:
    return line.startswith(("ATOM", "HETATM")) and len(line) >= 27


def _residue_field(line: str) -> str:
    """The residue-number field as the file carries it, insertion code included."""
    return line[_RESIDUE_FIELD].strip()


def renumber_insertion_codes(pqr_text: str) -> Tuple[str, Dict[str, int]]:
    """*pqr_text* with every non-integer residue field replaced by a free integer, and the
    map from the deposited identity ("<chain>/<field>") to the number it was given.

    Returns the text unchanged and an empty map when every residue field is already an
    integer, so a receptor without insertion codes is byte-identical to before.

    pdb2pqr writes a deposited insertion code into the residue-number field as it stands
    (``100A``), and Meeko 0.8 reads that field with ``int()``, so every chymotrypsin-numbered
    receptor could otherwise only reach the labelled fallback. The number is chosen per chain,
    one above the largest integer that chain already carries, counting up: it collides with no
    residue of that chain, and `renumbered_residues` in the result is the way back to the
    deposited identity.
    """
    lines = pqr_text.splitlines(keepends=True)
    # A decimal check, not ``isdigit``: the latter is true for a superscript, which ``int`` then
    # refuses, so a structure carrying one would end preparation with a bare ValueError. Such a
    # field is not a number this file format means, so it is renumbered like an insertion code.
    coded = {
        (line[21], _residue_field(line))
        for line in lines
        if _atom_line(line) and not _residue_field(line).lstrip("-").isdecimal()
    }
    if not coded:
        return pqr_text, {}

    highest: Dict[str, int] = {}
    for line in lines:
        if not _atom_line(line):
            continue
        field = _residue_field(line)
        if field.lstrip("-").isdecimal():
            chain = line[21]
            highest[chain] = max(highest.get(chain, 0), int(field))

    given: Dict[str, int] = {}
    for chain, field in sorted(coded):
        number = highest.get(chain, 0) + 1
        if number > _MAX_RESIDUE_NUMBER:
            raise ReceptorPreparationError(
                f"renumbering chain {chain} residue {field} needs number {number}, which does "
                f"not fit the PQR's residue-number columns"
            )
        given[f"{chain}/{field}"] = number
        highest[chain] = number

    renumbered = []
    for line in lines:
        if _atom_line(line):
            number = given.get(f"{line[21]}/{_residue_field(line)}")
            if number is not None:
                line = f"{line[:22]}{number:>5d}{line[27:]}"
        renumbered.append(line)
    return "".join(renumbered), given


def dropped_residue_names(source_text: str, pqr_text: str) -> List[str]:
    """Residue names present in the input structure but absent from the PQR.

    Compared by name, so a residue dropped from one chain while a same-named one survives in
    another is not reported here: `dropped_residue_ids` is the field that sees it. This one
    keeps its name-only meaning for its readers (the atom-count report, the redocking tier's
    receptor facts): it asks which residue *names* the PQR no longer holds anywhere, so a name
    kept in one chain is not a loss here even when one chain's copy went.

    Waters are excluded: dropping them is what `remove_waters` asks for, and they are
    reported through the atom counts rather than as a surprise.
    """
    before = {name for _chain, _number, name in _residue_triples(source_text)}
    after = {name for _chain, _number, name in _residue_triples(pqr_text)}
    return sorted(before - set(WATER_RESIDUES) - after)


def dropped_residue_ids(source_text: str, pqr_text: str) -> List[Dict[str, str]]:
    """The dropped residues as {"chain", "number", "name"} triples, waters excluded as
    `dropped_residue_names` excludes them.

    *number* is the residue-number field as the deposited file carries it, insertion code and
    all, because that is the identity the deposit gives the residue and the one a reader looks
    it up by. Ordered by chain, then number, then name, so two reads agree.
    """
    return [
        {"chain": chain, "number": number, "name": name}
        for chain, number, name in sorted(_dropped(source_text, pqr_text), key=_residue_order)
    ]


def _dropped(source_text: str, pqr_text: str) -> set:
    """The (chain, number, name) triples of *source_text*, water aside, that the PQR lost.

    The one place the receptor path's "what did pdb2pqr drop" rule is written: a residue
    counts as kept when its own (chain, number, name) is still there, which is what tells a
    drop from one chain apart from a drop everywhere.
    """
    before = {
        triple for triple in _residue_triples(source_text) if triple[2] not in WATER_RESIDUES
    }
    return before - _residue_triples(pqr_text)


def _residue_order(triple: Sequence[str]) -> Tuple[str, int, str, str]:
    """Chain, then residue number read as a number where it is one, then its field, then name."""
    chain, number, name = triple
    digits = number.lstrip("-")
    numeric = int(number) if digits.isdecimal() else 0
    return (chain, numeric, number, name)


def _residue_triples(text: str) -> set:
    """``{(chain, residue field, residue name)}`` of every atom line of *text*."""
    return {
        (line[21], _residue_field(line), line[17:20].strip())
        for line in text.splitlines()
        if _atom_line(line)
    }


def build_receptor(
    pqr_text: str,
    pdbqt_path: Any,
    pdb_path: Any,
) -> None:
    """Write the receptor PDBQT and the matching all-hydrogen PDB from *pqr_text*.

    Raises :class:`PolymerBuildFailed` or :class:`ReceptorWriteFailed` before writing
    anything, and either writes both files or neither (see `_write_receptor_pair`).
    """
    from meeko import (
        MoleculePreparation,
        PDBQTWriterLegacy,
        Polymer,
        ResidueChemTemplates,
    )

    try:
        polymer = Polymer.from_pqr_string(
            pqr_text,
            chem_templates=ResidueChemTemplates.create_from_defaults(),
            mk_prep=MoleculePreparation(),
        )
    except Exception as exc:
        # Strict on purpose: a residue Meeko cannot template is a named failure, not a
        # silent drop from the receptor that gets docked.
        raise PolymerBuildFailed(f"Meeko could not build a receptor Polymer: {exc}") from exc

    ignored = polymer.get_ignored_monomers()
    if ignored:
        raise PolymerBuildFailed(
            f"Meeko has no template for {len(ignored)} residue(s): {sorted(ignored)[:5]}"
        )

    try:
        written = PDBQTWriterLegacy.write_string_from_polymer(polymer)
    except Exception as exc:
        raise ReceptorWriteFailed(f"Meeko could not write the receptor PDBQT: {exc}") from exc

    pdbqt_text = written[0] if isinstance(written, (tuple, list)) else written
    if not pdbqt_text or not pdbqt_text.strip():
        raise ReceptorWriteFailed("Meeko produced an empty receptor PDBQT")

    try:
        prepared_pdb = polymer.to_pdb()
    except Exception as exc:
        raise ReceptorWriteFailed(f"Meeko could not write the prepared PDB: {exc}") from exc

    _write_receptor_pair(pdbqt_path, pdbqt_text, pdb_path, prepared_pdb)



def _write_new(path: Path, text: str) -> None:
    """Write *text* to *path*, which must not exist, and flush it to disk.

    The file is created, never opened: a name another writer or a planted symlink already holds
    fails instead of being written through. The bytes are on disk before the name is moved into
    place, so a host that stops mid-write leaves a scratch file, not half a receptor.
    """
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o666)
    try:
        view = memoryview(text.encode("utf-8"))
        while view:
            view = view[os.write(handle, view):]
        os.fsync(handle)
    finally:
        os.close(handle)


def _move(source: Path, destination: Any) -> None:
    """Move *source* onto *destination*, retrying a replace the system refuses while a reader
    holds the file open, as every other writer of a shared folder does."""
    retry_while_busy(lambda: os.replace(source, destination))


def _write_receptor_pair(pdbqt_path: Any, pdbqt_text: str, pdb_path: Any, pdb_text: str) -> None:
    """Write the receptor PDBQT and its all-hydrogen PDB, or leave both as they were.

    The two describe one receptor, so a reader must never find one without the other, nor a
    new one beside an old one. Both are written under temporary names beside their
    destinations, and only once both are on disk is either moved into place; a receptor
    already there is kept aside until both moves have succeeded, and any failure puts back
    what was there and removes what was not finished.
    """
    written: List[Any] = []
    moved: List[Any] = []
    kept: List[Any] = []
    run = uuid.uuid4().hex
    try:
        for path, text in ((pdbqt_path, pdbqt_text), (pdb_path, pdb_text)):
            target = Path(path)
            scratch = target.with_name(f".{target.name}.{run}.tmp")
            # Recorded before it is written: the file exists from the moment it is created, so a
            # failure part-way through the bytes must leave the cleanup able to find it.
            written.append((scratch, target))
            _write_new(scratch, text)
        for scratch, target in written:
            aside = target.with_name(f".{target.name}.{run}.bak")
            if target.exists():
                _move(target, aside)
                kept.append((aside, target))
            _move(scratch, target)
            moved.append((scratch, target))
    except OSError:
        # Order matters: take the half-written new files away first, then put back what was
        # there, or the restore would be undone by the cleanup.
        for _scratch, target in moved:
            _remove_quietly(target)
        for scratch, _target in written:
            _remove_quietly(scratch)
        for aside, target in kept:
            try:
                _move(aside, target)
            except OSError:
                logger.warning("could not put the earlier receptor file %s back", target)
        raise
    for aside, _target in kept:
        _remove_quietly(aside)


def _remove_quietly(path: Any) -> None:
    """Remove *path* if it is there, logging rather than raising: the caller is already
    handling a failure, and a leftover temporary file must not replace its reason."""
    try:
        Path(path).unlink()
    except FileNotFoundError:
        pass
    except OSError:
        logger.warning("could not remove the receptor file %s", path)


def keep_residues_warning(
    keep_residues: Optional[Sequence[str]], dropped: Sequence[str]
) -> Optional[str]:
    """The warning for a `keep_residues` request the Polymer path cannot honour.

    pdb2pqr has no parameters for a non-standard residue, so it drops every one of them.
    Saying so is the difference between a known limitation and a silent loss.
    """
    if not keep_residues:
        return None
    return (
        "keep_residues was not honoured: the receptor path drops every non-standard residue "
        f"(requested {sorted(keep_residues)}; dropped {sorted(dropped)}). Keeping a cofactor "
        "needs a Meeko residue template for it."
    )


def unhonoured_request_warnings(
    *,
    add_hydrogens: bool,
    remove_heteroatoms: bool,
    keep_residues: Optional[Sequence[str]],
    dropped: Sequence[str],
) -> List[str]:
    """Warnings for what a request asked of the Polymer path that the result does not hold.

    pdb2pqr always protonates, so ``add_hydrogens=False`` cannot be honoured. It also drops
    every non-standard residue, which ``keep_residues`` and the default
    ``remove_heteroatoms=False`` both ask it not to do; a cofactor or metal ion lost from the
    receptor is named here rather than left in ``dropped_residues`` for nobody to read.
    """
    warnings: List[str] = []
    if not add_hydrogens:
        warnings.append(
            "add_hydrogens=false was not honoured: pdb2pqr protonates the receptor at the "
            "requested pH on this path, so the receptor carries all its hydrogens."
        )
    keep_warning = keep_residues_warning(keep_residues, dropped)
    if keep_warning:
        warnings.append(keep_warning)
    elif dropped and not remove_heteroatoms:
        warnings.append(
            f"non-standard residues were dropped from the receptor: {sorted(dropped)}. The "
            "receptor path has no parameters for them, so a cofactor or metal ion in the "
            "binding site is missing from the docked receptor."
        )
    return warnings


def tool_versions() -> Dict[str, str]:
    """``{tool: version}`` of the chemistry stack that produced a receptor."""
    import importlib

    versions: Dict[str, str] = {}
    for name in ("meeko", "rdkit", "gemmi", "pdb2pqr", "propka"):
        try:
            module = importlib.import_module(name)
        except ImportError:
            continue
        version = getattr(module, "__version__", None) or getattr(module, "VERSION", None)
        if version:
            versions[name] = str(version)
    return versions
