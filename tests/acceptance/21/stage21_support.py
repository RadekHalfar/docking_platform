"""Shared helpers for the Stage 21 acceptance checks (not a test module).

The golden Mode tables live in `tests/characterization/21/mode_tables/` (see its README): real
Moldina stdout from the owner's runs, each with the parse recorded before the stage. This module
only reads those files and builds small inputs; the code under test is reached through its
public interface (`services.moldina_runner.pose_table`, `MoldinaRunner.run_moldina_docking`,
`LigandPreparer.convert_docked_poses`, `tools/redocking.py`) and the harness.
"""

from __future__ import annotations

import importlib.util
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Tuple

REPO = Path(__file__).resolve().parents[3]
TABLES = REPO / "tests" / "characterization" / "21" / "mode_tables"

#: The three result keys `ModeTable.as_result()` gives, in today's order.
RESULT_KEYS = ["modes", "best_affinity", "num_modes_found"]

BOX_CENTRE = (1.0, 2.0, 3.0)
BOX_SIZE = (20.0, 20.0, 20.0)

#: The header Moldina prints above its rows (both builds, both search algorithms).
HEADER = (
    "mode |   affinity | dist from best mode\n"
    "     | (kcal/mol) | rmsd l.b.| rmsd u.b.\n"
    "-----+------------+----------+----------\n"
)


@dataclass(frozen=True)
class Golden:
    name: str
    stdout: str
    expected: Dict[str, Any]
    expected_text: str
    covers: Tuple[str, ...]
    truncated: bool


def _read(path: Path) -> str:
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def golden_tables() -> List[Golden]:
    """Every golden Mode table listed in `index.json`, in its order."""
    index = json.loads(_read(TABLES / "index.json"))
    tables = []
    for entry in index["fixtures"]:
        name = entry["name"]
        expected_text = _read(TABLES / f"{name}.expected.json")
        tables.append(Golden(
            name=name,
            stdout=_read(TABLES / f"{name}.stdout"),
            expected=json.loads(expected_text),
            expected_text=expected_text,
            covers=tuple(entry["covers"]),
            truncated=bool(entry["truncated"]),
        ))
    return tables


def golden(name: str) -> Golden:
    return {table.name: table for table in golden_tables()}[name]


GOLDEN_NAMES = [table.name for table in golden_tables()]
WITH_MODES = [table.name for table in golden_tables() if table.expected["modes"]]
WITHOUT_MODES = [table.name for table in golden_tables() if not table.expected["modes"]]


def as_json(result: Dict[str, Any]) -> str:
    """The serialisation the golden files hold: `json.dumps(result, indent=2)` and a newline.
    `-0.0` against `0.0`, `21.0` against `21` and the key order all show in it."""
    return json.dumps(result, indent=2) + "\n"


def committed(table: Golden) -> str:
    """The committed expected parse, line endings as written (LF)."""
    return table.expected_text.replace("\r\n", "\n")


def table_text(*rows: str, after: str = "") -> str:
    """Moldina-shaped stdout: a preamble, the header, *rows* (one per line), then *after*."""
    body = "".join(f"{row}\n" for row in rows)
    return "AutoDock Vina aea4fd5-mod\nPerforming search ...\n\n" + HEADER + body + after


def ligand_file(folder: Path, stem: str = "LIG", text: str = "") -> Path:
    """A ligand PDBQT the stand-in engine copies into each pose it writes."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{stem}.pdbqt"
    path.write_text(text or "REMARK stand-in ligand\nROOT\nENDROOT\nTORSDOF 0\n", encoding="utf-8")
    return path


def dock(runner: Any, ligand: Path, output_dir: Path) -> Dict[str, Any]:
    """One single-ligand `run_moldina_docking` call into *output_dir*."""
    return runner.run_moldina_docking(
        receptor_path=str(output_dir.parent / "receptor.pdbqt"),
        ligand_paths=[str(ligand)],
        output_dir=str(output_dir),
        center=BOX_CENTRE,
        box_size=BOX_SIZE,
    )


def result_keys(entry: Dict[str, Any]) -> Dict[str, Any]:
    """The three parse keys of one result entry, in `RESULT_KEYS` order."""
    return {key: entry[key] for key in RESULT_KEYS}


def model_count(pdbqt_path: str) -> int:
    """How many `MODEL` records (poses) a docked-pose PDBQT holds."""
    text = Path(pdbqt_path).read_text(encoding="utf-8")
    return sum(1 for line in text.splitlines() if line.startswith("MODEL"))


def load_redocking() -> Any:
    """`tools/redocking.py` (tools/ is not a package), imported by path; it imports without
    RDKit."""
    spec = importlib.util.spec_from_file_location("_stage21_redocking", REPO / "tools" / "redocking.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
