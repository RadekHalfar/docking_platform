"""Shared helpers and the measured targets for the Stage 28 acceptance checks.

Not a test module. Every number below is quoted from `docs/stages/28/stage.md` ("The approach,
settled by measurement", 2026-12-27, `mcp-protein-preparer-test:r13`) or from the frozen Stage 2
measurement it inherits (2918 atoms, `["010", "02J", "PJE"]`).

The stage needs **no new committed structure**: the insertion-coded receptor is derived at test
time from the committed `docs/stages/22/rcsb-fixtures/6LU7.pdb` by `plant_insertion_code`, which
is the probe's own recipe (column 27 of every atom line of one residue).

`tests/harness/` has no receptor builder and `tests/acceptance/2/stage2_support.py` cannot be
imported across spec folders, so the `prepare(...)` wrapper lives here.
"""

from __future__ import annotations

import collections
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

REPO = Path(__file__).resolve().parents[3]

# ---------------------------------------------------------------------------
# The committed input and the planted fixture
# ---------------------------------------------------------------------------

#: 6LU7 as RCSB serves it (Stage 22's fixture): 2500 deposited atoms, no insertion code anywhere.
SOURCE_6LU7 = REPO / "docs" / "stages" / "22" / "rcsb-fixtures" / "6LU7.pdb"

#: The residue the probe plants the code on, and its deposited identity afterwards.
PLANTED_CHAIN = "A"
PLANTED_RES_NUM = "100"
PLANTED_CODE = "A"
#: The residue field the PQR then carries, and the identity `renumbered_residues` speaks.
PLANTED_FIELD = PLANTED_RES_NUM + PLANTED_CODE
PLANTED_IDENTITY = f"{PLANTED_CHAIN}/{PLANTED_FIELD}"
#: Deposited atoms of chain A residue 100 (LYS), measured on the committed file.
PLANTED_ATOMS = 9

# ---------------------------------------------------------------------------
# The stage's promise
# ---------------------------------------------------------------------------

#: EC1: the planted run's atom count, which is the clean run's (Stage 2's measured target).
TARGET_ATOMS = 2918
#: EC5: the names `dropped_residues` pins for 6LU7, unchanged by this stage (the N3 inhibitor).
DROPPED_RESIDUES_6LU7 = ["010", "02J", "PJE"]
#: EC6: the version `docs/contracts/protein-preparer.md` publishes for the two additive fields.
CONTRACT_VERSION = "1.4.0"
#: EC3/EC4: the two additive per-receptor result fields.
NEW_FIELDS = ("dropped_residue_ids", "renumbered_residues")
#: EC4: the keys of one `dropped_residue_ids` entry (the identity triple `tools/redocking`
#: already speaks as component id, chain and residue number).
ID_KEYS = ("chain", "number", "name")
#: EC6: the per-receptor fields the schema required before this stage; the new ones join them as
#: optional properties, so they may only be added to this list, never removed from it.
REQUIRED_BEFORE = (
    "id", "input_path", "pdbqt_path", "pdb_path", "conversion_method", "charges",
    "ph_applied", "ph_method", "preparation_version", "checksum",
)
#: The receptor-tier file this stage adds; `tools/tiers.py`, the CI `receptor-chemistry` job,
#: CLAUDE.md's "Receptor tier" bullet and `docs/DOCKER_DEPLOYMENT.md` must all name it (Stage 25).
RECEPTOR_TIER_FILE = "tests/acceptance/28/test_stage28_receptor_chemistry.py"

# ---------------------------------------------------------------------------
# Fixed-column reading (PDB, PQR and PDBQT all keep the PDB layout up to the coordinates)
# ---------------------------------------------------------------------------


def atom_lines(text: str) -> List[str]:
    """The ``ATOM``/``HETATM`` lines of PDB, PQR or PDBQT text."""
    return [line for line in text.splitlines() if line.startswith(("ATOM", "HETATM"))]


def residue_field(line: str) -> str:
    """The residue-number field of one atom line: columns 23-27, insertion code included.

    pdb2pqr may write an insertion-coded residue either as ``100A`` inside the four-wide
    residue-number field or as ``100`` with the code in column 27; both read as ``100A`` here,
    which is the field Meeko 0.8 hands to ``int()``.
    """
    return line[22:27].strip()


def residue_name(line: str) -> str:
    return line[17:20].strip()


def chain_of(line: str) -> str:
    return line[21]


def identity(line: str) -> str:
    """``"<chain>/<residue field>"`` — the deposited identity `renumbered_residues` is keyed by."""
    return f"{chain_of(line)}/{residue_field(line)}"


def residue_identities(text: str) -> List[str]:
    """One ``"<chain>/<field>"`` per atom line, in file order (duplicates kept)."""
    return [identity(line) for line in atom_lines(text)]


def residue_pairs(text: str) -> set:
    """``{(chain, residue field)}`` of every atom line."""
    return {(chain_of(line), residue_field(line)) for line in atom_lines(text)}


def residue_triples(text: str) -> set:
    """``{(chain, residue field, residue name)}`` of every atom line."""
    return {(chain_of(line), residue_field(line), residue_name(line)) for line in atom_lines(text)}


def outside_the_residue_field(line: str) -> Tuple[str, str]:
    """Everything of an atom line but its residue-number field, for "nothing else changed"."""
    return (line[:22], line[27:])


def atom_types(text: str) -> Dict[str, int]:
    """``{AutoDock atom type: count}`` from a receptor PDBQT's type column (``line[77:]``)."""
    return dict(collections.Counter(line[77:].strip() for line in atom_lines(text)))


def non_integer_fields(text: str) -> set:
    """The residue fields of *text* that ``int()`` cannot read — the defect's own definition."""
    return {field for _chain, field in residue_pairs(text) if not field.lstrip("-").isdigit()}


# ---------------------------------------------------------------------------
# The planted fixture (the probe's recipe) and synthetic PQR text
# ---------------------------------------------------------------------------


def plant_insertion_code(
    text: str, chain: str = PLANTED_CHAIN, res_num: str = PLANTED_RES_NUM, code: str = PLANTED_CODE
) -> str:
    """*text* with *code* written into column 27 of every atom line of *chain*/*res_num*.

    The measured recipe: `line[:26] + code + line[27:]` for each ``ATOM``/``HETATM`` line whose
    chain and residue number match, every other byte of the file left alone.
    """
    out = []
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        ending = line[len(body):]
        if (
            body.startswith(("ATOM", "HETATM"))
            and len(body) > 26
            and body[21] == chain
            and body[22:26].strip() == res_num
        ):
            body = body[:26] + code + body[27:]
        out.append(body + ending)
    return "".join(out)


def source_6lu7() -> str:
    """The committed 6LU7 text, which carries no insertion code."""
    assert SOURCE_6LU7.is_file(), f"missing {SOURCE_6LU7.relative_to(REPO).as_posix()}"
    return SOURCE_6LU7.read_text(encoding="utf-8")


def planted_6lu7() -> str:
    """6LU7 with the insertion code planted on chain A residue 100."""
    return plant_insertion_code(source_6lu7())


def pqr_row(
    serial: int,
    atom: str,
    res_name: str,
    chain: str,
    field: str,
    x: float = 1.0,
    y: float = 2.0,
    z: float = 3.0,
    charge: float = -0.1,
    radius: float = 1.8,
    record: str = "ATOM",
) -> str:
    """One PQR atom row in the PDB column layout pdb2pqr writes (chain kept, charge, radius).

    *field* is the residue-number field as the file carries it, insertion code included: the
    digits are right-aligned in columns 23-26 and a trailing letter goes into column 27, which is
    how pdb2pqr writes ``100A`` beside the plain ``100``.
    """
    digits = field.rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
    code = field[len(digits):]
    return (
        f"{record:<6s}{serial:5d} {atom:^4s} {res_name:>3s} {chain}{digits:>4s}{code:<1s}"
        f"   {x:8.3f}{y:8.3f}{z:8.3f} {charge:7.4f} {radius:6.4f}"
    )


def pqr_text(rows: Iterable[Sequence[Any]]) -> str:
    """PQR text from ``(atom name, residue name, chain, residue field)`` rows, serials assigned."""
    lines = ["REMARK   1 PQR file generated by a Stage 28 acceptance check"]
    for serial, row in enumerate(rows, start=1):
        atom, res_name, chain, field = row
        lines.append(pqr_row(serial, atom, res_name, chain, field))
    return "\n".join(lines + ["TER", "END", ""])


def pdb_text(rows: Iterable[Sequence[Any]]) -> str:
    """Deposited-structure text in the same shape, for the source side of a dropped-residue check."""
    lines = []
    for serial, row in enumerate(rows, start=1):
        atom, res_name, chain, field = row[:4]
        record = row[4] if len(row) > 4 else "ATOM"
        body = pqr_row(serial, atom, res_name, chain, field, record=record)[:54]
        lines.append(f"{body}  1.00  0.00          {atom.strip()[:1]:>2s}")
    return "\n".join(lines + ["TER", "END", ""])


# ---------------------------------------------------------------------------
# The public interface under test (imported lazily, so a missing name fails the test that
# needs it rather than the collection of the whole module)
# ---------------------------------------------------------------------------


def renumber_insertion_codes(text: str):
    """The stage's new public step: `services.protein_preparer.receptor`."""
    from services.protein_preparer.receptor import renumber_insertion_codes as step

    return step(text)


def dropped_residue_ids(source_text: str, pqr_text_: str):
    """The additive per-chain counterpart of `dropped_residue_names` (EC4)."""
    from services.protein_preparer.receptor import dropped_residue_ids as step

    return step(source_text, pqr_text_)


def dropped_residue_names(source_text: str, pqr_text_: str):
    """Today's name-only step, which EC5 promises is unchanged."""
    from services.protein_preparer.receptor import dropped_residue_names as step

    return step(source_text, pqr_text_)


def run_pdb2pqr(input_path, pqr_path, ph: float = 7.4, drop_water: bool = True) -> str:
    """The real pdb2pqr step (receptor tier only)."""
    from services.protein_preparer.receptor import run_pdb2pqr as step

    return step(input_path, pqr_path, ph=ph, drop_water=drop_water)


def prepare(protein_paths, output_dir, **kwargs) -> dict:
    """``ProteinPreparer().prepare_proteins(...)`` — the stage's public interface."""
    from services.protein_preparer import ProteinPreparer

    return ProteinPreparer().prepare_proteins(
        protein_paths=[str(path) for path in protein_paths],
        output_dir=str(output_dir),
        **kwargs,
    )


def only_entry(result: dict) -> dict:
    """The single per-protein entry of a one-protein batch."""
    assert result["prepared_proteins"], f"nothing prepared: {result.get('errors')}"
    assert len(result["prepared_proteins"]) == 1, result["prepared_proteins"]
    return result["prepared_proteins"][0]


def receptor_text(entry: dict) -> str:
    return Path(entry["pdbqt_path"]).read_text(encoding="utf-8")


def prepared_pdb_text(entry: dict) -> str:
    return Path(entry["pdb_path"]).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# The contract (EC6) and the stage's own record (EC7)
# ---------------------------------------------------------------------------

CONTRACT_DIR = REPO / "contracts" / "protein-preparer"
SCHEMA_PATH = CONTRACT_DIR / "protein-preparer.v1.schema.json"
CONTRACT_PAGE = REPO / "docs" / "contracts" / "protein-preparer.md"
STAGE_FILE = REPO / "docs" / "stages" / "28" / "stage.md"


def schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def prepared_protein_definition() -> dict:
    """``$defs.preparedProtein`` — the per-receptor entry the two fields join."""
    return schema()["$defs"]["preparedProtein"]


def result_examples() -> List[Path]:
    """The committed `prepare_proteins` result examples (not the request ones)."""
    return sorted(CONTRACT_DIR.glob("examples/prepare_proteins.*.json"))


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def page_text() -> str:
    return CONTRACT_PAGE.read_text(encoding="utf-8")


def stage_file_text() -> str:
    return STAGE_FILE.read_text(encoding="utf-8")


def declared_returns(root: Path) -> dict:
    """The `returns` map `prepare_proteins` declares, as `tools/list` answers it: the real
    protein-preparer server, built under *root* around the harness's stand-in chemistry (so it
    builds without RDKit), asked through Flask's test client."""
    from tests import harness

    server = harness.stubbed_tool_server("protein_preparer", root)
    reply = server.app.test_client().post(
        "/mcp", json={"jsonrpc": "2.0", "id": "s28-list", "method": "tools/list"},
        headers=harness.auth_headers(),
    )
    assert reply.status_code == 200, reply.get_data(as_text=True)
    tools = {tool["name"]: tool for tool in reply.get_json()["result"]["tools"]}
    assert "prepare_proteins" in tools, sorted(tools)
    return tools["prepare_proteins"]["returns"]


def run_tool(*args: str) -> subprocess.CompletedProcess:
    """Run a repository tool with this interpreter, from the repository root."""
    return subprocess.run(
        [sys.executable, *args], cwd=REPO, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=180, check=False,
    )


def output_of(done: subprocess.CompletedProcess) -> str:
    return f"exit {done.returncode}\n--- stdout ---\n{done.stdout}\n--- stderr ---\n{done.stderr}"
