"""Where a prepared receptor's files lie, and its atoms as the docking runner reads them.

protein-preparer writes the receptor PDBQT and, beside it, the prepared PDB the viewer and the
Docking box picker read; moldina-runner reads the same PDB to check a box against the receptor.
The two services share only `common`, so the naming rule lives here.
"""
from __future__ import annotations

from typing import List, Tuple

from common.pdb_geometry import parse_atom_coordinates


def prepared_pdb_path(pdbqt_path: str) -> str:
    """The prepared-PDB path beside *pdbqt_path* (`<base>_prepared.pdb`)."""
    base = pdbqt_path[: -len(".pdbqt")] if pdbqt_path.endswith(".pdbqt") else pdbqt_path
    return f"{base}_prepared.pdb"


def receptor_atoms(receptor_path: str) -> List[Tuple[float, float, float]]:
    """The receptor's ATOM coordinates: from the prepared PDB beside *receptor_path* when there
    is one, else from *receptor_path* itself. Empty when neither can be read or neither holds
    a parseable ATOM record."""
    for path in (prepared_pdb_path(receptor_path), receptor_path):
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        return parse_atom_coordinates(text)
    return []
