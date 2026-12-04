"""Redocking validation harness: lift a crystal ligand, measure a docked pose against it.

What redocking proves, and how this module serves it: a complex's own ligand is lifted out of
the deposited structure, prepared and docked into the receptor built from that same structure,
and the pose that comes back is measured against the coordinates it was lifted from. A pose
within a stated RMSD of the crystal pose is the one checkable statement that the preparation and
docking path produces trustworthy geometry (plan Q1, CF-2).

Two halves, split by what they need:

* pure (extraction, box arithmetic, the finding functions, the baseline reader) — importable
  anywhere, tested on the host tier;
* chemistry (`crystal_ligand`, `heavy_skeleton`, `best_pose_rmsd`) — RDKit, imported inside the
  functions that need it so this module still imports where RDKit is absent.

The RMSD is measured **in place**: `rdMolAlign.CalcRMS`, never `GetBestRMS`. A redocking RMSD
answers "is the pose where the crystal pose is", and `GetBestRMS` superimposes the two molecules
before measuring, which answers a different question — a pose with the right conformation in the
wrong place measures 0.0 under it (measured in `mcp-ligand-preparer:stage4`, RDKit 2026.09.1: a
benzene translated 1.5 A gives `GetBestRMS` 0.0000 and `CalcRMS` 1.5000).

The numbers the harness is judged against live in `docs/benchmarks/redocking_baseline.json`;
`docs/benchmarks/redocking.md` says how to re-run it and what a miss means.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from common.pdb_geometry import parse_pdb_atom_line  # noqa: E402  (after the path insert)

#: Hydrogen and its isotope: dropped from the extracted block, because a deposited ligand may
#: carry explicit hydrogens (6W63's X77 carries 32) while a docked pose's hydrogens are placed
#: by Meeko, and the two are never comparable.
HYDROGEN_ELEMENTS = frozenset({"H", "D", "T"})

#: Keys a baseline must carry; a reader that defaulted any of them would quietly replace a gate.
REQUIRED_BASELINE_KEYS = ("complexes", "tier_repeats", "budget_seconds", "preparation_version",
                          "image_tag", "measured", "host")
#: Keys every complex entry must carry: the deposited instance, and the box it is docked in.
REQUIRED_COMPLEX_KEYS = ("pdb_id", "comp_id", "chain", "res_num", "centre", "box_size", "runs")
#: Keys every per-algorithm block must carry.
REQUIRED_RUN_KEYS = ("settings", "statistic", "rmsd", "affinity", "seconds",
                     "affinity_baseline", "affinity_tolerance")

DEFAULT_PADDING = 10.0
DEFAULT_MINIMUM_BOX = 20.0


class RedockingSetupError(RuntimeError):
    """The harness cannot set a measurement up: a bad baseline, or a template that does not
    match the deposited instance.

    Typed rather than bare, because every caller of this module is a test: `ValueError("No
    matching found")` from deep inside RDKit says nothing about which complex went wrong.
    """


# ---------------------------------------------------------------------------
# The deposited instance
# ---------------------------------------------------------------------------

def crystal_ligand_block(pdb_text: str, comp_id: str, chain: str, res_num: str) -> str:
    """The component's ``HETATM`` lines as a PDB block, hydrogens dropped, terminated by ``END``.

    One component instance, named by all three of component id, chain and residue number: a
    complex can hold the same component several times over (1HSG's MK1 is in chain B, 6LU7's
    inhibitor spans a whole chain), and docking the wrong copy would measure a pose against
    coordinates from somewhere else in the crystal.

    The lines are lifted verbatim, so whatever precision and columns the deposited file uses
    reach RDKit unchanged. Hydrogens go by the element column (via the repository's shared atom
    parser, which falls back to the atom name on a file that leaves columns 77-78 blank), never
    by the name's first letter: mercury is ``HG``.

    Only ``HETATM`` records count. A ligand modelled as ``ATOM`` records is part of the receptor
    as pdb2pqr sees it, so redocking it would dock a ligand the receptor still contains.

    Raises:
        LookupError: if the complex holds no such heavy atom. An empty block would dock nothing
            and measure an RMSD against nothing.
    """
    wanted = (str(comp_id).strip().upper(), str(chain).strip(), str(res_num).strip())
    lines = []
    for line in pdb_text.splitlines():
        record = parse_pdb_atom_line(line)
        if record is None or record.record_type != "HETATM":
            continue
        if (record.res_name.upper(), record.chain.strip(), record.res_num) != wanted:
            continue
        if record.element.strip().upper() in HYDROGEN_ELEMENTS:
            continue
        lines.append(line.rstrip("\r\n"))
    if not lines:
        raise LookupError(
            f"no heavy HETATM atom of component {comp_id} in chain {chain!r} residue {res_num} "
            "in this structure"
        )
    return "\n".join(lines) + "\nEND\n"


def docking_box(extent: Sequence[float], padding: float = DEFAULT_PADDING,
                minimum: float = DEFAULT_MINIMUM_BOX) -> list[float]:
    """Per-axis box size: ``max(minimum, extent + padding)``, rounded to 0.1 A.

    The padding leaves the ligand room to turn and translate inside the box, and the floor keeps
    a small ligand's box big enough to be a search rather than a formality. Rounded so the number
    recorded in the baseline is exactly the number a re-derivation produces.
    """
    return [round(max(float(minimum), float(axis) + float(padding)), 1) for axis in extent]


# ---------------------------------------------------------------------------
# Findings
# ---------------------------------------------------------------------------

def affinity_finding(measured: float, baseline: float, tolerance: float) -> str | None:
    """``None`` when ``|measured - baseline| <= tolerance``, else the finding line to fail with.

    The affinity is the soft signal: a drift outside the tolerance is explained or re-baselined
    deliberately, never waved through, so the line carries all three numbers.
    """
    if abs(float(measured) - float(baseline)) <= float(tolerance):
        return None
    return (
        f"affinity {measured} kcal/mol is outside the recorded {baseline} "
        f"+/- {tolerance} kcal/mol"
    )


def rmsd_finding(measured: float, gate: float) -> str | None:
    """``None`` when ``measured <= gate``, else the finding line to fail with, naming both."""
    if float(measured) <= float(gate):
        return None
    return f"best-pose RMSD {measured} A is over the {gate} A gate"


#: A docked pose this close to the crystal pose it started from was not searched: the docked
#: input carries the crystal coordinates, so a step that returned its input scores about 0 A
#: (PDBQT rounding), while every real search measured so far lands 0.25 A or more away.
ECHO_FLOOR_A = 0.05


def echo_finding(rmsds: Sequence[float]) -> str | None:
    """``None`` unless every repeat's pose sits within ``ECHO_FLOOR_A`` of the input, in which
    case the finding line: the gate would then pass on poses nobody searched for."""
    if any(float(value) >= ECHO_FLOOR_A for value in rmsds):
        return None
    return (
        f"every pose is within {ECHO_FLOOR_A} A of the docked input ({list(rmsds)} A): the "
        "dock returned its input instead of searching"
    )


def pose_rmsds(per_mode: Sequence[float | None], expected_modes: int, label: str) -> tuple[float, float]:
    """(mode 1's RMSD, the best mode's RMSD) from one repeat's poses, in mode order, ``None``
    for a pose RDKit could not read.

    Mode 1 is the best-affinity pose the gate judges, so it must have been read, and the pose
    count must match the dock's mode count, or index 0 would not be mode 1.
    """
    if len(per_mode) != expected_modes:
        raise RedockingSetupError(
            f"{label}: {len(per_mode)} poses came back for {expected_modes} modes")
    if per_mode[0] is None:
        raise RedockingSetupError(f"{label}: mode 1 (the best-affinity pose) could not be read")
    return float(per_mode[0]), min(float(value) for value in per_mode if value is not None)


# ---------------------------------------------------------------------------
# The committed baseline
# ---------------------------------------------------------------------------

def load_baseline(path: str | os.PathLike) -> dict[str, Any]:
    """The committed baseline, with its complexes, boxes, gates, tolerances and budget.

    Every required key is checked here and named in the error, because this file *is* the gate:
    a reader that defaulted a missing `rmsd_gate` or `budget_seconds` would turn a hard gate into
    whatever the default happened to be, and the run would pass on nothing.
    """
    file = Path(path)
    try:
        payload = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError as missing:
        raise RedockingSetupError(f"no redocking baseline at {file}") from missing
    except (OSError, ValueError) as broken:
        raise RedockingSetupError(f"the redocking baseline at {file} is unreadable: {broken}") from broken

    if not isinstance(payload, dict):
        raise RedockingSetupError(f"the redocking baseline at {file} is not an object")
    _require(payload, REQUIRED_BASELINE_KEYS, f"the baseline at {file}")
    if not isinstance(payload["complexes"], list) or not payload["complexes"]:
        raise RedockingSetupError(f"the baseline at {file} lists no complexes")
    for entry in payload["complexes"]:
        where = f"complex {entry.get('pdb_id', '?')} in {file}"
        _require(entry, REQUIRED_COMPLEX_KEYS, where)
        for algorithm, run in entry["runs"].items():
            _require(run, REQUIRED_RUN_KEYS, f"{where}, runs.{algorithm}")
            if "rmsd_gate" not in run:
                raise RedockingSetupError(
                    f"{where}, runs.{algorithm} carries no rmsd_gate; a gate left out is not the "
                    "same as one set to null (recorded, not gated)"
                )
            if run["rmsd_gate"] is None and not str(run.get("note", "")).strip():
                raise RedockingSetupError(
                    f"{where}, runs.{algorithm} is recorded without a gate but says no why: a "
                    "null gate needs its note"
                )
    return payload


def _require(mapping: Any, keys: Iterable[str], where: str) -> None:
    if not isinstance(mapping, dict):
        raise RedockingSetupError(f"{where} is not an object")
    for key in keys:
        if key not in mapping:
            raise RedockingSetupError(f"{where} is missing `{key}`")


def baseline_complex(baseline: dict[str, Any], pdb_id: str) -> dict[str, Any]:
    """One complex's entry, by PDB id."""
    for entry in baseline["complexes"]:
        if str(entry["pdb_id"]).upper() == str(pdb_id).upper():
            return entry
    raise RedockingSetupError(f"the baseline has no complex {pdb_id}")


# ---------------------------------------------------------------------------
# Chemistry (RDKit imported inside, so the module imports on the host tier)
# ---------------------------------------------------------------------------

def crystal_ligand(pdb_text: str, template_sdf: str, comp_id: str, chain: str, res_num: str):
    """The deposited instance as an RDKit molecule carrying the template's bond orders.

    Two sources, each for what only it has: the complex holds the coordinates the ligand really
    sits at, and nothing else; the RCSB *ideal* SDF holds the bond orders, and coordinates that
    belong to an idealised conformer which is never docked.

    `template_sdf` is the SDF text or a path to it.

    Raises:
        RedockingSetupError: if the template is not that component, so the bond orders cannot be
            mapped onto the instance.
        LookupError: if the complex holds no such component (see `crystal_ligand_block`).
    """
    from rdkit import Chem
    from rdkit.Chem import AllChem

    text = Path(template_sdf).read_text(encoding="utf-8") if _looks_like_path(template_sdf) else template_sdf
    template = Chem.MolFromMolBlock(text, removeHs=False)
    if template is None:
        raise RedockingSetupError(f"the bond-order template for {comp_id} does not parse")
    template = Chem.RemoveAllHs(template)

    block = crystal_ligand_block(pdb_text, comp_id, chain, res_num)
    instance = Chem.MolFromPDBBlock(block, removeHs=False, sanitize=False)
    if instance is None:
        raise RedockingSetupError(f"the deposited instance of {comp_id} does not parse")

    try:
        mol = AllChem.AssignBondOrdersFromTemplate(template, instance)
    except Exception as failure:  # noqa: BLE001 - RDKit raises bare ValueError here
        raise RedockingSetupError(
            f"the ideal SDF of {comp_id} does not match its deposited instance in chain {chain} "
            f"residue {res_num} ({template.GetNumAtoms()} template atoms against "
            f"{instance.GetNumAtoms()} instance atoms): {failure}"
        ) from failure
    Chem.SanitizeMol(mol)
    return mol


def _looks_like_path(value: str) -> bool:
    return "\n" not in value and len(value) < 4096 and Path(value).exists()


def heavy_skeleton(mol):
    """A charge- and hydrogen-blind copy of *mol*, for an atom match that survives protonation.

    The docked ligand and the crystal record disagree about hydrogens and formal charges: the
    ligand is protonated at pH 7.4 before docking, while the deposited record is whatever the
    depositor modelled. Both disagreements are irrelevant to where the heavy atoms sit, and both
    would break the substructure match an RMSD needs, so they are stripped — coordinates
    untouched, the molecule handed in untouched.
    """
    from rdkit import Chem

    stripped = Chem.RWMol(Chem.RemoveHs(Chem.Mol(mol)))
    for atom in stripped.GetAtoms():
        atom.SetFormalCharge(0)
        atom.SetNumExplicitHs(0)
        atom.SetNoImplicit(False)
        atom.SetNumRadicalElectrons(0)
    plain = stripped.GetMol()
    # Property and kekulization checks are off on purpose: the skeleton is not meant to be a
    # real molecule. An atom whose charge has just been zeroed may be overvalent, and an azole
    # that has just lost its `[nH]` hydrogen cannot be kekulized; neither matters for a match on
    # elements, bonds and coordinates.
    Chem.SanitizeMol(
        plain,
        Chem.SanitizeFlags.SANITIZE_ALL
        ^ Chem.SanitizeFlags.SANITIZE_PROPERTIES
        ^ Chem.SanitizeFlags.SANITIZE_KEKULIZE,
    )
    return plain


def centre_and_extent(mol) -> tuple[list[float], list[float]]:
    """The conformer's centroid (rounded to 0.001 A) and per-axis extent (to 0.01 A).

    The centroid is the docking box's centre and the extent decides its size, so both are
    recorded in the baseline rather than re-derived at every run.
    """
    conformer = mol.GetConformer()
    axes: list[list[float]] = [[], [], []]
    for index in range(mol.GetNumAtoms()):
        position = conformer.GetAtomPosition(index)
        axes[0].append(position.x)
        axes[1].append(position.y)
        axes[2].append(position.z)
    centre = [round(sum(values) / len(values), 3) for values in axes]
    extent = [round(max(values) - min(values), 2) for values in axes]
    return centre, extent


def best_pose_rmsd(pose, crystal) -> float:
    """In-place, symmetry-corrected RMSD between a docked pose and the crystal ligand, to 0.001 A.

    Both molecules go through `heavy_skeleton` here, so a caller hands over whatever the pipeline
    produced. `rdMolAlign.CalcRMS` keeps the two molecules where they are and tries every
    symmetry-equivalent atom mapping, which is what a redocking RMSD means: a benzene ring turned
    60 degrees onto itself has not moved, while the same ring 2.5 A away has.
    """
    from rdkit.Chem import rdMolAlign

    return round(rdMolAlign.CalcRMS(heavy_skeleton(pose), heavy_skeleton(crystal)), 3)
