"""Shared helpers and the stage's measured targets for the Stage 2 acceptance checks.

Not a test module. Every number below is either quoted from
`docs/stages/2/stage.md` or measured by the acceptance author on 2026-12-02 in
`mcp-protein-preparer:stage1` against the real 6LU7 mmCIF, reproducing the design's probe
(pdb2pqr 3.8.0 / PROPKA 3.5.1 / Meeko 0.8.0 / RDKit 2026.09.1 / gemmi 0.7.5).
"""

from __future__ import annotations

import collections
import json
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
GOLDEN = REPO / "tests" / "golden" / "2"
GOLDEN_INPUT = GOLDEN / "6LU7.cif"
GOLDEN_PDBQT = GOLDEN / "6LU7.receptor.pdbqt"
GOLDEN_VERSIONS = GOLDEN / "versions.json"
GOLDEN_SUMMARY = GOLDEN / "summary.json"
GOLDEN_REGENERATE = GOLDEN / "REGENERATE.md"
#: The golden set EC1 defines, as repository-relative paths.
GOLDEN_SET = tuple(
    f"tests/golden/2/{path.name}"
    for path in (GOLDEN_INPUT, GOLDEN_PDBQT, GOLDEN_VERSIONS, GOLDEN_SUMMARY, GOLDEN_REGENERATE)
)

# ---------------------------------------------------------------------------
# The stage's promise (exit criteria 1, 2 and 7)
# ---------------------------------------------------------------------------

#: Versions Stage 1 pinned (`requirements/chemistry.in`, `requirements/protein-preparer.in`).
PINNED_VERSIONS = {
    "meeko": "0.8.0",
    "rdkit": "2026.9.1",
    "gemmi": "0.7.5",
    "pdb2pqr": "3.8.0",
    "propka": "3.5.1",
}
TOOLS = tuple(PINNED_VERSIONS)

#: EC1, at the default pH 7.4 with default flags (the real-data example).
TARGET_ATOMS = 2918
#: The design's independently defined atom counts for `6LU7.cif` (no arithmetic relation:
#: the pipeline adds hydrogens and then merges the non-polar ones).
INITIAL_ATOMS_6LU7 = 2500  # the input as read
ATOMS_REMOVED_6LU7 = 113  # 84 waters + 29 atoms of the N3 inhibitor, dropped in cleaning
TARGET_ATOM_TYPES = {"C": 1300, "HD": 529, "OA": 449, "N": 398, "A": 213, "SA": 22, "NA": 7}
TARGET_DISTINCT_CHARGES = 121
TARGET_CHARGE_MIN = -0.549
TARGET_CHARGE_MAX = 0.345
GOLDEN_PDBQT_BYTES = 233_440

#: EC1's named negative assertions — the pre-stage shape, measured on today's code.
PRE_STAGE_ATOMS = 4798
PRE_STAGE_ATOM_TYPES = {"NA": 408, "C": 1534, "OA": 452, "SA": 22, "HD": 2382}
PRE_STAGE_SINGLE_CHARGE = "+0.000"

#: EC2: total hydrogens of `pdb_path` (the `Polymer.to_pdb()` output), the polar-only `HD`
#: count of the receptor PDBQT after Meeko's non-polar merge, and His172 of the S1 pocket.
TOTAL_HYDROGENS_PH5 = 2345
TOTAL_HYDROGENS_PH8 = 2339
POLAR_HYDROGENS_PH5 = 535
POLAR_HYDROGENS_PH8 = 529
TITRATABLE_RESIDUE = ("A", "172", "HIS")  # chain, residue number, residue name
TITRATABLE_HYDROGEN = "HE2"

#: EC11: the non-standard residues pdb2pqr drops from 6LU7 (the N3 inhibitor).
DROPPED_RESIDUES_6LU7 = ["010", "02J", "PJE"]

PREPARATION_VERSION = 2

#: Baseline image sizes at tag `stage1` (EC8/CF-5), in bytes from `docker image inspect`.
BASELINE_IMAGE_SIZES = {
    "mcp-protein-preparer": 1_948_202_734,
    "mcp-ligand-preparer": 1_946_231_328,
    "mcp-rcsb-downloader": 1_484_523_104,
    "mcp-moldina-runner": 1_503_542_766,
    "mcp-docking-ui": 1_759_059_288,
}
#: The three images CF-5 forbids to grow at all.
MUST_NOT_GROW = ("mcp-rcsb-downloader", "mcp-moldina-runner", "mcp-docking-ui")


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

def structure_6lu7() -> Path:
    """The real 6LU7 mmCIF the golden set and the real-data example are built from.

    EC1: `cache/` is git-ignored, so the input is committed as `tests/golden/2/6LU7.cif`;
    the owner's local copy is only a fallback.
    """
    for candidate in (GOLDEN_INPUT, REPO / "cache" / "6LU7.cif"):
        if candidate.exists():
            return candidate
    raise AssertionError(
        "no real 6LU7 mmCIF found: commit the input of the golden set as "
        "tests/golden/2/6LU7.cif (cache/ is git-ignored, so CI cannot read it)"
    )


# ---------------------------------------------------------------------------
# Reading a receptor PDBQT / a prepared PDB
# ---------------------------------------------------------------------------

def atom_lines(text: str) -> list[str]:
    """The ``ATOM``/``HETATM`` lines of a PDBQT or PDB body."""
    return [line for line in text.splitlines() if line.startswith(("ATOM", "HETATM"))]


def charge_fields(lines: list[str]) -> list[str]:
    """The raw charge column (``line[70:76]``) of each PDBQT atom line."""
    return [line[70:76] for line in lines]


def charges(lines: list[str]) -> list[float]:
    return [float(field) for field in charge_fields(lines)]


def atom_types(lines: list[str]) -> dict[str, int]:
    """``{AutoDock atom type: count}`` from the PDBQT type column (``line[77:]``)."""
    return dict(collections.Counter(line[77:].strip() for line in lines))


def atom_name(line: str) -> str:
    return line[12:16].strip()


def residue_of(line: str) -> tuple[str, str, str]:
    """``(chain, residue number, residue name)`` of one fixed-column atom line."""
    return (line[21], line[22:26].strip(), line[17:20].strip())


def element_of(line: str) -> str:
    """The element of one atom line: columns 77-78 when filled, else the atom name."""
    column = line[76:78].strip() if len(line) >= 77 else ""
    return column or atom_name(line).lstrip("0123456789")[:1]


def hydrogen_count(text: str) -> int:
    return sum(1 for line in atom_lines(text) if element_of(line).upper() == "H")


def residue_atom_names(text: str, chain: str, res_num: str) -> list[str]:
    return sorted(
        atom_name(line)
        for line in atom_lines(text)
        if line[21] == chain and line[22:26].strip() == res_num
    )


def residue_names_at(text: str, chain: str, res_num: str) -> set[str]:
    return {
        residue_of(line)[2]
        for line in atom_lines(text)
        if line[21] == chain and line[22:26].strip() == res_num
    }


def lf_bytes(path: Path) -> bytes:
    """A file's bytes with CRLF normalised to LF.

    `core.autocrlf` is on for this working tree, so a text-classified golden file can
    reach the test with CRLF; `test_golden_set_is_kept_at_lf` guards the committed form.
    """
    return path.read_bytes().replace(b"\r\n", b"\n")


# ---------------------------------------------------------------------------
# Running the public interface
# ---------------------------------------------------------------------------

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
# Versions
# ---------------------------------------------------------------------------

def normalise_version(version: str) -> tuple:
    """PEP 440-ish release comparison: ``2026.09.1`` and ``2026.9.1`` are one version."""
    parts = []
    for part in str(version).strip().split("."):
        parts.append(int(part) if part.isdigit() else part)
    return tuple(parts)


def installed_versions() -> dict[str, str]:
    """``{tool: version}`` of the five chemistry packages in the running interpreter."""
    import importlib

    found = {}
    for name in TOOLS:
        module = importlib.import_module(name)
        found[name] = getattr(module, "__version__", None) or getattr(module, "VERSION", "")
    return found


_LOCK_PIN = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)==(?P<version>[^\s;\\]+)")


def lock_pins(path: Path) -> dict[str, str]:
    """``{package: version}`` from a `requirements/*.in` or `*.txt` file."""
    pins = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "-")):
            continue
        match = _LOCK_PIN.match(line.split(" #", 1)[0].strip())
        if match:
            pins[match.group("name").lower()] = match.group("version")
    return pins


def golden_versions() -> dict[str, str]:
    """The versions recorded beside the golden file (flat ``{tool: version}`` map)."""
    assert GOLDEN_VERSIONS.exists(), f"missing {GOLDEN_VERSIONS.relative_to(REPO).as_posix()}"
    data = json.loads(GOLDEN_VERSIONS.read_text(encoding="utf-8"))
    if "tool_versions" in data:
        data = data["tool_versions"]
    return data


# ---------------------------------------------------------------------------
# Repository
# ---------------------------------------------------------------------------

def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=REPO, check=False, capture_output=True, text=True, timeout=120
    )


def read_doc(relative: str) -> str:
    return (REPO / relative).read_text(encoding="utf-8")
