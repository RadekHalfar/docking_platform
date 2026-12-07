"""Shared PDB fixed-column atom parsing, and protein bounding-box geometry
derived from it.

The atom-line parser (`parse_pdb_atom_line`) is the single definition of
"how to read one ATOM/HETATM line" for this codebase -- used both by the
geometry computation below (`center`/`box_size` auto-fill: "set box center
as protein center" / "look across all protein" chat commands, GUI:
`ui/core/chat.py`, CLI: `nlp_orchestrator.py`, both routed through
`services/llm_orchestrator/workflow_llm_parser.py::detect_protein_geometry_command()`)
and by `services/protein_preparer/__init__.py`'s manual-rigid-receptor PDBQT
fallback, so the column parsing exists once. The two callers still differ in
which record types they use (`ATOM` only here vs. `ATOM`+`HETATM` there) and
which fields they need -- that's each caller's own choice, not a difference
in how a PDB atom line is parsed.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

DEFAULT_PADDING_FRACTION = 0.10

#: Every two-letter element symbol (IUPAC), upper-cased as PDB writes them.
TWO_LETTER_ELEMENTS = frozenset("""
    HE LI BE NE NA MG AL SI CL AR CA SC TI CR MN FE CO NI CU ZN GA GE AS SE BR KR RB SR ZR NB
    MO TC RU RH PD AG CD IN SN SB TE XE CS BA LA CE PR ND PM SM EU GD TB DY HO ER TM YB LU HF
    TA RE OS IR PT AU HG TL PB BI PO AT RN FR RA AC TH PA NP PU AM CM BK CF ES FM MD NO LR RF
    DB SG BH HS MT DS RG CN NH FL MC LV TS OG
""".split())


@dataclass(frozen=True)
class PdbAtomRecord:
    """One parsed ``ATOM``/``HETATM`` line's fields (fixed-column PDB format)."""

    record_type: str  # "ATOM" or "HETATM"
    atom_name: str
    res_name: str
    chain: str
    res_num: str
    x: float
    y: float
    z: float
    element: str


def element_from_atom_name(raw_atom_name: str) -> str:
    """The element symbol of a raw (unstripped) PDB atom-name field, columns 13-16.

    The PDB format encodes the element in the name's alignment: a two-letter element starts
    in column 13 (``FE``, ``ZN``, ``CA`` for calcium), while a one-letter element's name is
    indented into column 14 (`` CA `` is the alpha carbon, not calcium). Hydrogens may carry
    a numeric prefix in column 13 (``1HB``), which is not part of the element.

    A name that fills all four columns (``HD21``, ``2HD2``) is a one-letter element with a
    three-character remoteness, so it reads as ``H``, not ``HD``. Otherwise a two-letter
    reading is kept only when it is a real element symbol (``HG`` is mercury, ``HD2`` is not
    an element and reads as ``H``).

    Takes the raw field rather than a stripped name, because the alignment *is* the
    information: once stripped, calcium and the alpha carbon are both ``"CA"``.
    """
    field = raw_atom_name.ljust(4)
    if " " not in field[:4]:
        return field[:4].lstrip("0123456789")[:1]
    # A one-letter element is indented, so columns 13-14 read as " C" and strip to "C".
    leading = field[:2].strip().lstrip("0123456789")
    if len(leading) == 2 and leading.upper() not in TWO_LETTER_ELEMENTS:
        return leading[0]
    return leading or field.strip()[:1]


def parse_pdb_atom_line(line: str) -> Optional[PdbAtomRecord]:
    """Parse one ``ATOM``/``HETATM`` line, or return ``None``.

    Fixed-column PDB parsing (1-indexed per the PDB format spec): atom name
    (13-16), residue name (18-20), chain (22), residue number (23-26), x/y/z
    (31-38/39-46/47-54), element symbol (77-78, falling back to the atom
    name's first character on a short line). Returns ``None`` for a line
    that isn't an ``ATOM``/``HETATM`` record, or one that starts with that
    prefix but doesn't parse cleanly -- stray non-conforming lines are
    common in real-world PDB files, so callers skip rather than raise.
    """
    if not line.startswith(("ATOM", "HETATM")):
        return None
    record_type = "ATOM" if line.startswith("ATOM") else "HETATM"
    try:
        atom_name = line[12:16].strip()
        res_name = line[17:20].strip()
        chain = line[21]
        res_num = line[22:26].strip()
        x = float(line[30:38])
        y = float(line[38:46])
        z = float(line[46:54])
        # Columns 77-78, and never columns 79-80: those hold the formal charge ("2+"), which
        # a wider slice would read as part of the element. No length guard is needed -- a
        # slice past the end of a short line is simply empty, and an empty or blank field
        # falls back to the atom name, which is also what a long line with blank element
        # columns must do.
        element = line[76:78].strip() or element_from_atom_name(line[12:16])
    except (ValueError, IndexError):
        return None
    return PdbAtomRecord(record_type, atom_name, res_name, chain, res_num, x, y, z, element)


def parse_atom_coordinates(pdb_text: str) -> List[Tuple[float, float, float]]:
    """Extract (x, y, z) from every ``ATOM`` record in *pdb_text*.

    ``HETATM`` records (waters, cofactors, ions) are deliberately excluded --
    this is what makes the result "protein" geometry rather than "whatever
    is left in the file" geometry, independent of the
    `remove_waters`/`remove_heteroatoms` settings used to prepare it.
    """
    coords: List[Tuple[float, float, float]] = []
    for line in pdb_text.splitlines():
        record = parse_pdb_atom_line(line)
        if record is not None and record.record_type == "ATOM":
            coords.append((record.x, record.y, record.z))
    return coords


def compute_protein_center_and_box(
    pdb_text: str,
    padding_fraction: float = DEFAULT_PADDING_FRACTION,
) -> Tuple[List[float], List[float]]:
    """Return ``(center, box_size)`` covering every ``ATOM`` in *pdb_text*.

    ``center`` is the bounding box's geometric midpoint per axis
    (``(min+max)/2``), not the atom centroid -- only the midpoint of the
    same bounding box the size is derived from guarantees the resulting box
    actually covers the whole structure. ``box_size`` is the bounding box's
    extent per axis, expanded by *padding_fraction* (default 10%). Both are
    rounded to 3 decimals, matching this codebase's existing box-value
    display convention.

    Raises ``ValueError`` if *pdb_text* has no ``ATOM`` records (empty,
    ligand-only, or malformed structure).
    """
    coords = parse_atom_coordinates(pdb_text)
    if not coords:
        raise ValueError(
            "No ATOM records found in the protein structure -- cannot "
            "compute a bounding box from an empty or malformed PDB."
        )

    xs, ys, zs = zip(*coords)
    mins = (min(xs), min(ys), min(zs))
    maxs = (max(xs), max(ys), max(zs))

    center = [round((mn + mx) / 2, 3) for mn, mx in zip(mins, maxs)]
    box_size = [round((mx - mn) * (1 + padding_fraction), 3) for mn, mx in zip(mins, maxs)]
    return center, box_size


def read_protein_geometry(receptor_path: "str | Path") -> Tuple[List[float], List[float]]:
    """:func:`compute_protein_center_and_box` of a PDB file.

    Reading and parsing a receptor takes 35-80 ms for 0.4-0.9 MB on a Docker
    Desktop bind mount, so the GUI runs it off its event loop. Raises OSError /
    ValueError."""
    pdb_text = Path(receptor_path).read_bytes().decode("utf-8", errors="replace")
    return compute_protein_center_and_box(pdb_text)
