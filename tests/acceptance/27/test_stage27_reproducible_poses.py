"""Stage 27, EC7: reproducibility, measured with the real Moldina binary.

Image tier (`-m image`), in the ligand-preparer test image, which has RDKit, Meeko and gemmi for
the real preparers and takes the repository's binary through `MOLDINA_PATH`:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace -e MOLDINA_PATH=/workspace/Moldina/moldina \
      mcp-ligand-preparer-test:<tag> \
      python -m pytest tests/acceptance/27/test_stage27_reproducible_poses.py -m image -p no:cacheprovider

The stage's own real-data example, in miniature and hermetic: the committed fixtures
`tests/fixtures/benzene.sdf` and `tests/fixtures/mini_protein.pdb`, prepared through the two
preparers' real Tools, docked at centre (6, 12, 18) in a 40 A box with three modes — the setting
the stage measured on 2026-12-27 (its fork table). The receptor is the fallback writer's (this
image has no pdb2pqr), which does not affect the comparison: every run here docks the same
receptor file.

Every call made here names paths inside **one work folder**, `<tmp>/stage27*/job`, and the three
servers take its parent as their path root. Path confinement (`common/path_confinement.py`,
frozen since Stage 13) refuses a call whose path arguments span two work folders, so the inputs,
the prepared files and every dock's `output_dir` are all first-level-folder siblings *inside*
that one job folder. The docks still write into a folder of their own each, so no run reads
another's poses.

What is compared is the pose file's coordinates, not its affinities: two runs that searched the
same way write the same coordinates, and the numbers in the table are this machine's, not a
promise. Self-skips only with no binary to run.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any, NamedTuple

import pytest

from tests import harness

pytestmark = [pytest.mark.acceptance, pytest.mark.image]

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "tests" / "fixtures"
MOLDINA = os.getenv("MOLDINA_PATH") or shutil.which("moldina")

#: The stage's measured setting (its fork table, runs a-e): a 40 A box over the four protein
#: atoms, three modes, a low population and exhaustiveness so each run takes seconds.
CENTRE = [6.0, 12.0, 18.0]
BOX = [40.0, 40.0, 40.0]
MODES = 3
SEED = 42
OTHER_SEED = 7


class Prepared(NamedTuple):
    """The module's one work folder and what sits in it: the prepared pair, and the real docking
    server whose path root is that folder's parent."""

    receptor: str
    ligand: str
    job: Path
    server: Any


def _call(server, tool: str, arguments: dict) -> dict:
    body = {"jsonrpc": "2.0", "id": "s27-image", "method": "tool_call",
            "params": {"name": tool, "arguments": arguments}}
    reply = server.app.test_client().post("/mcp", data=json.dumps(body),
                                          headers={"Content-Type": "application/json",
                                                   **harness.auth_headers()})
    assert reply.status_code == 200, reply.get_data(as_text=True)
    answer = reply.get_json()
    assert "error" not in answer, answer["error"]
    return answer["result"]


@pytest.fixture(scope="module")
def prepared(tmp_path_factory):
    """The two committed fixtures, prepared by the real preparers, inside the one work folder of
    every call this module makes."""
    if not MOLDINA:
        pytest.skip("no Moldina binary (set MOLDINA_PATH, or use the ligand-preparer test image)")
    root = Path(tmp_path_factory.mktemp("stage27"))
    job = root / "job"          # the one work folder: every path argument below lies inside it
    inputs = job / "inputs"
    inputs.mkdir(parents=True)
    for name in ("benzene.sdf", "mini_protein.pdb"):
        shutil.copyfile(FIXTURES / name, inputs / name)

    # Each server caches in a folder of its own, and all three take *root* as their path root, so
    # *job* is the work folder their calls share.
    roots = (str(root),)
    ligands = harness.tool_server("ligand_preparer", root / "ligand-cache", path_roots=roots)
    ligands.setup_tools()
    proteins = harness.tool_server("protein_preparer", root / "protein-cache", path_roots=roots)
    proteins.setup_tools()
    runner = harness.tool_server("moldina_runner", root / "runner-cache", path_roots=roots)
    runner.setup_tools()

    ligand = _call(ligands, "prepare_ligands", {"ligand_paths": [str(inputs / "benzene.sdf")],
                                               "output_dir": str(job / "prepared")})
    receptor = _call(proteins, "prepare_proteins", {"protein_paths": [str(inputs / "mini_protein.pdb")],
                                                    "output_dir": str(job / "prepared")})
    assert ligand["prepared_ligands"], ligand
    assert receptor["prepared_proteins"], receptor
    return Prepared(receptor=receptor["prepared_proteins"][0]["pdbqt_path"],
                    ligand=ligand["prepared_ligands"][0]["pdbqt_path"],
                    job=job, server=runner)


def _dock(prepared: Prepared, *, seed, algorithm, run) -> dict:
    """One dock of the prepared pair with *seed*, its output in `dock_<run>` of the work folder
    the prepared pair lies in (one work folder per call, as confinement requires)."""
    output_dir = prepared.job / f"dock_{run}"
    assert not output_dir.exists(), f"{output_dir} is a second run's folder"
    return _call(prepared.server, "run_docking", {
        "receptor_path": prepared.receptor,
        "ligand_paths": [prepared.ligand],
        "output_dir": str(output_dir),
        "center": CENTRE,
        "box_size": BOX,
        "docking_algorithm": algorithm,
        "cpu": 2,
        "population": 50,
        "exhaustiveness": 1,
        "num_modes": MODES,
        "seed": seed,
    })


def _poses_digest(result: dict) -> str:
    """The SHA-256 of the pose file's coordinate lines (the stage's own comparison)."""
    text = Path(result["results"][0]["output_path"]).read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if line.startswith(("ATOM", "HETATM"))]
    assert lines, text
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


@pytest.mark.parametrize("algorithm", ["moldina", "vina"])
def test_two_runs_of_one_seed_produce_identical_poses(prepared, algorithm):
    """EC7: "two runs of identical inputs with one seed produce identical pose files" — in both
    searches (the stage measured a = b for PSO and h = i for Vina)."""
    first = _dock(prepared, seed=SEED, algorithm=algorithm, run=f"{algorithm}_a")
    second = _dock(prepared, seed=SEED, algorithm=algorithm, run=f"{algorithm}_b")

    assert first["status"] == "ok" and second["status"] == "ok", (first["errors"], second["errors"])
    assert first["seed"] == second["seed"] == SEED
    assert _poses_digest(first) == _poses_digest(second)
    assert [mode["affinity"] for mode in first["results"][0]["modes"]] == \
           [mode["affinity"] for mode in second["results"][0]["modes"]]


def test_another_seed_searches_differently(prepared):
    """EC7: "with different seeds they do not" — the stage measured run c (seed 7) against runs
    a and b (seed 42) in the product-default PSO search."""
    seeded = _dock(prepared, seed=SEED, algorithm="moldina", run="pso_c")
    other = _dock(prepared, seed=OTHER_SEED, algorithm="moldina", run="pso_d")

    assert seeded["status"] == "ok" and other["status"] == "ok", (seeded["errors"], other["errors"])
    assert other["seed"] == OTHER_SEED
    assert _poses_digest(seeded) != _poses_digest(other)


def test_the_real_run_records_the_seed_in_its_files_too(prepared):
    """EC2 with the real binary: the run that reproduced is the run whose `parameters_<run_id>.txt`
    and progress file name the seed, so a bundle of it can be re-docked."""
    result = _dock(prepared, seed=SEED, algorithm="moldina", run="pso_e")

    parameters = Path(result["parameters_file"]).read_text(encoding="utf-8")
    progress = json.loads(Path(result["progress_file"]).read_text(encoding="utf-8"))
    assert f"seed = {SEED}" in parameters, parameters
    assert progress["seed"] == SEED, progress
    assert progress["status"] == "completed", progress
