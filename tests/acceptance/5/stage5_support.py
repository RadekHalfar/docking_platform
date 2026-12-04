"""Shared helpers for the Stage 5 acceptance checks (not a test module).

What the checks need, and why each helper exists:

* `load_redocking()` imports `tools/redocking.py` by path (tools/ is not a package). It must
  import where RDKit is absent — the host tier — because the design's seam 1 tests the pure
  functions there; so the module's RDKit imports belong inside the chemistry functions.
* The committed baseline (`docs/benchmarks/redocking_baseline.json`) is read twice over: once
  through `load_baseline` (the published reader) and once as plain JSON here, so a reader that
  invents defaults cannot hide a baseline that disagrees with the stage's promise. Each
  recorded statistic (the median affinity, the median RMSD) is re-derived from the repeats it
  claims to summarise.
* `run_validation_tier()` runs the published command in a subprocess and watches which compose
  projects appear while it runs, so the owner's-stack isolation is checked from outside the tier
  rather than trusted from inside it. With `baseline_path` it points the tier at another
  baseline through `DOCKING_VALIDATION_BASELINE`, which is how a miss is exercised.
* The molecule fixtures are literal text, hand-written here, so every expected RMSD is a number
  anyone can work out on paper (a hexagon of radius 1.39 Å; a translation of exactly 1.5 Å).
  Measured in `mcp-ligand-preparer:stage4` (RDKit 2026.09.1) while these checks were written.
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[3]
TOOL = REPO / "tools" / "redocking.py"
BASELINE_PATH = REPO / "docs" / "benchmarks" / "redocking_baseline.json"
NOTE_PATH = REPO / "docs" / "benchmarks" / "redocking.md"
TIER_DIR = REPO / "tests" / "validation"

# The stage's promise, written out so every check cites a number rather than recomputing it
# from the code under test.
ALGORITHMS = ("moldina", "vina")
BUDGET_SECONDS = 600
PREPARATION_KINDS = ("ligand", "receptor")
# EC2: three repeats of the default PSO search, one Vina run (owner, 2026-12-04).
TIER_REPEATS = {"moldina": 3, "vina": 1}
# EC4: the design measured five repeats per complex per setting.
DESIGN_REPEATS = 5
# EC2: the best of the PSO repeats carries the hard gate; the single Vina run is compared as it is.
STATISTIC = {"moldina": "best_of_repeats", "vina": "single"}
# The settings the exit criteria name.
SETTINGS = {
    "moldina": {"population": 500, "num_modes": 9, "cpu": 4},
    "vina": {"exhaustiveness": 8, "num_modes": 9, "cpu": 4},
}
# EC4: ±1.0 kcal/mol on the median of the PSO repeats, ±0.5 on the single Vina number
# (owner, 2026-12-04).
TOLERANCE = {"moldina": 1.0, "vina": 0.5}

# EC4 with the plan's 2026-12-03 decision: the validation set and its ligand sizes.
COMPLEXES = {
    "1HSG": {"comp_id": "MK1", "heavy_atoms": 45, "rotatable_bonds": 14},
    "6W63": {"comp_id": "X77", "heavy_atoms": 34, "rotatable_bonds": 8},
    "1STP": {"comp_id": "BTN", "heavy_atoms": 16, "rotatable_bonds": 5},
}
# EC2: the per-complex gates. `None` means recorded, not gated — 6W63's Vina ranking
# (owner, 2026-12-04).
GATES = {
    "1HSG": {"moldina": 2.0, "vina": 2.0},
    "6W63": {"moldina": 2.0, "vina": None},
    "1STP": {"moldina": 2.0, "vina": 2.0},
}
HARD_GATE = 2.0
# The box the design published for 1HSG, so the committed box can never drift silently.
CENTRE_1HSG = [13.073, 22.467, 5.557]
BOX_1HSG = [24.9, 20.2, 20.0]

# EC3: what every run must report about the preparation path.
RECEPTOR_FACTS = {"conversion_method": "meeko_polymer", "charges": "amber", "ph_method": "propka"}
LIGAND_FACTS = {"conversion_method": "meeko", "ph_applied": True}
POSE_FACTS = {"conversion_method": "meeko"}

# Folders the tier must not touch (EC6), relative to the repository root.
OWNER_TREES = ("orchestrator_output", "cache")
THROWAWAY_PREFIX = "dockingtest-"


# ---------------------------------------------------------------------------
# The code under test
# ---------------------------------------------------------------------------

def load_redocking():
    """`tools/redocking.py`, imported by path.

    Imports on the host tier too (no RDKit, no Meeko): the design tests the pure functions
    there, so the chemistry imports must sit inside the functions that need them.
    """
    assert TOOL.exists(), f"the stage's harness module is missing: {TOOL}"
    spec = importlib.util.spec_from_file_location("stage5_redocking", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def read_text(relative: str) -> str:
    path = REPO / relative
    assert path.exists(), f"missing file: {relative}"
    return path.read_text(encoding="utf-8")


_VERSION_LINE = re.compile(r"^PREPARATION_VERSION\s*=\s*(\d+)\s*$", re.MULTILINE)


def preparation_versions_in_code() -> dict[str, int]:
    """{"ligand": n, "receptor": n} read out of the two services' source.

    Read as text, not imported: neither preparer imports on the host tier.
    """
    sources = {"ligand": "services/ligand_preparer/__init__.py",
               "receptor": "services/protein_preparer/__init__.py"}
    versions = {}
    for kind, relative in sources.items():
        found = _VERSION_LINE.findall(read_text(relative))
        assert len(found) == 1, f"{relative}: expected one PREPARATION_VERSION line, found {found}"
        versions[kind] = int(found[0])
    return versions


# ---------------------------------------------------------------------------
# The committed baseline
# ---------------------------------------------------------------------------

def baseline_json() -> dict:
    """The committed baseline as plain JSON (not through `load_baseline`)."""
    assert BASELINE_PATH.exists(), f"the committed baseline is missing: {BASELINE_PATH}"
    return json.loads(BASELINE_PATH.read_text(encoding="utf-8"))


def baseline_complexes(data: dict) -> dict[str, dict]:
    """{PDB id: entry} from a baseline or report payload, whichever shape it uses."""
    raw = data.get("complexes")
    assert raw, f"no `complexes` in {sorted(data)}"
    entries = ([{**value, "pdb_id": key} for key, value in raw.items()]
               if isinstance(raw, dict) else list(raw))
    found: dict[str, dict] = {}
    for entry in entries:
        pdb_id = str(entry.get("pdb_id") or entry.get("protein_id") or "").upper()
        assert pdb_id, f"an entry carries no pdb_id: {entry}"
        assert pdb_id not in found, f"{pdb_id} appears twice"
        found[pdb_id] = entry
    return found


def median(values) -> float:
    return float(statistics.median([float(value) for value in values]))


def doctored_baseline(destination: Path, gate: float) -> Path:
    """A copy of the committed baseline whose every RMSD gate is `gate`.

    Written outside the repository and handed to the tier through
    `DOCKING_VALIDATION_BASELINE`: the one way to make a passing run miss (EC7).
    """
    payload = baseline_json()
    for entry in baseline_complexes(payload).values():
        for run in (entry.get("runs") or {}).values():
            run["rmsd_gate"] = gate
    destination.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return destination


def mentions_number(text: str, value: float) -> bool:
    """Whether `text` names `value` in any of the usual renderings."""
    forms = {f"{value}", f"{value:g}", f"{value:.1f}", f"{value:.2f}", f"{value:.3f}"}
    return any(form in text for form in forms)


# ---------------------------------------------------------------------------
# Compose
# ---------------------------------------------------------------------------

class _ComposeLoader(yaml.SafeLoader):
    """SafeLoader that tolerates compose's merge tags (`!reset`, `!override`)."""


def _keep_value(loader, _tag_suffix, node):
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_mapping(node, deep=True)


_ComposeLoader.add_multi_constructor("!", _keep_value)


def compose_services(relative: str) -> dict:
    document = yaml.load(read_text(relative), Loader=_ComposeLoader)
    return document.get("services") or {}


def service_block(relative: str, name: str) -> str:
    """The raw text of one compose service's block, for the merge tags YAML drops."""
    pattern = rf"^  {re.escape(name)}:\n(?:(?:    [^\n]*|[ \t]*)\n)*"
    match = re.search(pattern, read_text(relative), re.MULTILINE)
    assert match, f"{relative}: no `{name}:` service block"
    return match.group(0)


def environment_map(service: dict) -> dict[str, str]:
    raw = service.get("environment") or {}
    if isinstance(raw, dict):
        return {str(key): "" if value is None else str(value) for key, value in raw.items()}
    found = {}
    for entry in raw:
        key, _, value = str(entry).partition("=")
        found[key] = value
    return found


# ---------------------------------------------------------------------------
# Inner pytest sessions (tier selection)
# ---------------------------------------------------------------------------

_COLLECT_DUMP_PLUGIN = '''
import json, os

def pytest_collection_finish(session):
    with open(os.environ["STAGE5_COLLECT_DUMP"], "w", encoding="utf-8") as fh:
        json.dump([item.nodeid for item in session.items], fh)
'''


def _inner_env(plugins: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_CURRENT_TEST", None)
    parts = [str(plugins), str(REPO)]
    if env.get("PYTHONPATH"):
        parts.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(parts)
    env.update(extra or {})
    return env


def selected_ids(tmp_path: Path, *args: str) -> list[str]:
    """The node ids pytest selects for `args` (collection only), after every selection hook."""
    plugins = tmp_path / "plugins"
    plugins.mkdir(exist_ok=True)
    (plugins / "stage5_collect_dump.py").write_text(_COLLECT_DUMP_PLUGIN, encoding="utf-8")
    dump = tmp_path / f"dump-{len(list(tmp_path.glob('dump-*.json')))}.json"
    command = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-p", "stage5_collect_dump",
               "--collect-only", "-q", *args]
    proc = subprocess.run(
        command, check=False, cwd=str(REPO),
        env=_inner_env(plugins, {"STAGE5_COLLECT_DUMP": str(dump)}),
        capture_output=True, text=True, timeout=600,
    )
    assert proc.returncode in (0, 5), f"collection failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
    return json.loads(dump.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Docker, for the validation tier's isolation checks
# ---------------------------------------------------------------------------

def docker(*args: str, timeout: float = 600, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(["docker", *args], check=False, capture_output=True, text=True, timeout=timeout)
    if check:
        assert proc.returncode == 0, f"docker {' '.join(args)} failed:\n{proc.stdout}\n{proc.stderr}"
    return proc


def owner_containers() -> dict[str, str]:
    """{container name: "<id> <started at>"} for every `mcp-*` container on this engine.

    Docker's name filter matches anywhere in the name, so the prefix is applied here: another
    project's container that happens to contain `mcp-` is not the owner's stack.
    """
    listed = docker("ps", "-a", "--filter", "name=mcp-", "--format", "{{.Names}}").stdout.split()
    names = [name for name in listed if name.startswith("mcp-")]
    if not names:
        return {}
    out = docker("inspect", "--format", "{{.Name}} {{.Id}} {{.State.StartedAt}}", *names).stdout
    found = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3:
            found[parts[0].lstrip("/")] = f"{parts[1]} {parts[2]}"
    return found


def tree_mtimes(*relative: str) -> dict[str, int]:
    """{path relative to the repository: mtime_ns} for every entry under each folder."""
    found: dict[str, int] = {}
    for rel in relative:
        root = REPO / rel
        if not root.exists():
            continue
        found[rel] = root.stat().st_mtime_ns
        for base, dirs, files in os.walk(root):
            dirs[:] = [name for name in dirs if name != "__pycache__"]
            for name in dirs + files:
                path = Path(base) / name
                try:
                    found[path.relative_to(REPO).as_posix()] = path.stat().st_mtime_ns
                except OSError:
                    continue
    return found


def compose_projects() -> set[str]:
    """The compose project names docker reports as running right now."""
    proc = docker("compose", "ls", "--format", "json", check=False, timeout=120)
    if proc.returncode != 0:
        return set()
    try:
        return {str(entry["Name"]) for entry in json.loads(proc.stdout or "[]")}
    except (TypeError, ValueError, KeyError):
        return set()


# ---------------------------------------------------------------------------
# The validation tier itself
# ---------------------------------------------------------------------------

def run_validation_tier(report_path: Path, baseline_path: Path | None = None,
                        timeout: float = 3600) -> dict:
    """The stage's published command, run in a subprocess with the report path set.

    `tests/validation` rather than the whole suite, so this launcher cannot select itself.
    While it runs, the compose projects docker reports are collected every two seconds, which
    is how EC6 is checked from outside the tier. `baseline_path` is passed as
    `DOCKING_VALIDATION_BASELINE`.
    """
    extra = {"DOCKING_VALIDATION_REPORT": str(report_path)}
    if baseline_path is not None:
        extra["DOCKING_VALIDATION_BASELINE"] = str(baseline_path)
    env = _inner_env(report_path.parent, extra)
    env.setdefault("DOCKING_IMAGE_TAG", os.environ.get("DOCKING_IMAGE_TAG", "latest"))
    command = [sys.executable, "-m", "pytest", "tests/validation", "-m", "validation",
               "-p", "no:cacheprovider", "-v", "--basetemp", str(report_path.parent / "basetemp")]
    seen: set[str] = set()
    stop = threading.Event()

    def watch() -> None:
        while not stop.wait(2.0):
            seen.update(compose_projects())

    watcher = threading.Thread(target=watch, daemon=True)
    before_projects = compose_projects()
    watcher.start()
    started = time.monotonic()
    try:
        proc = subprocess.run(command, check=False, cwd=str(REPO), env=env,
                              capture_output=True, text=True, timeout=timeout)
    finally:
        stop.set()
        watcher.join(timeout=30)
    return {
        "command": command,
        "returncode": proc.returncode,
        "output": (proc.stdout or "") + "\n" + (proc.stderr or ""),
        "wall_clock": time.monotonic() - started,
        "projects_before": before_projects,
        "projects_during": seen,
        "projects_after": compose_projects(),
    }


def read_report(path: Path, run: dict) -> dict:
    assert path.exists(), (
        "the tier wrote no measured-numbers JSON at the DOCKING_VALIDATION_REPORT path "
        f"{path}; the run's output was:\n{run['output'][-6000:]}"
    )
    return json.loads(path.read_text(encoding="utf-8"))


def _numbers(value, what: str, repeats: int) -> list[float]:
    assert isinstance(value, list), f"{what}: one entry per repeat, found {value!r}"
    assert len(value) == repeats, f"{what}: {repeats} repeats were run, the report holds {value!r}"
    for item in value:
        assert isinstance(item, (int, float)) and not isinstance(item, bool), f"{what}: not a number: {item!r}"
    return [float(item) for item in value]


def report_run(entry: dict, algorithm: str) -> dict:
    """One complex's measured numbers for one algorithm.

    `rmsds` one in-place RMSD per repeat, `affinities` the modes of each repeat (best first),
    `seconds` each repeat's elapsed time — the design's report shape.
    """
    pdb_id = entry.get("pdb_id")
    repeats = TIER_REPEATS[algorithm]
    runs = entry.get("runs") or {}
    assert algorithm in runs, f"{pdb_id}: the report has no `runs.{algorithm}` (found {sorted(runs)})"
    run = runs[algorithm]
    for key in ("rmsd", "seconds"):
        assert key in run, f"{pdb_id}/{algorithm}: the report must carry `{key}`: {sorted(run)}"
    modes = run.get("affinities", run.get("affinity"))
    assert isinstance(modes, list) and len(modes) == repeats, (
        f"{pdb_id}/{algorithm}: `affinities` holds each repeat's modes, found {modes!r}"
    )
    per_repeat = []
    for index, repeat in enumerate(modes, start=1):
        assert isinstance(repeat, list) and repeat, (
            f"{pdb_id}/{algorithm} repeat {index}: the modes' affinities, found {repeat!r}"
        )
        per_repeat.append([float(value) for value in repeat])
    return {
        "rmsds": _numbers(run["rmsd"], f"{pdb_id}/{algorithm} rmsd", repeats),
        "affinities": per_repeat,
        "best_affinities": [min(repeat) for repeat in per_repeat],
        "seconds": _numbers(run["seconds"], f"{pdb_id}/{algorithm} seconds", repeats),
    }


def gate_statistic(algorithm: str, rmsds: list[float]) -> float:
    """The number the gate is applied to: the best of the PSO repeats, the single Vina run."""
    if STATISTIC[algorithm] == "best_of_repeats":
        return min(rmsds)
    assert len(rmsds) == 1, f"a `single` statistic over {rmsds}"
    return rmsds[0]


def affinity_statistic(algorithm: str, best_affinities: list[float]) -> float:
    """The number the tolerance is applied to: the median of the PSO repeats, the single Vina run."""
    if STATISTIC[algorithm] == "best_of_repeats":
        return median(best_affinities)
    return best_affinities[0]


# ---------------------------------------------------------------------------
# Molecule fixtures: literal text, with hand-computable geometry
# ---------------------------------------------------------------------------

def pdb_atom_line(record: str, serial: int, name: str, res_name: str, chain: str, res_num: str,
                  x: float, y: float, z: float, element: str, altloc: str = " ") -> str:
    """One PDB ATOM/HETATM line in its real columns (element in 77-78)."""
    return (
        f"{record:<6}{serial:>5} {name:<4}{altloc}{res_name:>3} {chain}{res_num:>4} "
        f"   {x:>8.3f}{y:>8.3f}{z:>8.3f}{1.0:>6.2f}{0.0:>6.2f}          {element:>2}"
    )


RING_RADIUS = 1.39
HYDROGEN_RADIUS = 2.47


def benzene_heavy_coordinates(start_angle: float = 0.0, shift: float = 0.0) -> list[tuple[float, float, float]]:
    """The six ring carbons, as the PDB block below writes them (three decimals)."""
    points = []
    for index in range(6):
        angle = math.radians(start_angle + 60 * index)
        points.append((round(RING_RADIUS * math.cos(angle) + shift, 3),
                       round(RING_RADIUS * math.sin(angle), 3),
                       0.0))
    return points


def benzene_pdb(start_angle: float = 0.0, shift: float = 0.0, with_hydrogens: bool = True,
                comp_id: str = "BNZ", chain: str = "A", res_num: str = "501") -> str:
    """A benzene HETATM record: a regular hexagon in the z=0 plane, optionally with its H.

    A 60° turn maps the ring onto itself, so a symmetry-corrected RMSD between the two is
    exactly 0 while an atom-order RMSD is 1.390 Å; a shift along x is exactly that shift.
    """
    lines, serial = [], 1
    for index, (x, y, z) in enumerate(benzene_heavy_coordinates(start_angle, shift), start=1):
        lines.append(pdb_atom_line("HETATM", serial, f"C{index}", comp_id, chain, res_num, x, y, z, "C"))
        serial += 1
    if with_hydrogens:
        for index in range(6):
            angle = math.radians(start_angle + 60 * index)
            lines.append(pdb_atom_line(
                "HETATM", serial, f"H{index + 1}", comp_id, chain, res_num,
                round(HYDROGEN_RADIUS * math.cos(angle) + shift, 3),
                round(HYDROGEN_RADIUS * math.sin(angle), 3), 0.0, "H"))
            serial += 1
    lines.append("END")
    return "\n".join(lines) + "\n"


# The RCSB *ideal* SDF stands 50 Å away from the instance, so a harness that docked the
# template's coordinates instead of the deposited ones could not pass unnoticed.
BENZENE_TEMPLATE_SDF = """benzene
     stage5         3D

  6  6  0  0  0  0  0  0  0  0999 V2000
   51.3900   50.0000   50.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
   50.6950   51.2040   50.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
   49.3050   51.2040   50.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
   48.6100   50.0000   50.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
   49.3050   48.7960   50.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
   50.6950   48.7960   50.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
  1  2  1  0
  2  3  2  0
  3  4  1  0
  4  5  2  0
  5  6  1  0
  6  1  2  0
M  END
$$$$
"""

# Acetic acid: four heavy atoms at centroid (1.425, 0, 0), extent (2.1, 2.2, 0).
ACID_SDF = """acetic acid
     stage5         3D

  4  3  0  0  0  0  0  0  0  0999 V2000
    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    1.5000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    2.1000    1.1000    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0
    2.1000   -1.1000    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0
  1  2  1  0
  2  3  2  0
  2  4  1  0
M  END
$$$$
"""

# The same heavy atoms, deprotonated: the pose a ligand prepared at pH 7.4 comes back as.
ACETATE_SDF = ACID_SDF.replace("M  END", "M  CHG  1   4  -1\nM  END")

ACID_WITH_HYDROGENS_SDF = """acetic acid with explicit hydrogens
     stage5         3D

  8  7  0  0  0  0  0  0  0  0999 V2000
    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    1.5000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    2.1000    1.1000    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0
    2.1000   -1.1000    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0
   -0.5000    1.0000    0.0000 H   0  0  0  0  0  0  0  0  0  0  0  0
   -0.5000   -0.5000    0.8700 H   0  0  0  0  0  0  0  0  0  0  0  0
   -0.5000   -0.5000   -0.8700 H   0  0  0  0  0  0  0  0  0  0  0  0
    3.0000   -1.4000    0.0000 H   0  0  0  0  0  0  0  0  0  0  0  0
  1  2  1  0
  2  3  2  0
  2  4  1  0
  1  5  1  0
  1  6  1  0
  1  7  1  0
  4  8  1  0
M  END
$$$$
"""

# The same heavy atoms with every hydrogen 5 Å out of place: a heavy-atom RMSD is 0, an
# all-atom one is 3.536 Å (measured, RDKit 2026.09.1).
ACID_WITH_STRAY_HYDROGENS_SDF = (
    ACID_WITH_HYDROGENS_SDF
    .replace("    0.0000 H ", "    5.0000 H ")
    .replace("    0.8700 H ", "    5.8700 H ")
    .replace("   -0.8700 H ", "    4.1300 H ")
)
STRAY_HYDROGEN_ALL_ATOM_RMSD = 3.536

# One complex PDB, hand-written, for the extraction seam: the wanted component (MK1 in chain B,
# residue 902) carries two heavy atoms, one hydrogen named like a heavy atom, a deuterium and a
# mercury whose *name* starts with H; the file also holds protein atoms, water, the same
# component in another chain and at another residue number, and another component.
COMPLEX_PDB = "\n".join([
    "HEADER    STAGE 5 EXTRACTION FIXTURE",
    pdb_atom_line("ATOM", 1, "N", "ALA", "A", "1", 10.0, 10.0, 10.0, "N"),
    pdb_atom_line("ATOM", 2, "CA", "ALA", "A", "1", 11.0, 10.0, 10.0, "C"),
    pdb_atom_line("HETATM", 3, "C1", "MK1", "B", "902", 1.0, 0.0, 0.0, "C"),
    pdb_atom_line("HETATM", 4, "N1", "MK1", "B", "902", 2.0, 0.0, 0.0, "N"),
    pdb_atom_line("HETATM", 5, "HD21", "MK1", "B", "902", 3.0, 0.0, 0.0, "H"),
    pdb_atom_line("HETATM", 6, "H", "MK1", "B", "902", 4.0, 0.0, 0.0, "H"),
    pdb_atom_line("HETATM", 7, "D1", "MK1", "B", "902", 5.0, 0.0, 0.0, "D"),
    pdb_atom_line("HETATM", 8, "HG", "MK1", "B", "902", 6.0, 0.0, 0.0, "HG"),
    pdb_atom_line("HETATM", 9, "C1", "MK1", "A", "902", -1.0, 0.0, 0.0, "C"),
    pdb_atom_line("HETATM", 10, "C1", "MK1", "B", "903", -2.0, 0.0, 0.0, "C"),
    pdb_atom_line("HETATM", 11, "O", "HOH", "B", "701", 7.0, 0.0, 0.0, "O"),
    pdb_atom_line("HETATM", 12, "C1", "X77", "B", "902", 8.0, 0.0, 0.0, "C"),
    "CONECT    3    4",
    "END",
    "",
])
# The atom names the component's own heavy atoms carry, in the wanted chain and residue.
WANTED_ATOM_NAMES = ("C1", "N1", "HG")
UNWANTED_COORDINATES = (3.0, 4.0, 5.0, 7.0, 8.0, -1.0, -2.0, 10.0, 11.0)
