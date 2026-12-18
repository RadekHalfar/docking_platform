"""Stand-ins for the Stage 21 characterisation tests (not a test module).

`parse(text)` is the one call into the code under test: the Mode table parser at the interface
it has today, `MoldinaRunner._parse_moldina_stdout`. Stage 21 deletes that method; its rewire
(P-1.10, a rename, as Stage 4's characterisation gets) is this one line, to
`parse_mode_table(text).as_result()` from `services.moldina_runner.pose_table`.

The golden Mode tables are in `mode_tables/` next to this file (see its README). Kept apart from
the acceptance helpers on purpose: a characterisation test describes today's code without the
new interface.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

TABLES = Path(__file__).resolve().parent / "mode_tables"


def parse(text: Any) -> Dict[str, Any]:
    from services.moldina_runner import MoldinaRunner

    return MoldinaRunner._parse_moldina_stdout(None, text)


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
