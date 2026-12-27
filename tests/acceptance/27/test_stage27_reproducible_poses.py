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
    """The two committed fixtures, prepared by the real preparers: `(receptor, ligand)`."""
    if not MOLDINA:
        pytest.skip("no Moldina binary (set MOLDINA_PATH, or use the ligand-preparer test image)")
    root = Path(tmp_path_factory.mktemp("stage27"))
    inputs = root / "inputs"
    inputs.mkdir()
    for name in ("benzene.sdf", "mini_protein.pdb"):
        shutil.copyfile(FIXTURES / name, inputs / name)

    ligands = harness.tool_server("ligand_preparer", root / "ligand")
    ligands.setup_tools()
    proteins = harness.tool_server("protein_preparer", root / "protein")
    proteins.setup_tools()

    ligand = _call(ligands, "prepare_ligands", {"ligand_paths": [str(inputs / "benzene.sdf")],
                                               "output_dir": str(root / "prepared")})
    receptor = _call(proteins, "prepare_proteins", {"protein_paths": [str(inputs / "mini_protein.pdb")],
                                                    "output_dir": str(root / "prepared")})
    assert ligand["prepared_ligands"], ligand
    assert receptor["prepared_proteins"], receptor
    return (receptor["prepared_proteins"][0]["pdbqt_path"], ligand["prepared_ligands"][0]["pdbqt_path"])


def _dock(tmp_path, prepared, *, seed, algorithm, run) -> dict:
    """One dock of the prepared pair with *seed*, in its own output folder."""
    receptor, ligand = prepared
    # Both the prepared pair (made once for the module) and this run's output folder have to lie
    # inside the server's work folders.
    server = harness.tool_server("moldina_runner", tmp_path / f"runner_{run}",
                                 path_roots=(str(Path(receptor).parents[1]), str(tmp_path)))
    server.setup_tools()
    return _call(server, "run_docking", {
        "receptor_path": receptor,
        "ligand_paths": [ligand],
        "output_dir": str(tmp_path / f"dock_{run}"),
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
def test_two_runs_of_one_seed_produce_identical_poses(tmp_path, prepared, algorithm):
    """EC7: "two runs of identical inputs with one seed produce identical pose files" — in both
    searches (the stage measured a = b for PSO and h = i for Vina)."""
    first = _dock(tmp_path, prepared, seed=SEED, algorithm=algorithm, run="a")
    second = _dock(tmp_path, prepared, seed=SEED, algorithm=algorithm, run="b")

    assert first["status"] == "ok" and second["status"] == "ok", (first["errors"], second["errors"])
    assert first["seed"] == second["seed"] == SEED
    assert _poses_digest(first) == _poses_digest(second)
    assert [mode["affinity"] for mode in first["results"][0]["modes"]] == \
           [mode["affinity"] for mode in second["results"][0]["modes"]]


def test_another_seed_searches_differently(tmp_path, prepared):
    """EC7: "with different seeds they do not" — the stage measured run c (seed 7) against runs
    a and b (seed 42) in the product-default PSO search."""
    seeded = _dock(tmp_path, prepared, seed=SEED, algorithm="moldina", run="c")
    other = _dock(tmp_path, prepared, seed=OTHER_SEED, algorithm="moldina", run="d")

    assert seeded["status"] == "ok" and other["status"] == "ok", (seeded["errors"], other["errors"])
    assert other["seed"] == OTHER_SEED
    assert _poses_digest(seeded) != _poses_digest(other)


def test_the_real_run_records_the_seed_in_its_files_too(tmp_path, prepared):
    """EC2 with the real binary: the run that reproduced is the run whose `parameters_<run_id>.txt`
    and progress file name the seed, so a bundle of it can be re-docked."""
    result = _dock(tmp_path, prepared, seed=SEED, algorithm="moldina", run="e")

    parameters = Path(result["parameters_file"]).read_text(encoding="utf-8")
    progress = json.loads(Path(result["progress_file"]).read_text(encoding="utf-8"))
    assert f"seed = {SEED}" in parameters, parameters
    assert progress["seed"] == SEED, progress
    assert progress["status"] == "completed", progress
