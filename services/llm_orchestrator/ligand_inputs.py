"""Ligand inputs of a Workflow: which ids the ligands are docked as, and the copies each id gets.

Every ligand is docked under its file's stem, and the preparer and moldina-runner refuse two
ligands sharing one, so the Workflow decides the ids before anything is copied
(:func:`allocate_ligand_inputs`) and records the ids it had to change (:func:`input_renames`).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Dict, List, Optional, Sequence

from common.utils import sanitize_filename


def distinct_ligand_ids(ligand_ids: Sequence[str]) -> List[str]:
    """Each ligand id once, as first written, in first-appearance order (compared
    case-insensitively and with whitespace collapsed, as ``run_sources`` compares repeats)."""
    seen: Dict[str, str] = {}
    for ligand_id in ligand_ids:
        name = " ".join(str(ligand_id).split())
        seen.setdefault(name.casefold(), name)
    return list(seen.values())


def downloaded_per_copy(paths: Sequence[str], ligand_ids: Sequence[str]) -> List[str]:
    """Each downloaded ligand file once per copy of its id in *ligand_ids*.

    The downloader names a ligand's file after its id (``<id>.sdf``), so a file whose stem
    matches no requested id is kept once.

    Revisit (R5-1, docs/reviews/R5-2026-12-15.md): a ligand RCSB resolves from a name gets a
    file named after the component, whose stem matches no requested id, so copies of that name
    collapse to one dock. Unreachable today -- the Workflow always sends
    ``enable_name_resolution: False`` -- so the fix (map query to component through the
    download's ``name_resolutions`` before counting) waits for the stage that turns name
    resolution on in the Workflow.
    """
    copies = Counter(_file_stem(i) for i in ligand_ids)
    return [path for path in paths for _ in range(copies.get(PurePath(path).stem.casefold(), 1))]


def _file_stem(ligand_id: object) -> str:
    """The case-folded file stem the downloader gives *ligand_id* (an id no file can be named
    after, such as the empty string, is compared as it is)."""
    text = " ".join(str(ligand_id).split())
    try:
        return sanitize_filename(text).casefold()
    except ValueError:
        return text.casefold()


@dataclass(frozen=True)
class LigandAllocation:
    """Where one ligand input goes and the id it is docked as.

    ``destination`` is ``Path(source)`` for a downloaded ligand (it is already in the Job
    folder); ``renamed_from`` is the source's own stem when ``ligand_id`` had to differ from it.
    """

    source: str
    destination: Path
    ligand_id: str
    renamed_from: Optional[str]


def allocate_ligand_inputs(
    downloaded: Sequence[str], local: Sequence[str], dest_dir: Path
) -> List[LigandAllocation]:
    """One allocation per entry of *downloaded*, then of *local*, in that order.

    Downloaded ligands claim their stems first: they are the ids the user typed. A local file
    whose stem is already taken by a different source gets ``__2``, ``__3``, ... (the receptor
    preparer's convention), and its copy in *dest_dir* is named after that id. Stems are compared
    case-insensitively, because the shared volume can sit on a case-insensitive filesystem.
    The same resolved source listed twice maps to one allocation.
    """
    taken: set = set()
    by_source: Dict[str, LigandAllocation] = {}
    allocations: List[LigandAllocation] = []

    def claim(stem: str) -> str:
        name, n = stem, 1
        while name.casefold() in taken:
            n += 1
            name = f"{stem}__{n}"
        taken.add(name.casefold())
        return name

    for kind, sources in (("downloaded", downloaded), ("local", local)):
        for source in sources:
            key = source if kind == "downloaded" else str(Path(source).resolve())
            if key not in by_source:
                stem = PurePath(source).stem
                ligand_id = claim(stem)
                if kind == "downloaded":
                    destination = Path(source)
                else:
                    destination = Path(dest_dir) / f"{ligand_id}{PurePath(source).suffix}"
                by_source[key] = LigandAllocation(
                    source=source,
                    destination=destination,
                    ligand_id=ligand_id,
                    renamed_from=stem if ligand_id != stem else None,
                )
            allocations.append(by_source[key])
    return allocations


def input_renames(allocations: Sequence[LigandAllocation]) -> List[Dict[str, Optional[str]]]:
    """The download Step's ``input_renames``: one entry per allocation docked under another id
    than its file's stem, each once, in allocation order."""
    renames: List[Dict[str, Optional[str]]] = []
    for allocation in allocations:
        rename = {
            "source": allocation.source,
            "ligand_id": allocation.ligand_id,
            "renamed_from": allocation.renamed_from,
        }
        if allocation.renamed_from and rename not in renames:
            renames.append(rename)
    return renames
