"""Stand-ins for the Stage 21 characterisation tests (not a test module).

`parse(text)` is the one call into the code under test: the Mode table parser, reached through
`parse_mode_table(text).as_result()` (`services.moldina_runner.pose_table`), which gives the
three result keys (`modes`, `best_affinity`, `num_modes_found`). The recorded results in
`mode_tables/` were made with the parser as it was before Stage 21
(`MoldinaRunner._parse_moldina_stdout`, which the stage deletes).

The golden Mode tables are in `mode_tables/` next to this file (see its README). Kept apart from
the acceptance helpers on purpose: a characterisation test pins only the three result keys the
pre-stage parser returned, not the rest of the new interface (`ModeTable.truncated`).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from services.moldina_runner.pose_table import parse_mode_table

TABLES = Path(__file__).resolve().parent / "mode_tables"


def parse(text: Any) -> Dict[str, Any]:
    return parse_mode_table(text).as_result()


def _read(path: Path) -> str:
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def fixture_names() -> List[str]:
    return [entry["name"] for entry in json.loads(_read(TABLES / "index.json"))["fixtures"]]


def stdout_of(name: str) -> str:
    return _read(TABLES / f"{name}.stdout")


def recorded(name: str) -> str:
    """The recorded parse, line endings as written (LF)."""
    return _read(TABLES / f"{name}.expected.json").replace("\r\n", "\n")


def as_json(result: Dict[str, Any]) -> str:
    return json.dumps(result, indent=2) + "\n"


HEADER = (
    "mode |   affinity | dist from best mode\n"
    "     | (kcal/mol) | rmsd l.b.| rmsd u.b.\n"
    "-----+------------+----------+----------\n"
)
ROW_1 = "   1         -4.9      0.000      0.000\n"
ROW_2 = "   2         -4.8     16.704     18.577\n"
