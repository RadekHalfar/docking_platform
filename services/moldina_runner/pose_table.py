"""Moldina's Mode table: the one place a mode line becomes an Affinity.

Moldina (in both search modes) prints its poses as a table on stdout::

    mode |   affinity | dist from best mode
         | (kcal/mol) | rmsd l.b.| rmsd u.b.
    -----+------------+----------+----------
       1         -2.1      0.000      0.000
       2         -1.9      7.159     11.300

The rule:
- the table opens at the first line holding "mode" and "affinity" (any case); number lines
  before it are not modes;
- separator lines (`-----+`) are skipped; so is any line inside the table that does not start
  with four numbers (a remark, a short line, comma decimals);
- the table ends at a blank line or a line holding "Writing", once a row has been read;
- a row's fields are the mode number, the Affinity (kcal/mol) and the two RMSD bounds; the first
  row is the best mode.

`ModeTable.truncated` says the table visibly stops early: a row whose fields match the row
pattern but are not numbers (`-`, `1-2`; the table ends there), or text that ends, with the
table still open, on a row cut inside its numbers (no newline after it). A table cut exactly
after a newline cannot be told from a complete one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

#: A table row: the mode number and three number-like fields.
_ROW = re.compile(r'^\s*(\d+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)')
#: The start of a row, for telling a row cut at the end of the text from other text.
_ROW_START = re.compile(r'^\s*\d')
_SEPARATOR = '-----+'


@dataclass(frozen=True)
class Mode:
    """One row of the table: a pose's rank, its Affinity and its RMSD bounds to mode 1."""

    mode: int
    affinity: float
    rmsd_lb: float
    rmsd_ub: float


@dataclass(frozen=True)
class ModeTable:
    """The modes Moldina reported, best first, and whether the table stopped early."""

    modes: Tuple[Mode, ...]
    truncated: bool = False

    @property
    def best_affinity(self) -> Optional[float]:
        """Mode 1's Affinity, or None when there is no mode."""
        return self.modes[0].affinity if self.modes else None

    def as_result(self) -> Dict[str, Any]:
        """The docking result's three keys: `modes`, `best_affinity`, `num_modes_found`."""
        modes: List[Dict[str, Any]] = [
            {"mode": m.mode, "affinity": m.affinity, "rmsd_lb": m.rmsd_lb, "rmsd_ub": m.rmsd_ub}
            for m in self.modes
        ]
        return {"modes": modes, "best_affinity": self.best_affinity, "num_modes_found": len(modes)}


def _row(line: str) -> Optional[Tuple[str, ...]]:
    match = _ROW.match(line)
    return match.groups() if match else None


def parse_mode_table(text: Optional[str]) -> ModeTable:
    """Read Moldina's stdout (or None) into its Mode table, by the rule in the module docstring."""
    if not text:
        return ModeTable(modes=())
    lines = text.split('\n')
    modes: List[Mode] = []
    in_table = False
    for index, line in enumerate(lines):
        if 'mode' in line.lower() and 'affinity' in line.lower():
            in_table = True
            continue
        if not in_table or _SEPARATOR in line:
            continue
        blank = not line.strip()
        if modes and (blank or 'Writing' in line):
            return ModeTable(modes=tuple(modes))
        if blank:
            continue
        fields = _row(line)
        if fields is None:
            last = index == len(lines) - 1
            if last and _ROW_START.match(line):
                return ModeTable(modes=tuple(modes), truncated=True)
            continue
        try:
            mode = Mode(int(fields[0]), float(fields[1]), float(fields[2]), float(fields[3]))
        except ValueError:
            return ModeTable(modes=tuple(modes), truncated=True)
        modes.append(mode)
    return ModeTable(modes=tuple(modes))
