"""Stage 4 acceptance — the stage's real-data example, with the real Moldina binary
(exit criteria 1, 2 and 5; Q1).

Image tier (`-m image`), in the `mcp-moldina-runner` image, which carries the binary:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-moldina-runner:<tag> \
      python -m pytest tests/acceptance/4/test_stage4_real_dock.py -m image -p no:cacheprovider

The stage file's real-data example: "In the `mcp-moldina-runner` image with the real binary,
against `tests/golden/2/6LU7.receptor.pdbqt`: a two-ligand run where one ligand's log path is
blocked ... finishes with one docked pose and one named per-ligand failure, `status:
"partial"`, and `docking_progress_<run_id>.json` ends `completed` with `failed: 1`; the same
run with `MOLDINA_PATH=/nonexistent` fails with both ligands named and the progress file ends
`failed`, never `running`."

The ligand is a benzene ring written here as a one-root PDBQT (no RDKit in this image). The
acceptance author docked exactly this file against this receptor in
`mcp-moldina-runner:r1close` on 2026-12-03: exit 0, two modes, best −3.324 kcal/mol. The
checks below assert a finite negative affinity and at least one pose, not that number — the
value depends on the box and the random seed.
"""

from __future__ import annotations

import math
import os
import shutil
from pathlib import Path

import pytest

pytestmark = [pytest.mark.acceptance, pytest.mark.image]

REPO = Path(__file__).resolve().parents[3]
RECEPTOR = REPO / "tests" / "golden" / "2" / "6LU7.receptor.pdbqt"
MOLDINA = os.getenv("MOLDINA_PATH") or shutil.which("moldina")
#: A box over the receptor's 6LU7 binding site, the one Stage 3's real dock used.
BOX_CENTRE = (-10.0, 12.0, 68.0)
BOX_SIZE = (20.0, 20.0, 20.0)


def _benzene_pdbqt() -> str:
    lines = ["REMARK  Name = benzene", "ROOT"]
    for index in range(6):
        angle = math.pi / 3 * index
        x, y, z = 1.39 * math.cos(angle), 1.39 * math.sin(angle), 0.0
        lines.append(
            "ATOM  %5d  C%-2d UNL     1    %8.3f%8.3f%8.3f  1.00  0.00     0.000 A "
            % (index + 1, index + 1, x, y, z)
        )
    lines += ["ENDROOT", "TORSDOF 0", ""]
    return "\n".join(lines)


@pytest.fixture
def two_ligands(tmp_path):
    if not MOLDINA:
        pytest.skip("no Moldina binary (set MOLDINA_PATH, or use the moldina-runner image)")
    assert RECEPTOR.exists(), f"missing {RECEPTOR}"
    folder = tmp_path / "ligands"
    folder.mkdir()
    paths = []
    for stem in ("lig_a", "lig_b"):
        path = folder / f"{stem}.pdbqt"
        path.write_text(_benzene_pdbqt(), encoding="utf-8")
        paths.append(str(path))
    return paths


def _runner(tmp_path, moldina_path):
    from services.moldina_runner import MoldinaRunner

    return MoldinaRunner(cache_dir=str(tmp_path / "cache"), moldina_path=moldina_path)


def _dock(runner, ligands, out, run_id):
    return runner.run_moldina_docking(
        receptor_path=str(RECEPTOR),
        ligand_paths=ligands,
        output_dir=str(out),
        center=BOX_CENTRE,
        box_size=BOX_SIZE,
        cpu=2,
        exhaustiveness=1,
        num_modes=3,
        docking_algorithm="vina",
        run_id=run_id,
    )


def _progress(out: Path, run_id: str) -> dict:
    import json

    path = out / f"docking_progress_{run_id}.json"
    assert path.exists(), sorted(p.name for p in out.iterdir())
    return json.loads(path.read_text(encoding="utf-8"))


def test_the_real_binary_run_with_one_blocked_log_is_partial_and_ends_completed(two_ligands, tmp_path):
    """The real-data example, first half: one ligand's log path is blocked by a directory, so
    that ligand fails by name while the other really docks; the result is `partial` and the
    run's progress file ends `completed` with `failed: 1` (EC1, EC2, EC5)."""
    out = tmp_path / "docking_results"
    (out / "lig_b_moldina_output.log").mkdir(parents=True)

    result = _dock(_runner(tmp_path, MOLDINA), two_ligands, out, "realpartial")

    assert result["status"] == "partial", result
    assert result["run_id"] == "realpartial"
    assert (result["total"], result["successful"], result["failed"]) == (2, 1, 1), result
    assert [failure["ligand_id"] for failure in result["failed_ligands"]] == ["lig_b"], result
    assert result["failed_ligands"][0]["error"], result["failed_ligands"]

    docked = result["results"][0]
    assert docked["ligand_id"] == "lig_a"
    assert docked["modes"], docked
    best = docked["best_affinity"]
    assert isinstance(best, (int, float)) and math.isfinite(best) and best < 0, docked
    assert Path(docked["output_path"]).read_text(encoding="utf-8").count("MODEL") >= 1

    progress = _progress(out, "realpartial")
    assert progress["status"] == "completed", progress
    assert progress["failed"] == 1, progress
    assert progress["in_progress"] == [], progress
    assert (out / "center_realpartial.txt").exists(), sorted(p.name for p in out.iterdir())


def test_a_missing_real_binary_fails_both_ligands_and_ends_failed(two_ligands, tmp_path):
    """The real-data example, second half: "the same run with `MOLDINA_PATH=/nonexistent`
    fails with both ligands named and the progress file ends `failed`, never `running`"
    (EC1)."""
    out = tmp_path / "docking_results"

    with pytest.raises(RuntimeError) as raised:
        _dock(_runner(tmp_path, "/nonexistent"), two_ligands, out, "realfailed")

    message = str(raised.value)
    assert "lig_a" in message and "lig_b" in message, message
    progress = _progress(out, "realfailed")
    assert progress["status"] == "failed", progress
    assert progress["in_progress"] == [], progress
