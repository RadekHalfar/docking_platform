"""Shared helpers and the stage's measured targets for the Stage 3 acceptance checks.

Not a test module. Every number below is either quoted from `docs/stages/3/stage.md` or
measured by the acceptance author on 2026-12-02 in `mcp-ligand-preparer:stage2` with the
pinned stack (rdkit 2026.09.1, meeko 0.8.0, dimorphite-dl 2.1.0, openbabel-wheel 3.1.1.23)
against the committed real inputs `tests/golden/3/HEM_ideal.sdf` and
`tests/fixtures/sodium_acetate.sdf`.

The pH expectations were measured through the design's own route -- dimorphite-dl at
`precision=0.0`, then the PDB intermediate, then Meeko -- so they describe the molecule a
correct implementation must produce, not one particular way of producing it.

The converters are made to fail from outside the service (`sys.modules`, `PATH`, a stand-in
`obabel` binary, Meeko's own writer) rather than by patching `services/ligand_preparer`'s
internals, so these checks survive the stage moving code into `chemistry.py` and `status.py`.
"""

from __future__ import annotations

import collections
import contextlib
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "tests" / "fixtures"
GOLDEN = REPO / "tests" / "golden" / "3"

#: EC1's real-data case: the R0-2 salt, committed as a 3D SDF (`CC(=O)[O-].[Na+]`).
SODIUM_ACETATE = FIXTURES / "sodium_acetate.sdf"
#: EC7's real-data case: today's RCSB ideal SDF (header `CCTOOLS-1127261119`, 165 lines).
HEM_IDEAL = GOLDEN / "HEM_ideal.sdf"
BENZENE = FIXTURES / "benzene.sdf"
WATER = FIXTURES / "water.sdf"

#: The design's "`preparation_version` is the integer 2", with an absent key reading as 1.
PREPARATION_VERSION = 2

# ---------------------------------------------------------------------------
# EC1 / EC2 — how sodium acetate is refused
# ---------------------------------------------------------------------------

#: EC2: reached directly, `PDBQTWriterLegacy.write_string` returns `success=False`, an
#: **empty** string and these messages (the sodium has no AutoDock type and the Gasteiger
#: charges come back `nan`).
MEEKO_SODIUM_ACETATE_MESSAGES = ("atom number 4 has None type", "non finite charge")
#: EC1: the reason a correct implementation gives, because the one-fragment check runs first.
RDKIT_SODIUM_ACETATE_MESSAGE = "2 fragments"

# ---------------------------------------------------------------------------
# EC7 — the metal-coordinated ligand
# ---------------------------------------------------------------------------

#: EC7 pins the metal ligand at **two** pH values, so the metal check is a pH check as well:
#: "atom types `{C: 34, N: 4, Fe: 1, OA: 4}` and `TORSDOF 8`" at the default pH 7.4, where
#: haem's two propionic acid groups ionise and take their two `HD` hydroxyl hydrogens and the
#: two O-H torsions with them; "at pH 2.0, and equally with `add_hydrogens=False`, the same
#: file gives `{C: 34, N: 4, Fe: 1, OA: 4, HD: 2}` and `TORSDOF 10`".
#: Re-measured 2026-12-02 through the built pipeline in `mcp-ligand-preparer:stage2`
#: (amendment, see `docs/stages/3/acceptance.md`): pH 7.4 and pH 5.0 both give the ionised
#: state, pH 2.0 and `add_hydrogens=False` both give the neutral one.
HEM_BY_PH = {
    2.0: {"atom_types": {"C": 34, "N": 4, "Fe": 1, "OA": 4, "HD": 2}, "torsdof": 10},
    7.4: {"atom_types": {"C": 34, "N": 4, "Fe": 1, "OA": 4}, "torsdof": 8},
}
#: `prepare_ligands`' default `ph`, which the Real-data example and the real dock run at.
HEM_DEFAULT_PH = 7.4
#: The state the **default** run must produce — EC7's "Measured target ... at the default
#: pH 7.4". Used by the Real-data example (A35) and the real-dock fixture (A17), both of
#: which prepare without naming a pH.
HEM_ATOM_TYPES = HEM_BY_PH[HEM_DEFAULT_PH]["atom_types"]
HEM_TORSDOF = HEM_BY_PH[HEM_DEFAULT_PH]["torsdof"]
#: The pH-not-applied state: what the same file gives when the protonation step does not
#: run. EC7 names it so that it can never again be mistaken for the pH-7.4 target.
HEM_UNPROTONATED_ATOM_TYPES = HEM_BY_PH[2.0]["atom_types"]
HEM_UNPROTONATED_TORSDOF = HEM_BY_PH[2.0]["torsdof"]
#: EC7: "the result records `repairs: ["metal_ligated_charge"]`".
HEM_REPAIRS = ["metal_ligated_charge"]
#: EC7's named negative assertion — the pre-stage behaviour that must never return.
FORBIDDEN_ERROR_TEXT = ("UnboundLocalError", "cannot access local variable")
#: EC3: what the real binary says about the deleted writer's output.
MOLDINA_PARSE_ERROR = "PDBQT parsing error"

# ---------------------------------------------------------------------------
# EC6 — the pH expectations
# ---------------------------------------------------------------------------

IBUPROFEN_SMILES = "CC(C)Cc1ccc(cc1)C(C)C(=O)O"
ATP_SMILES = (
    "Nc1ncnc2c1ncn2[C@@H]1O[C@H](COP(=O)(O)OP(=O)(O)OP(=O)(O)O)[C@@H](O)[C@H]1O"
)

#: Ibuprofen at each pH, measured end to end: hydrogens of the prepared PDB, net formal
#: charge of the prepared molecule, and the polar hydrogens (`HD`) left in the PDBQT after
#: Meeko's non-polar merge.
IBUPROFEN_BY_PH = {
    2.0: {"hydrogens": 18, "formal_charge": 0, "polar_hydrogens": 1, "anionic_oxygens": 0},
    7.4: {"hydrogens": 17, "formal_charge": -1, "polar_hydrogens": 0, "anionic_oxygens": 1},
}
#: ATP at each pH. EC6: the observable is the anionic-oxygen count, **not** the net formal
#: charge (at pH 2.0 dimorphite also protonates adenine N1, so the net charge is 0).
ATP_BY_PH = {
    2.0: {"hydrogens": 16, "anionic_oxygens": 1},
    7.4: {"hydrogens": 12, "anionic_oxygens": 4},
}
PH_METHOD = "dimorphite-dl"
CHARGE_METHOD = "gasteiger"

#: EC6: "within the MMFF relaxation with the default `optimize=True` (measured max 0.68 Å,
#: mean 0.24, against max 9.08 Å for a fresh embedding)".
MAX_HEAVY_ATOM_SHIFT_WITH_OPTIMISE = 2.0
#: EC6: "**exactly** with `optimize=False` (measured shift 0.000 Å)" — a float tolerance,
#: not a licence to move: the SDF carries three decimals.
EXACT_COORDINATE_TOLERANCE = 1e-3

# ---------------------------------------------------------------------------
# EC12 — image budget (CF-5), as exact byte sizes
#
# The baselines below are the sizes of a **`stage-2-done`** build, not of the `:stage2`
# images that happen to sit on the owner's host. Those two differ, and the difference is
# why this section was amended on 2026-12-03 (`/amend-acceptance 3`; see
# `docs/stages/3/acceptance.md`):
#
# * The `:stage2` images were built at 13:36 +0100 on 2026-12-02, five minutes *before*
#   commit `6327331` ("ship no bytecode in images; close the gaps mutation testing found")
#   last changed `common/` -- a **Stage 2** commit, and `stage-2-done` was only tagged at
#   14:13. Every image gets `common/` through `mcp-docking-base`, so each `:stage2` image is
#   one commit behind its own source and INHERITED_BASE_DELTA_BYTES light.
# * Measured: the whole difference sits in the base's `COPY common/ /app/common/` layer
#   (50.3 kB at `:stage2`, 50.5 kB at `:stage3`); `docker history` shows every other layer,
#   the 1.33 GB apt layer and the 36.1 MB pip layer included, at an identical size in both
#   builds. `mcp-docking-base` itself, which no Stage 3 change goes near, grew by the same
#   161 bytes (1 484 423 389 -> 1 484 423 550): the inherited delta, visible on its own.
# * Why the `:stage3` sizes are a sound `stage-2-done` baseline for these four: every
#   repository path they copy is the **same git object** at `stage-2-done` and at `HEAD`
#   (`common/` 95b7bcbe, `requirements/base.txt` 12c0b162, and so on for all nine paths --
#   asserted by `test_the_baselines_of_the_four_images_are_a_like_for_like_measurement`),
#   so a build of the four at `stage-2-done` produces exactly these bytes.
#
# Rebuilding the baselines from a `git worktree` at `stage-2-done` is **not** a valid way to
# re-measure them on this host: `core.autocrlf=true` checks the fresh tree out with CRLF
# (`requirements/base.txt`: 0 CR bytes in the working tree, 768 in a worktree), which inflates
# every `COPY` layer and makes the images 1-3 kB larger than either real build.
# ---------------------------------------------------------------------------

#: What each `:stage2` image is light by, because of the stale `common/` layer above.
INHERITED_BASE_DELTA_BYTES = 161

LIGAND_PREPARER_CEILING_BYTES = 1_958_000_000
#: Measured, for context only -- nothing asserts it: `mcp-ligand-preparer:stage2`.
LIGAND_PREPARER_STAGE2_IMAGE_BYTES = 1_946_135_390
#: The like-for-like baseline the ceiling's "~11.9 MB of code" allowance is counted from:
#: the measurement above plus the inherited delta it is missing. Against it, the stage's own
#: code adds 20 515 bytes (`:stage3` measures 1 946 156 066), ~11.8 MB under the ceiling.
LIGAND_PREPARER_BASELINE_BYTES = (
    LIGAND_PREPARER_STAGE2_IMAGE_BYTES + INHERITED_BASE_DELTA_BYTES
)
#: EC12: the four images that "do not grow at all", at their `stage-2-done` sizes (measured
#: 2026-12-03 from the `:stage3` build, which for these four is the same source tree).
#: The `:stage2` images measure 161 bytes less each, for the reason above.
MUST_NOT_GROW = {
    "mcp-protein-preparer": 1_948_145_264,
    "mcp-rcsb-downloader": 1_484_443_112,
    "mcp-moldina-runner": 1_503_442_522,
    "mcp-docking-ui": 1_759_000_392,
}
#: The image all of them are built `FROM`, so `common/` and `requirements/base.txt` reach
#: every one of them through it. Measuring each image against this one localises a size
#: difference to the image's own layers instead of charging an inherited one to the stage.
SHARED_BASE_IMAGE = "mcp-docking-base"
#: `{image: its Dockerfile}`, the five that matter to EC12. The *paths* they copy are parsed
#: out of these files rather than listed here, so a `COPY` added to one of them is picked up
#: without an amendment.
IMAGE_DOCKERFILES = {
    "mcp-docking-base": "docker/base.Dockerfile",
    "mcp-protein-preparer": "docker/protein_preparer.Dockerfile",
    "mcp-rcsb-downloader": "docker/rcsb_downloader.Dockerfile",
    "mcp-moldina-runner": "docker/moldina_runner.Dockerfile",
    "mcp-docking-ui": "Dockerfile.ui",
}

#: The versions Stage 1 pinned for this image, which EC1/EC2/EC7 call "pinned versions".
PINNED_VERSIONS = {
    "rdkit": "2026.9.1",
    "meeko": "0.8.0",
    "gemmi": "0.7.5",
    "dimorphite-dl": "2.1.0",
}
#: `{import name: distribution name}` of the three tools that run in this pipeline, which
#: the design's per-ligand entry reports in `tool_versions`.
VERSION_MODULES = {
    "rdkit": "rdkit",
    "meeko": "meeko",
    "dimorphite_dl": "dimorphite-dl",
}


# ---------------------------------------------------------------------------
# Running the public interface
# ---------------------------------------------------------------------------


def preparer(cache_dir=None):
    """A `LigandPreparer` — the object that owns `prepare_ligands`."""
    from services.ligand_preparer import LigandPreparer

    return LigandPreparer(cache_dir=str(cache_dir) if cache_dir else None)


def prepare(ligand_paths, output_dir, **kwargs) -> dict:
    """`LigandPreparer().prepare_ligands(...)` — the stage's public interface."""
    return preparer().prepare_ligands(
        ligand_paths=[str(path) for path in ligand_paths],
        output_dir=str(output_dir),
        **kwargs,
    )


def only_entry(result: dict) -> dict:
    """The single prepared-ligand entry of a one-ligand batch."""
    entries = result.get("prepared_ligands") or []
    assert entries, f"nothing prepared: {result.get('errors')}"
    assert len(entries) == 1, entries
    return entries[0]


def entry_named(result: dict, ligand_id: str) -> dict:
    for entry in result.get("prepared_ligands") or []:
        if entry.get("id") == ligand_id:
            return entry
    raise AssertionError(
        f"no prepared ligand {ligand_id!r} in "
        f"{[e.get('id') for e in result.get('prepared_ligands') or []]} "
        f"(errors: {result.get('errors')})"
    )


def error_mentioning(result: dict, needle: str) -> dict:
    """The `errors` entry whose ligand name holds *needle*."""
    for error in result.get("errors") or []:
        name = str(error.get("ligand") or error.get("ligand_id") or "")
        if needle in name:
            return error
    raise AssertionError(f"no error naming {needle!r} in {result.get('errors')}")


def all_error_text(result: dict) -> str:
    return " | ".join(
        f"{error.get('ligand') or error.get('ligand_id')}: {error.get('error')}"
        for error in result.get("errors") or []
    )


def reason_text(entry: dict) -> str:
    """Everything an entry says about what it could not do.

    The stage promises "a reason" and "a `warnings` entry" without fixing one key, so this
    gathers the `warnings` list, any `*reason` field and the `note` of a provided ligand.
    """
    parts: list[str] = []
    warnings = entry.get("warnings")
    if isinstance(warnings, (list, tuple)):
        parts.extend(str(item) for item in warnings)
    elif warnings:
        parts.append(str(warnings))
    for key, value in entry.items():
        if (key.endswith("reason") or key in {"note", "notes"}) and value:
            parts.append(str(value))
    return " | ".join(parts)


def listing(directory) -> list[str]:
    return sorted(path.name for path in Path(directory).iterdir())


# ---------------------------------------------------------------------------
# Reading what was produced
# ---------------------------------------------------------------------------


def atom_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith(("ATOM", "HETATM"))]


def atom_types(text: str) -> dict[str, int]:
    """`{AutoDock atom type: count}` from a PDBQT's type column (`line[77:]`)."""
    return dict(collections.Counter(line[77:].strip() for line in atom_lines(text)))


def torsdof(text: str):
    """The `TORSDOF` value of a PDBQT, or None when the file carries no such line."""
    for line in text.splitlines():
        if line.startswith("TORSDOF"):
            return int(line.split()[1])
    return None


def element_of(line: str) -> str:
    column = line[76:78].strip() if len(line) >= 77 else ""
    return (column or line[12:16].strip().lstrip("0123456789")[:1]).upper()


def hydrogen_count(text: str) -> int:
    """Hydrogens of a PDB or PDBQT body, by element column."""
    return sum(1 for line in atom_lines(text) if element_of(line) == "H")


def read_text(path) -> str:
    return Path(path).read_text(encoding="utf-8")


def pdbqt_text(entry: dict) -> str:
    return read_text(entry["pdbqt_path"])


def prepared_pdb_text(entry: dict) -> str:
    assert entry.get("pdb_path"), f"entry has no prepared PDB: {entry}"
    return read_text(entry["pdb_path"])


def molecule_of(entry: dict):
    """The prepared molecule, read back from the entry's PDB with RDKit.

    RDKit writes and reads a formal charge in the PDB charge columns (verified `1-` for the
    ibuprofen anion), so this is how the checks observe the protonation state.
    """
    from rdkit import Chem

    mol = Chem.MolFromPDBFile(entry["pdb_path"], removeHs=False)
    assert mol is not None, f"RDKit cannot read back {entry['pdb_path']}"
    return mol


def net_formal_charge(entry: dict) -> int:
    from rdkit import Chem

    return Chem.GetFormalCharge(molecule_of(entry))


def anionic_oxygens(entry: dict) -> int:
    return sum(
        1
        for atom in molecule_of(entry).GetAtoms()
        if atom.GetSymbol() == "O" and atom.GetFormalCharge() == -1
    )


def heavy_atom_coordinates(path) -> list:
    """Heavy-atom coordinates of an SDF, MOL or PDB file, in file order."""
    from rdkit import Chem

    path = str(path)
    if path.endswith((".sdf", ".mol")):
        mol = next(
            (m for m in Chem.SDMolSupplier(path, removeHs=False) if m is not None), None
        )
    else:
        mol = Chem.MolFromPDBFile(path, removeHs=False)
    assert mol is not None, f"cannot read {path}"
    mol = Chem.RemoveHs(mol)
    conformer = mol.GetConformer()
    return [tuple(conformer.GetAtomPosition(index)) for index in range(mol.GetNumAtoms())]


def max_heavy_atom_shift(before, after) -> float:
    assert len(before) == len(after), f"{len(before)} heavy atoms became {len(after)}"
    return max(
        sum((a - b) ** 2 for a, b in zip(first, second, strict=True)) ** 0.5
        for first, second in zip(before, after, strict=True)
    )


# ---------------------------------------------------------------------------
# Building inputs
# ---------------------------------------------------------------------------


def write_ligand_sdf(path, smiles: str, seed: int = 0xC0FFEE):
    """A 3D SDF of *smiles*, the way a caller hands a ligand in.

    Built per test rather than committed, so EC6's "the heavy atoms keep the input's
    coordinates" compares the prepared output with the very file it was given.
    """
    from rdkit import Chem
    from rdkit.Chem import AllChem

    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    params = AllChem.ETKDGv3()
    params.randomSeed = seed
    assert AllChem.EmbedMolecule(mol, params) == 0, f"cannot embed {smiles}"
    AllChem.MMFFOptimizeMolecule(mol, maxIters=200)
    Chem.MolToMolFile(mol, str(path))
    return Path(path)


#: An SDF record RDKit refuses to sanitize: a neutral nitrogen with four single bonds.
#: `SDMolSupplier` drops it, so `read_ligand` fails with "No valid molecules in <path>".
UNSANITIZABLE_SDF = """overvalent
     RDKit          3D

  5  4  0  0  0  0  0  0  0  0999 V2000
    0.0000    0.0000    0.0000 N   0  0  0  0  0  0  0  0  0  0  0  0
    1.4700    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
   -0.4900    1.3900    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
   -0.4900   -0.6900    1.2000 C   0  0  0  0  0  0  0  0  0  0  0  0
   -0.4900   -0.6900   -1.2000 C   0  0  0  0  0  0  0  0  0  0  0  0
  1  2  1  0
  1  3  1  0
  1  4  1  0
  1  5  1  0
M  END
$$$$
"""

#: A Meeko-shaped single-ligand PDBQT, for the `provided` path.
PROVIDED_LIGAND_PDBQT = """REMARK SMILES CCO
REMARK SMILES IDX 1 1 2 2 3 3
ROOT
ATOM      1  C   UNL     1       0.000   0.000   0.000  1.00  0.00    +0.000 C
ATOM      2  C   UNL     1       1.500   0.000   0.000  1.00  0.00    +0.000 C
ENDROOT
BRANCH   2   3
ATOM      3  O   UNL     1       2.000   1.400   0.000  1.00  0.00    -0.300 OA
ENDBRANCH   2   3
TORSDOF 1
"""


# ---------------------------------------------------------------------------
# Making the converters fail, from outside the service
# ---------------------------------------------------------------------------


@contextlib.contextmanager
def meeko_absent():
    """Meeko can neither be imported nor constructed — the stage's `ImportError` branch.

    Both shapes are faked at once (`sys.modules["meeko"] = None` for a call-time import and
    `MoleculePreparation.__init__` raising `ImportError` for a module-level one), so the
    check does not depend on where the import sits.
    """
    import meeko

    with patch.dict(sys.modules, {"meeko": None}):
        with patch.object(
            meeko.MoleculePreparation,
            "__init__",
            side_effect=ImportError("No module named 'meeko'"),
        ):
            yield


@contextlib.contextmanager
def meeko_writer_returning(triple):
    """Meeko's real pipeline, with `PDBQTWriterLegacy.write_string` returning *triple*.

    Patching Meeko's own API (not the service) is what makes EC2 a check of the service's
    handling of the triple rather than of one call site.
    """
    from meeko import PDBQTWriterLegacy

    with patch.object(PDBQTWriterLegacy, "write_string", return_value=triple):
        yield


@contextlib.contextmanager
def with_path(value: str):
    old = os.environ.get("PATH", "")
    os.environ["PATH"] = value
    try:
        yield
    finally:
        os.environ["PATH"] = old


def obabel_absent():
    """`obabel` is not on PATH, so every Open Babel call raises `FileNotFoundError`."""
    return with_path("")


@contextlib.contextmanager
def fake_obabel(directory, script_body: str):
    """Put a stand-in `obabel` first on PATH, built from *script_body* (POSIX sh).

    Open Babel is an external CLI, so replacing the binary keeps these checks at the
    service's own boundary instead of patching its internals.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / "obabel"
    script.write_text("#!/bin/sh\n" + script_body, encoding="utf-8", newline="\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    with with_path(f"{directory}{os.pathsep}{os.environ.get('PATH', '')}"):
        yield script


#: Exits 0 having written a PDBQT with a `ROOT` and one atom but **no** `TORSDOF` line.
OBABEL_WITHOUT_TORSDOF = r"""out=""
prev=""
for a in "$@"; do
  if [ "$prev" = "-O" ]; then out="$a"; fi
  prev="$a"
done
printf '%s\n' "ROOT" \
  "ATOM      1  C   UNL     1       0.000   0.000   0.000  1.00  0.00    +0.000 C" \
  "ENDROOT" > "$out"
exit 0
"""

#: Exits 1 writing nothing, like a conversion Open Babel refuses.
OBABEL_FAILING = """echo "obabel: cannot convert" >&2
exit 1
"""


# ---------------------------------------------------------------------------
# Open file descriptors (R0-77)
# ---------------------------------------------------------------------------


def open_descriptor_count() -> int:
    """How many file descriptors this process holds (Linux only; -1 elsewhere)."""
    try:
        return len(os.listdir("/proc/self/fd"))
    except OSError:
        return -1


# ---------------------------------------------------------------------------
# Repository
# ---------------------------------------------------------------------------


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=REPO, check=False, capture_output=True, text=True, timeout=120
    )


def read_doc(relative: str) -> str:
    return (REPO / relative).read_text(encoding="utf-8")


def git_object_hash(revision: str, path: str) -> str:
    """The blob or tree hash of *path* at *revision*, or `""` when it is not there."""
    found = git("rev-parse", f"{revision}:{path}")
    return found.stdout.strip() if found.returncode == 0 else ""


_DOCKERFILE_INSTRUCTION = re.compile(
    r"^\s*(?P<keyword>COPY|ADD|FROM)\s+(?P<args>.*)$", re.IGNORECASE
)


def _dockerfile_instructions(text: str):
    """The file's logical lines, comments dropped and `\\` continuations joined."""
    buffered = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.lstrip().startswith("#"):
            continue
        if line.endswith("\\"):
            buffered += line[:-1] + " "
            continue
        yield buffered + line
        buffered = ""
    if buffered:
        yield buffered


def _dockerfile_text(relative: str, revision: str | None) -> str:
    """*relative* as it is in the working tree, or at *revision* when one is given."""
    if revision is None:
        return (REPO / relative).read_text(encoding="utf-8")
    shown = git("show", f"{revision}:{relative}")
    assert shown.returncode == 0, f"git show {revision}:{relative} failed: {shown.stderr}"
    return shown.stdout


def copied_repo_paths(image: str, revision: str | None = None) -> list[str]:
    """Every repository path *image* copies in, through its base image as well.

    Read from the `COPY`/`ADD` lines of `IMAGE_DOCKERFILES[image]`, with build flags
    (`--chown=`, `--from=`) and the destination argument dropped, following `FROM` into
    `mcp-docking-base`. This is "what source can change this image's size", derived from the
    build files themselves rather than from a list that could fall out of date. With
    *revision*, the build files are read as they were at that revision.
    """
    paths: list[str] = []
    pending = [image]
    seen_images = set()
    while pending:
        current = pending.pop()
        if current in seen_images:
            continue
        seen_images.add(current)
        text = _dockerfile_text(IMAGE_DOCKERFILES[current], revision)
        for line in _dockerfile_instructions(text):
            match = _DOCKERFILE_INSTRUCTION.match(line)
            if not match:
                continue
            arguments = [a for a in match.group("args").split() if not a.startswith("--")]
            if match.group("keyword").upper() == "FROM":
                parent = arguments[0].split(":")[0] if arguments else ""
                if parent in IMAGE_DOCKERFILES:
                    pending.append(parent)
                continue
            for source in arguments[:-1]:  # the last argument is the destination
                path = source.rstrip("/")
                if "://" not in source and path not in paths:
                    paths.append(path)
    return sorted(paths)


_LOCK_PIN = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)==(?P<version>[^\s;\\]+)")


def lock_pins(path: Path) -> dict:
    """`{package: version}` from a `requirements/*.in` or `*.txt` file."""
    pins = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "-")):
            continue
        match = _LOCK_PIN.match(line.split(" #", 1)[0].strip())
        if match:
            pins[match.group("name").lower().replace("_", "-")] = match.group("version")
    return pins


def normalise_version(version: str) -> tuple:
    """PEP 440-ish release comparison: `2026.09.1` and `2026.9.1` are one version."""
    return tuple(
        int(part) if part.isdigit() else part
        for part in str(version).strip().split(".")
    )
