"""Shared filesystem discovery utilities."""

from __future__ import annotations

import os
from pathlib import Path
from typing import List, Sequence, Union

LIGAND_EXTENSIONS = {".sdf", ".mol2", ".pdbqt", ".mol"}

#: The most ligand files one Ligand folder may hold (a Workflow's default cap).
DEFAULT_MAX_LIGAND_FILES = 1000


class LigandFolderError(ValueError):
    """A Ligand folder outside its allowed roots, or holding more ligand files than the cap."""


def _inside(path: Path, roots: Sequence[Path]) -> bool:
    return any(path.is_relative_to(root) for root in roots)


def scan_ligand_folder(
    folder_path: str,
    recursive: bool = True,
    *,
    roots: Sequence[Union[str, Path]],
    max_files: int,
) -> List[str]:
    """Return a sorted list of ligand file paths found in a folder.

    Matches files whose suffix is in LIGAND_EXTENSIONS (case-insensitive). The folder must
    resolve (symbolic links followed, ``..`` collapsed) inside one of *roots*, and so must each
    file found; more than *max_files* ligand files is refused, the walk stopping at the first
    file past the cap. Both refusals are a :class:`LigandFolderError` naming the folder, raised
    before anything is read or copied.
    """
    resolved_roots = [Path(os.path.realpath(root)) for root in roots]
    if not _inside(Path(os.path.realpath(folder_path)), resolved_roots):
        raise LigandFolderError(
            f"Ligand folder {folder_path} is outside the allowed ligand-folder roots "
            f"({', '.join(str(root) for root in resolved_roots) or 'none'}); "
            "add its parent to DOCKING_LIGAND_FOLDER_ROOTS"
        )
    root = Path(folder_path)
    if not root.is_dir():
        raise ValueError(f"Not a directory: {folder_path}")

    pattern = "**/*" if recursive else "*"
    found: List[Path] = []
    for path in root.glob(pattern):
        if not (path.is_file() and path.suffix.lower() in LIGAND_EXTENSIONS):
            continue
        if not _inside(Path(os.path.realpath(path)), resolved_roots):
            raise LigandFolderError(
                f"Ligand folder {folder_path} holds {path}, which links outside the allowed roots"
            )
        found.append(path)
        if len(found) > max_files:
            raise LigandFolderError(
                f"Ligand folder {folder_path} holds at least {len(found)} ligand files, more "
                f"than the cap of {max_files}"
            )
    return sorted(str(p) for p in found)
