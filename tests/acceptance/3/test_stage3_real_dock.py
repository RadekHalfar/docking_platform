"""Stage 3 acceptance — the real binary accepts the prepared metal ligand (EC7).

Real-dock tier (`-m image`): it needs the Moldina binary and RDKit together, which no single
service image has, so it runs in the ligand-preparer image with the repository's binary, the
way `tests/test_real_docking.py` already does:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace -e MOLDINA_PATH=/workspace/Moldina/moldina \
      mcp-ligand-preparer:<tag> python -m pytest tests/acceptance/3/test_stage3_real_dock.py \
      -m image -p no:cacheprovider

EC7 makes the *acceptance* of the file the criterion and the affinities evidence, "**not** a
threshold, because the number depends on the docking box": this checks exit 0, at least one
pose, a finite negative affinity and no `PDBQT parsing error` — the error the deleted
hand-written writer's output provoked.
"""

from __future__ import annotations

import math
import os
import shutil
from pathlib import Path

import pytest

pytest.importorskip("rdkit")
pytest.importorskip("meeko")

from stage3_support import (  # noqa: E402
    HEM_ATOM_TYPES,
    HEM_IDEAL,
    HEM_REPAIRS,
    HEM_TORSDOF,
    MOLDINA_PARSE_ERROR,
    REPO,
    all_error_text,
    atom_types,
    only_entry,
    pdbqt_text,
    prepare,
    torsdof,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.image]

MOLDINA = os.getenv("MOLDINA_PATH") or shutil.which("moldina")
#: The Stage-2 receptor the design docked against, committed as part of its golden set.
RECEPTOR = REPO / "tests" / "golden" / "2" / "6LU7.receptor.pdbqt"
#: EC7's recorded box: "box centre (-10, 12, 68), size 20x20x20, exhaustiveness 1".
BOX_CENTRE = (-10.0, 12.0, 68.0)
BOX_SIZE = (20.0, 20.0, 20.0)


@pytest.fixture(scope="module")
def prepared_metal_ligand(tmp_path_factory):
    """`HEM_ideal.sdf` through `prepare_ligands` — the file the binary has to read.

    Prepared at the **default** pH 7.4, so this is the ionised haem of EC7's pH-7.4 target
    (`{C: 34, N: 4, Fe: 1, OA: 4}`, `TORSDOF 8`): "The ionised haem docks: exit 0, no
    `PDBQT parsing error`".
    """
    if not MOLDINA:
        pytest.skip("no Moldina binary (set MOLDINA_PATH, or use the ligand-preparer image)")
    assert RECEPTOR.exists(), f"missing {RECEPTOR}"

    work = tmp_path_factory.mktemp("prepared")
    result = prepare([HEM_IDEAL], work)
    assert result["status"] == "ok", all_error_text(result)
    entry = only_entry(result)
    assert entry["repairs"] == HEM_REPAIRS, entry
    assert atom_types(pdbqt_text(entry)) == HEM_ATOM_TYPES
    assert torsdof(pdbqt_text(entry)) == HEM_TORSDOF
    return entry


def test_the_real_binary_docks_the_prepared_metal_ligand(prepared_metal_ligand, tmp_path):
    """EC7: "The real Moldina binary docks that file without a `PDBQT parsing error`: exit 0,
    at least one pose, a finite negative affinity."""
    from services.moldina_runner import MoldinaRunner

    runner = MoldinaRunner(cache_dir=str(tmp_path), moldina_path=MOLDINA)

    docked = runner.run_moldina_docking(
        receptor_path=str(RECEPTOR),
        ligand_paths=[prepared_metal_ligand["pdbqt_path"]],
        output_dir=str(tmp_path / "docking"),
        center=BOX_CENTRE,
        box_size=BOX_SIZE,
        cpu=2,
        exhaustiveness=1,
        num_modes=15,
        docking_algorithm="vina",
    )

    assert docked["status"] == "ok", docked
    assert docked["successful"] == 1, docked
    assert docked["errors"] == [], docked["errors"]

    result = docked["results"][0]
    modes = result["modes"]
    assert len(modes) >= 1, result
    best = result["best_affinity"]
    assert isinstance(best, (int, float)) and math.isfinite(best), result
    assert best < 0, f"a positive or zero best affinity is not a dock: {best}"

    logs = "\n".join(
        path.read_text(encoding="utf-8", errors="replace")
        for path in Path(tmp_path / "docking").rglob("*.log")
    )
    assert MOLDINA_PARSE_ERROR not in logs, logs[-2000:]


def test_the_iron_survives_into_the_docked_poses(prepared_metal_ligand, tmp_path):
    """EC7: "its PDBQT types the iron `Fe`" has to mean something downstream — the docked
    output the viewer and the pose converter read still carries the iron."""
    from services.moldina_runner import MoldinaRunner

    runner = MoldinaRunner(cache_dir=str(tmp_path), moldina_path=MOLDINA)
    docked = runner.run_moldina_docking(
        receptor_path=str(RECEPTOR),
        ligand_paths=[prepared_metal_ligand["pdbqt_path"]],
        output_dir=str(tmp_path / "docking"),
        center=BOX_CENTRE,
        box_size=BOX_SIZE,
        cpu=2,
        exhaustiveness=1,
        num_modes=3,
        docking_algorithm="vina",
    )

    pose_file = Path(docked["results"][0]["output_path"])
    text = pose_file.read_text(encoding="utf-8")

    assert "MODEL" in text
    assert atom_types(text).get("Fe", 0) >= 1, atom_types(text)
