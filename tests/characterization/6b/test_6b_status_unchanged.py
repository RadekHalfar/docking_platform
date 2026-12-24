"""The `status` the four producers report today for today's input shapes, pinned for Stage 6b
(EC13, EC16): the stage moves the ok/partial/failed rule to `common/batch_status.py` and must keep
"same values as today for the same inputs".

Ligand preparation, pose conversion and receptor preparation through their pure status functions
(`services/ligand_preparer/status.py`, `services.protein_preparer.batch_status`, which the design
keeps as delegations); docking through `MoldinaRunner.run_moldina_docking` with the engine replaced
by a stand-in `Popen` (the docking status is decided inside it).

    python3 -m pytest tests/characterization/6b -p no:cacheprovider
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, List, Optional
from unittest.mock import patch

import pytest

REPO = Path(__file__).resolve().parents[3]
RECEPTOR = REPO / "tests" / "golden" / "2" / "6LU7.receptor.pdbqt"
#: A box on the receptor: `6LU7.receptor.pdbqt` spans x -51.1..-0.2, y -20.6..46.2, z 28.0..88.0,
#: and 467 of its 2,918 ATOM records lie inside this one. The docking pins below are about the
#: `status` the runner reports, not about the box; the box only has to be one the runner accepts.
CENTER = (-26.0, 13.0, 59.0)
BOX_SIZE = (20.0, 20.0, 20.0)

MEEKO = {"conversion_method": "meeko"}
PROVIDED = {"conversion_method": "provided"}
OPENBABEL = {"conversion_method": "openbabel"}
NO_METHOD: dict = {}
ERROR = {"ligand": "/x/salt.sdf", "error": "2 fragments", "tool": "rdkit"}


# ---------------------------------------------------------------------------
# Ligand preparation
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "prepared, errors, total, expected",
    [
        ([MEEKO], [], 1, "ok"),
        ([MEEKO, PROVIDED], [], 2, "ok"),
        ([PROVIDED], [], 1, "ok"),
        ([MEEKO, OPENBABEL], [], 2, "partial"),
        ([NO_METHOD], [], 1, "partial"),
        ([MEEKO], [ERROR], 2, "partial"),
        ([OPENBABEL], [ERROR], 2, "partial"),
        ([], [ERROR], 1, "failed"),
        ([], [], 0, "failed"),
        ([MEEKO], [], 0, "failed"),
        ([MEEKO], [], -1, "failed"),
    ],
)
def test_the_ligand_batch_status(prepared, errors, total, expected):
    from services.ligand_preparer.status import batch_status

    assert batch_status(prepared, errors, total) == expected


# ---------------------------------------------------------------------------
# Pose conversion
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "converted, errors, expected",
    [
        ([MEEKO], [], "ok"),
        ([OPENBABEL], [], "ok"),  # the Open Babel pose path writes a complete file
        ([MEEKO, MEEKO], [{"ligand_id": "HEM", "error": "missing"}], "partial"),
        ([], [{"ligand_id": "HEM", "error": "missing"}], "failed"),
        ([], [], "failed"),
    ],
)
def test_the_pose_conversion_status(converted, errors, expected):
    from services.ligand_preparer.status import pose_status

    assert pose_status(converted, errors) == expected


# ---------------------------------------------------------------------------
# Receptor preparation
# ---------------------------------------------------------------------------

POLYMER = {"conversion_method": "meeko_polymer"}
MANUAL = {"conversion_method": "manual_rigid", "fallback_reason": "pdb2pqr exited 1"}


@pytest.mark.parametrize(
    "prepared, errors, total, expected",
    [
        ([POLYMER], [], 1, "ok"),
        ([POLYMER, POLYMER], [], 2, "ok"),
        ([MANUAL], [], 1, "partial"),
        ([POLYMER, MANUAL], [], 2, "partial"),
        ([MEEKO], [], 1, "partial"),
        ([POLYMER], [{"error": "x"}], 2, "partial"),
        ([], [{"error": "x"}], 1, "failed"),
        ([], [], 0, "failed"),
        ([POLYMER], [], 0, "failed"),
    ],
)
def test_the_receptor_batch_status(prepared, errors, total, expected):
    from services.protein_preparer import METHOD_POLYMER, batch_status

    assert METHOD_POLYMER == "meeko_polymer"
    assert batch_status(prepared, errors, total) == expected


# ---------------------------------------------------------------------------
# Docking
# ---------------------------------------------------------------------------

MODE_TABLE = (
    "mode |   affinity | dist from best mode\n"
    "     | (kcal/mol) | rmsd l.b.| rmsd u.b.\n"
    "-----+------------+----------+----------\n"
    "   1       -6.100          0          0\n"
    "   2       -5.100      12.27      13.64\n"
)
POSE = "MODEL 1\nREMARK VINA RESULT:    -6.100      0.000      0.000\nROOT\nENDROOT\nTORSDOF 0\nENDMDL\n"


class _Proc:
    def __init__(self, returncode: int, stdout: str, stderr: str):
        self.returncode = returncode
        self._out = (stdout, stderr)

    def communicate(self, timeout: Optional[float] = None):
        return self._out

    def terminate(self) -> None:
        pass

    def kill(self) -> None:
        pass


class _FakeEngine:
    """`subprocess.Popen` stand-in: exit 0 with a mode table and a pose, or exit 1 for a stem
    listed in *failing*."""

    def __init__(self, failing: List[str]):
        self.failing = set(failing)

    def __call__(self, cmd, *args: Any, **kwargs: Any):
        cmd = [str(part) for part in cmd]
        stem = Path(cmd[cmd.index("--ligand") + 1]).stem
        if stem in self.failing:
            return _Proc(1, "", f"{stem}: stand-in engine error")
        Path(cmd[cmd.index("--out") + 1]).write_text(POSE, encoding="utf-8")
        return _Proc(0, MODE_TABLE, "")


class _Subprocess:
    def __init__(self, popen):
        self.Popen = popen

    def __getattr__(self, name: str) -> Any:
        return getattr(subprocess, name)


def _dock(tmp_path: Path, stems: List[str], failing: List[str], **kwargs: Any):
    from services.moldina_runner import MoldinaRunner

    with patch("services.moldina_runner.platform.system", return_value="Linux"):
        runner = MoldinaRunner(cache_dir=str(tmp_path / "cache"), moldina_path=str(tmp_path / "bin" / "moldina"))
    folder = tmp_path / "ligands"
    folder.mkdir(parents=True, exist_ok=True)
    ligands = []
    for stem in stems:
        path = folder / f"{stem}.pdbqt"
        path.write_text("REMARK stand-in\nROOT\nENDROOT\nTORSDOF 0\n", encoding="utf-8")
        ligands.append(str(path))
    with patch("services.moldina_runner.subprocess", _Subprocess(_FakeEngine(failing))):
        return runner.run_moldina_docking(receptor_path=str(RECEPTOR), ligand_paths=ligands,
                                          output_dir=str(tmp_path / "docking_results"),
                                          center=CENTER, box_size=BOX_SIZE, **kwargs)


def test_docking_every_ligand_is_ok(tmp_path):
    result = _dock(tmp_path, ["lig_a", "lig_b"], failing=[])

    assert result["status"] == "ok"
    assert (result["successful"], result["failed"], result["errors"], result["failed_ligands"]) == (2, 0, [], [])


def test_docking_with_one_failure_is_partial_and_names_it(tmp_path):
    result = _dock(tmp_path, ["lig_a", "lig_b"], failing=["lig_b"])

    assert result["status"] == "partial"
    assert (result["successful"], result["failed"]) == (1, 1)
    assert [entry["ligand_id"] for entry in result["failed_ligands"]] == ["lig_b"]
    assert result["errors"][0].startswith("lig_b: ")


def test_docking_with_every_ligand_failing_raises(tmp_path):
    with pytest.raises(RuntimeError, match="Moldina execution failed for all ligands"):
        _dock(tmp_path, ["lig_a", "lig_b"], failing=["lig_a", "lig_b"])


def test_docking_stopped_before_it_starts_reports_stopped(tmp_path):
    from common.docking_stop import request_docking_stop

    out = tmp_path / "docking_results"
    out.mkdir()
    assert request_docking_stop(out, "charstop") is True

    result = _dock(tmp_path, ["lig_a", "lig_b"], failing=[], run_id="charstop")

    assert result["status"] == "stopped"
    assert result["stopped"] is True
    assert result["skipped"] == 2
