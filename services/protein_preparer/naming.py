"""Output-path allocation for a batch of receptors.

One output PDBQT per input structure, named after the input's stem. Two inputs can share a
stem -- `a/1abc.pdb` and `b/1abc.pdb`, or the `.pdb` and `.cif` of one structure -- and the
batch must not let the second overwrite the first. The first claim on a stem keeps the plain
name; every later claim is suffixed `__<n>` in input order, so the allocation is
deterministic and the caller can report which input it collided with.

Pure bookkeeping on strings: no chemistry, no filesystem, no RDKit.
"""
from __future__ import annotations

import posixpath
from dataclasses import dataclass
from pathlib import PurePath
from typing import Dict, List, Optional, Sequence

from common import receptor_files


@dataclass(frozen=True)
class OutputAllocation:
    """Where one input structure's output files go."""

    input_path: str
    stem: str
    pdbqt_path: str
    #: The earlier input this one shares a stem with, or ``None`` when the stem was free.
    collided_with: Optional[str] = None


def prepared_pdb_path(pdbqt_path: str) -> str:
    """The intermediate prepared-PDB path beside *pdbqt_path*.

    The 3Dmol viewer, the Docking Box picker and moldina-runner's box check read this file, so
    it is derived from the PDBQT's (already disambiguated) name and inherits its uniqueness;
    the rule itself is `common.receptor_files.prepared_pdb_path`.
    """
    return receptor_files.prepared_pdb_path(pdbqt_path)


def allocate_output_paths(
    protein_paths: Sequence[str], output_dir: str
) -> List[OutputAllocation]:
    """One :class:`OutputAllocation` per entry of *protein_paths*, in the same order.

    Output paths are joined with forward slashes, matching the POSIX paths the MCP services
    exchange over the shared volume.
    """
    allocations: List[OutputAllocation] = []
    # stem -> the input path that claimed it, so a collision can name its counterpart.
    claimed_by: Dict[str, str] = {}
    taken: set = set()

    for protein_path in protein_paths:
        stem = PurePath(protein_path).stem
        collided_with = claimed_by.get(stem)
        name = stem
        suffix = 1
        while name in taken:
            suffix += 1
            name = f"{stem}__{suffix}"
        taken.add(name)
        claimed_by.setdefault(stem, protein_path)
        allocations.append(
            OutputAllocation(
                input_path=protein_path,
                stem=stem,
                pdbqt_path=posixpath.join(output_dir, f"{name}.pdbqt"),
                collided_with=collided_with,
            )
        )
    return allocations
