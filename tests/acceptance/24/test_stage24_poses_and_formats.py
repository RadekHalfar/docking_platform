"""Stage 24, EC6 and EC7: a pose file left by an earlier run never counts as this run's
(`.scratch/r11-findings/issues/01`), and a pose format `convert_docked_poses` cannot write is
reported instead of silently replaced (`.scratch/r11-findings/issues/06`).

Host tier: the real runner around a stand-in binary, and the stand-in ligand preparer, both
from the harness.

    python3 -m pytest tests/acceptance/24/test_stage24_poses_and_formats.py -p no:cacheprovider
"""

from __future__ import annotations

import json

import pytest
from stage24_support import files_under, ligand_file, pose_file, strings

from tests import harness

pytestmark = pytest.mark.acceptance

STALE_AFFINITY = "-1.000"

#: What a Moldina run prints: two modes, best first (the stand-in binary's own table).
MODE_TABLE = (
    "mode |   affinity | dist from best mode\n"
    "     | (kcal/mol) | rmsd l.b.| rmsd u.b.\n"
    "-----+------------+----------+----------\n"
    "   1       -9.100          0          0\n"
    "   2       -8.400      1.912      3.207\n"
)


def _dock(runner, root, output_dir):
    receptor = harness.receptor_with_atoms_at(root / "prepared" / "receptor.pdbqt", [(1.0, 2.0, 3.0)])
    return runner.run_moldina_docking(
        receptor_path=receptor.pdbqt,
        ligand_paths=[str(ligand_file(root / "prepared"))],
        output_dir=str(output_dir),
        center=(1.0, 2.0, 3.0), box_size=(20.0, 20.0, 20.0),
    )


def _progress(output_dir):
    [snapshot] = sorted(output_dir.glob("docking_progress*.json"))
    return json.loads(snapshot.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# EC6: a stale pose file
# ---------------------------------------------------------------------------

def test_a_stale_pose_file_is_not_reported_as_this_runs_poses(tmp_path):
    """EC6: "A dock into an `output_dir` that already holds `<id>_out.pdbqt` from an earlier
    run, in which Moldina writes no new file, reports that ligand as failed, not with the old
    poses."""
    from common.tool_errors import MCPToolError

    root = tmp_path / "runner"
    out = root / "docking_results"
    stale = pose_file(out, "LIG", STALE_AFFINITY)
    runner = harness.moldina_runner_writing_nothing(root, "")

    with pytest.raises(MCPToolError) as raised:
        _dock(runner, root, out)

    message = str(raised.value)
    assert message.startswith("Moldina execution failed for all ligands: LIG: "), message
    assert STALE_AFFINITY not in message, message
    assert _progress(out)["status"] == "failed"
    assert STALE_AFFINITY not in json.dumps(_progress(out))
    assert stale.exists() is False or STALE_AFFINITY not in stale.read_text(encoding="utf-8"), \
        "the earlier run's poses are still where the next reader would find them"


def test_the_same_run_without_a_stale_file_fails_the_same_way(tmp_path):
    """EC6: the stale file must make no difference at all — the failure is the one a run with
    an empty `output_dir` already reports."""
    from common.tool_errors import MCPToolError

    root = tmp_path / "runner"
    out = root / "docking_results"
    runner = harness.moldina_runner_writing_nothing(root, "")

    with pytest.raises(MCPToolError) as raised:
        _dock(runner, root, out)

    assert str(raised.value).startswith("Moldina execution failed for all ligands: LIG: ")


def test_a_run_that_does_write_poses_reports_its_own(tmp_path):
    """EC6: a real run into the same folder reports this run's affinities, not the old file's,
    and still succeeds (the fix must not refuse a second dock into a used folder)."""
    root = tmp_path / "runner"
    out = root / "docking_results"
    pose_file(out, "LIG", STALE_AFFINITY)
    runner = harness.moldina_runner_printing(root, MODE_TABLE)

    result = _dock(runner, root, out)

    assert result["status"] == "ok" and result["successful"] == 1
    assert result["results"][0]["best_affinity"] == -9.1
    assert STALE_AFFINITY not in (out / "LIG_out.pdbqt").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# EC7: a pose format that is never written
# ---------------------------------------------------------------------------

@pytest.fixture
def preparer(tmp_path):
    return harness.stubbed_ligand_preparer(tmp_path / "cache")


def _convert(preparer, tmp_path, formats):
    poses = pose_file(tmp_path / "docking", "LIG")
    out = tmp_path / "visualization"
    reply = preparer.convert_docked_poses(
        [{"ligand_id": "LIG", "output_path": str(poses),
          "modes": [{"mode": 1, "affinity": -9.1, "rmsd_lb": 0.0, "rmsd_ub": 0.0}]}],
        str(out), formats=formats,
    )
    return reply, out


def test_a_request_for_pdbqt_only_is_reported_and_writes_nothing(preparer, tmp_path):
    """EC7: "`convert_docked_poses` with `formats: ["pdbqt"]` reports in its reply that the
    format was not written. It does not silently write the other three." (Today it writes sdf,
    pdb and mol2 and says nothing.)"""
    reply, out = _convert(preparer, tmp_path, ["pdbqt"])

    assert [name for name in files_under(out) if "_poses." in name] == [], files_under(out)
    assert reply["status"] != "ok", reply
    assert any("pdbqt" in text for text in strings(reply)), reply


def test_the_three_formats_it_can_write_are_unaffected(preparer, tmp_path):
    """EC7: a request it can serve is served as before, so the report is about the format asked
    for and not about every call."""
    reply, out = _convert(preparer, tmp_path, ["sdf"])

    assert "LIG_poses.sdf" in files_under(out)
    assert reply["status"] == "ok", reply
    assert reply["converted"][0]["sdf_path"].endswith("LIG_poses.sdf")


def test_a_mixed_request_writes_what_it_can_and_names_what_it_cannot(preparer, tmp_path):
    """EC7: the two halves of one request are both reported — the sdf is written, the pdbqt is
    named."""
    reply, out = _convert(preparer, tmp_path, ["pdbqt", "sdf"])

    assert "LIG_poses.sdf" in files_under(out)
    assert any("pdbqt" in text for text in strings(reply)), reply


def test_an_unknown_format_is_named_too(preparer, tmp_path):
    """The stage's scope: "a pose format `convert_docked_poses` cannot write is reported, not
    silently replaced" — an unrecognised name is the same case as `pdbqt` (today both fall back
    to all three formats)."""
    reply, out = _convert(preparer, tmp_path, ["xyz"])

    assert [name for name in files_under(out) if "_poses." in name] == [], files_under(out)
    assert any("xyz" in text for text in strings(reply)), reply
