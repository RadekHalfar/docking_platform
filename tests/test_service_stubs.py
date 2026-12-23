"""The Moldina and ligand-preparer stand-ins the harness builds (`tests/service_stubs.py`)."""

from __future__ import annotations

from pathlib import Path

from tests import harness, service_stubs

TABLE = (
    "mode |   affinity | dist from best mode\n"
    "     | (kcal/mol) | rmsd l.b.| rmsd u.b.\n"
    "-----+------------+----------+----------\n"
    "   1         -4.9      0.000      0.000\n"
    "   2         -4.8     16.704     18.577\n"
    "   3         -4.1      2.000      3.000\n"
)


def _dock(runner, tmp_path):
    ligand = tmp_path / "ligands" / "LIG.pdbqt"
    ligand.parent.mkdir(parents=True)
    ligand.write_text("ROOT\nENDROOT\nTORSDOF 0\n", encoding="utf-8")
    output_dir = tmp_path / "docking_results"
    return runner.run_moldina_docking(receptor_path=str(tmp_path / "receptor.pdbqt"),
                                      ligand_paths=[str(ligand)], output_dir=str(output_dir),
                                      center=(0.0, 0.0, 0.0), box_size=(20.0, 20.0, 20.0)), output_dir


def test_the_printing_runner_prints_the_given_output_and_writes_that_many_poses(tmp_path):
    runner = harness.moldina_runner_printing(tmp_path / "runner", TABLE, stderr="careful\n", poses=3)

    result, output_dir = _dock(runner, tmp_path)

    [entry] = result["results"]
    assert [mode["affinity"] for mode in entry["modes"]] == [-4.9, -4.8, -4.1]
    poses = Path(entry["output_path"]).read_text(encoding="utf-8")
    assert poses.count("MODEL ") == 3 and poses.count("ENDMDL") == 3
    assert poses.count("REMARK VINA RESULT:") == 3 and "TORSDOF 0" in poses
    log = (output_dir / "LIG_moldina_output.log").read_text(encoding="utf-8")
    assert log == "=== STDOUT ===\n" + TABLE + "\n\n=== STDERR ===\ncareful\n"


def test_the_default_stub_runner_still_prints_the_two_mode_table(tmp_path):
    runner = service_stubs.stub_moldina_runner(str(tmp_path / "runner"))

    result, _ = _dock(runner, tmp_path)

    [entry] = result["results"]
    assert entry["num_modes_found"] == 2
    assert Path(entry["output_path"]).read_text(encoding="utf-8").count("MODEL ") == 2


def test_the_stub_preparer_records_the_modes_its_pose_step_is_handed(tmp_path):
    preparer = harness.stubbed_ligand_preparer(tmp_path / "preparer")
    pose_file = tmp_path / "LIG_out.pdbqt"
    pose_file.write_text("MODEL 1\nENDMDL\n", encoding="utf-8")
    modes = [{"mode": 1, "affinity": -4.9, "rmsd_lb": 0.0, "rmsd_ub": 0.0}]
    entry = {"ligand_id": "LIG", "output_path": str(pose_file), "modes": modes}

    assert preparer.tagged_modes == []
    converted = preparer.convert_docked_poses([entry], str(tmp_path / "visualization"))

    assert converted["errors"] == []
    assert preparer.tagged_modes == [modes]


def test_the_stub_runner_can_co_dock(tmp_path):
    """The real runner reads its settings to bound a co-dock, so a stub without them answers
    an `AttributeError` instead of docking the assembly."""
    runner = service_stubs.stub_moldina_runner(str(tmp_path / "runner"))
    ligands = tmp_path / "ligands"
    ligands.mkdir()
    paths = []
    for name in ("LIG", "COF"):
        path = ligands / f"{name}.pdbqt"
        path.write_text("ROOT\nENDROOT\nTORSDOF 0\n", encoding="utf-8")
        paths.append(str(path))

    result = runner.run_moldina_docking(
        receptor_path=str(tmp_path / "receptor.pdbqt"), ligand_paths=paths,
        output_dir=str(tmp_path / "docking_results"), center=(0.0, 0.0, 0.0),
        box_size=(20.0, 20.0, 20.0), co_dock=True,
    )

    assert result["co_dock"] is True
    assert result["total"] == 1, result
