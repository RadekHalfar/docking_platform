"""Stage 17, EC4: `from_container_path` maps a path under `container_root`, returns one already
under `local_root` as it is, and gives `None` for any other path (a `..` escape from either root
included); every caller handles `None`; the results viewer (`pose_records`,
`pose_download_paths`, `read_results_data`) neither reads nor offers a file that a result JSON
names outside the result's own Job folder, `<output base>/<result["job_id"]>`, and a result
without `job_id` offers no file.

Host tier, files only (the viewer's functions are `ui.core.results_view`'s, which import no GUI
framework). `read_results_data` is also given the id.

    python3 -m pytest tests/acceptance/17/test_stage17_path_mapping.py -p no:cacheprovider
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from stage17_support import REPO

pytestmark = pytest.mark.acceptance

ROOT = "/app/orchestrator_output"
JOB = "job_20261216_000001_s17aaa"
OTHER = "job_20261216_000002_s17bbb"


def _map(path, local_root, **kwargs):
    from common.path_utils import from_container_path

    return from_container_path(path, local_root, **kwargs)


# ---------------------------------------------------------------------------
# from_container_path
# ---------------------------------------------------------------------------

def test_a_path_under_the_container_root_maps_onto_the_local_root(tmp_path):
    result = _map(f"{ROOT}/{JOB}/visualization/ATP.sdf", tmp_path)

    assert result == tmp_path / JOB / "visualization" / "ATP.sdf"


@pytest.mark.parametrize("path", [
    f"{ROOT}/../etc/passwd",
    f"{ROOT}/{JOB}/../../etc/passwd",
    f"{ROOT}/{JOB}/../../../../etc/passwd",
    f"{ROOT}/..",
])
def test_a_path_that_climbs_out_of_the_root_is_none(tmp_path, path):
    """EC4: "returns `None` for a path that, with `..` collapsed, is outside `container_root`"."""
    assert _map(path, tmp_path) is None


@pytest.mark.parametrize("path", [
    "/etc/passwd", "/app/demo_output/job_x/a.sdf", "/app/orchestrator_output_evil/job_x/a.sdf", "/app",
])
def test_a_path_outside_the_root_altogether_is_none(tmp_path, path):
    """EC4: "… and for a path outside `container_root` altogether" (a sibling that shares the
    root's name as a prefix included)."""
    assert _map(path, tmp_path) is None


def test_a_climb_that_stays_inside_the_root_still_maps(tmp_path):
    """`..` is collapsed, not refused as such: a path that stays under the root maps."""
    result = _map(f"{ROOT}/{JOB}/../{OTHER}/a.sdf", tmp_path)

    assert result is not None
    assert Path(result).resolve() == (tmp_path / OTHER / "a.sdf").resolve()


def test_a_path_already_under_the_local_root_is_returned_as_it_is(tmp_path):
    """EC4: "returns a path already under `local_root` as it is (a front end running where the
    results hold local paths)"."""
    local = tmp_path / JOB / "visualization" / "ATP.sdf"

    result = _map(str(local), tmp_path)

    assert result is not None
    assert Path(result).resolve() == local.resolve()


@pytest.mark.parametrize("climb", [f"{JOB}/../../secret.pdb", "../secret.pdb", f"{JOB}/../.."])
def test_a_local_path_that_climbs_out_of_the_local_root_is_none(tmp_path, climb):
    """EC4: "including a `..` escape from either root"."""
    base = tmp_path / "orchestrator_output"
    base.mkdir()
    (tmp_path / "secret.pdb").write_text("secret\n", encoding="utf-8")

    assert _map(f"{base.as_posix()}/{climb}", base) is None


def test_another_container_root_is_honoured(tmp_path):
    assert _map("/app/demo_output/job_x/a.sdf", tmp_path, container_root="/app/demo_output") == tmp_path / "job_x" / "a.sdf"
    assert _map("/app/orchestrator_output/job_x/a.sdf", tmp_path, container_root="/app/demo_output") is None


# ---------------------------------------------------------------------------
# The results viewer
# ---------------------------------------------------------------------------

SDF = "pose\n  mol\n\n  0  0  0  0  0  0            999 V2000\nM  END\n$$$$\n"


def _write(path: Path, text: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return str(path)


@pytest.fixture
def world(tmp_path):
    """`output_base` with this result's Job and another Job, each holding real files, and secret
    files beside `output_base`: ``(output_base, temp folder)``."""
    base = tmp_path / "orchestrator_output"
    for job in (JOB, OTHER):
        for name in ("ATP", "EVIL"):
            _write(base / job / "visualization" / f"{name}.sdf", SDF.replace("pose", f"{job}-{name}"))
            for fmt in ("pdb", "mol2"):
                _write(base / job / "visualization" / f"{name}.{fmt}", f"{job}-{name}\n")
            _write(base / job / "docking_results" / f"{name}_out.pdbqt", f"MODEL 1\nREMARK {job}-{name}\nENDMDL\n")
        _write(base / job / "visualization" / "receptor.pdb", f"ATOM {job}-receptor\n")
    _write(tmp_path / "secret.sdf", SDF.replace("pose", "secret"))
    _write(tmp_path / "secret.pdb", "secret\n")
    return base, tmp_path


def _elsewhere(where: str, tmp: Path) -> dict:
    """The EVIL ligand's files (and a receptor) as a result names them, each an existing file
    outside the result's own Job folder."""
    if where in ("another-job", "climbing-to-another-job"):
        job = f"{ROOT}/{OTHER}" if where == "another-job" else f"{ROOT}/{JOB}/../{OTHER}"
        return {"sdf": f"{job}/visualization/EVIL.sdf", "pdb": f"{job}/visualization/EVIL.pdb",
                "mol2": f"{job}/visualization/EVIL.mol2", "pdbqt": f"{job}/docking_results/EVIL_out.pdbqt",
                "receptor": f"{job}/visualization/receptor.pdb"}
    prefix = f"{ROOT}/.." if where == "climbing-out-of-the-root" else tmp.as_posix()
    return {"sdf": f"{prefix}/secret.sdf", "pdb": f"{prefix}/secret.pdb", "mol2": f"{prefix}/secret.pdb",
            "pdbqt": f"{prefix}/secret.pdb", "receptor": f"{prefix}/secret.pdb"}


def _result(where: str, tmp: Path, *, receptor_elsewhere: bool) -> dict:
    """A result whose ATP files are its own and whose EVIL files lie *where*."""
    own = f"{ROOT}/{JOB}"
    theirs = _elsewhere(where, tmp)
    receptor = theirs["receptor"] if receptor_elsewhere else f"{own}/visualization/receptor.pdb"
    return {
        "job_id": JOB, "status": "completed",
        "results": {
            "dock": {"results": [
                {"ligand_id": "ATP", "best_affinity": -8.0, "modes": [{"affinity": -8.0}],
                 "output_path": f"{own}/docking_results/ATP_out.pdbqt"},
                {"ligand_id": "EVIL", "best_affinity": -9.9, "modes": [{"affinity": -9.9}],
                 "output_path": theirs["pdbqt"]},
            ]},
            "visualize": {"receptor_pdb": receptor, "converted": [
                {"ligand_id": "ATP", "sdf_path": f"{own}/visualization/ATP.sdf",
                 "pdb_path": f"{own}/visualization/ATP.pdb", "mol2_path": f"{own}/visualization/ATP.mol2"},
                {"ligand_id": "EVIL", "sdf_path": theirs["sdf"], "pdb_path": theirs["pdb"],
                 "mol2_path": theirs["mol2"]},
            ]},
        },
    }


WHERE = ["another-job", "climbing-to-another-job", "climbing-out-of-the-root", "a-local-path-outside"]


@pytest.mark.parametrize("where", WHERE)
def test_pose_records_read_only_the_jobs_own_files(world, where):
    """EC4: the viewer "does not read … a file that a result JSON names outside the result's
    own Job folder"; the Job's own file is still read."""
    from ui.core.results_view import pose_records

    base, tmp = world
    records = pose_records(_result(where, tmp, receptor_elsewhere=False), base)

    assert list(records) == ["ATP"], records
    assert f"{JOB}-ATP" in records["ATP"][0]


@pytest.mark.parametrize("fmt", ["pdbqt", "pdb", "sdf", "mol2"])
@pytest.mark.parametrize("where", WHERE)
def test_pose_downloads_offer_only_the_jobs_own_files(world, where, fmt):
    """EC4: the viewer does not "offer" such a file for download, in any format."""
    from ui.core.results_view import pose_download_paths

    base, tmp = world
    offered = pose_download_paths(_result(where, tmp, receptor_elsewhere=False), base, fmt)

    assert [ligand for ligand, _ in offered] == ["ATP"], offered
    job_dir = (base / JOB).resolve()
    assert all(job_dir in Path(path).resolve().parents for _, path in offered), offered


@pytest.mark.parametrize("where", WHERE)
def test_read_results_data_keeps_to_the_jobs_own_folder(world, where):
    """EC4 through the Results tab's one read: the receptor, the poses and every download list."""
    from ui.core.results_view import read_results_data

    base, tmp = world
    data = read_results_data(base, JOB, _result(where, tmp, receptor_elsewhere=True))

    assert data.receptor_pdb is None or OTHER not in data.receptor_pdb and "secret" not in data.receptor_pdb
    assert list(data.pose_records) == ["ATP"], data.pose_records
    job_dir = (base / JOB).resolve()
    for fmt, offered in data.pose_downloads.items():
        assert [ligand for ligand, _ in offered] == ["ATP"], (fmt, offered)
        assert all(job_dir in Path(path).resolve().parents for _, path in offered), (fmt, offered)
    assert all(job_dir in Path(path).resolve().parents for path in data.other_files), data.other_files


def test_read_results_data_still_reads_the_jobs_own_receptor(world):
    from ui.core.results_view import read_results_data

    base, tmp = world
    data = read_results_data(base, JOB, _result("another-job", tmp, receptor_elsewhere=False))

    assert data.receptor_pdb == f"ATOM {JOB}-receptor\n"


def test_the_jobs_own_files_named_by_local_paths_are_still_offered(world):
    """EC4: a result holding local paths (a front end that writes them) under the Job folder is
    still read: `from_container_path` returns them as they are."""
    from ui.core.results_view import pose_download_paths, pose_records

    base, tmp = world
    result = _result("another-job", tmp, receptor_elsewhere=False)
    for step, key in (("dock", "results"), ("visualize", "converted")):
        result["results"][step][key] = [e for e in result["results"][step][key] if e["ligand_id"] == "ATP"]
    own_local = (base / JOB).as_posix()
    entry = result["results"]["visualize"]["converted"][0]
    entry["sdf_path"] = f"{own_local}/visualization/ATP.sdf"
    result["results"]["dock"]["results"][0]["output_path"] = f"{own_local}/docking_results/ATP_out.pdbqt"

    assert list(pose_records(result, base)) == ["ATP"]
    assert [ligand for ligand, _ in pose_download_paths(result, base, "sdf")] == ["ATP"]


@pytest.mark.parametrize("fmt", ["pdbqt", "sdf"])
def test_a_result_without_job_id_offers_no_file(world, fmt):
    """EC4: "a result without `job_id` offers no file"."""
    from ui.core.results_view import pose_download_paths, pose_records

    base, tmp = world
    result = _result("another-job", tmp, receptor_elsewhere=False)
    del result["job_id"]

    assert not pose_records(result, base)
    assert list(pose_download_paths(result, base, fmt)) == []


# ---------------------------------------------------------------------------
# Every caller handles None
# ---------------------------------------------------------------------------

def test_the_gui_finds_no_receptor_outside_the_output_base(tmp_path):
    """EC4: "every caller handles `None`" — the GUI's geometry command (`find_receptor_pdb`) for
    a receptor path outside the shared volume, an existing file included."""
    from ui.core.box_picker import find_receptor_pdb
    from ui.core.state import GuiSession
    from ui.worker_cap import WorkerCap

    secret = tmp_path / "secret.pdb"
    secret.write_text("ATOM\n", encoding="utf-8")
    base = tmp_path / "orchestrator_output"
    base.mkdir()
    for raw in (f"{ROOT}/../secret.pdb", str(secret), "/etc/passwd"):
        state = GuiSession(worker_cap=WorkerCap(4, "compose"))
        state.box_picker_receptor_pdb = raw

        assert find_receptor_pdb(state, base) is None, raw


def test_the_cli_geometry_command_ignores_a_receptor_outside_the_output_base(tmp_path, monkeypatch, capsys):
    """EC4: the CLI's geometry command (`set up box center as protein center`) for a prepared
    receptor whose path climbs out of the shared volume: no change, no exception."""
    sys.path.insert(0, str(REPO / "tests" / "characterization" / "9"))
    from session_driver import CliDriver

    cli = CliDriver(tmp_path / "cli", monkeypatch)
    cli.start()
    secret = tmp_path / "secret.pdb"
    secret.write_text(
        "ATOM      1  CA  ALA A   1      50.000  50.000  50.000  1.00  0.00           C\n", encoding="utf-8")
    entry = cli.session.last_results["results"]["prepare_protein"]["prepared_proteins"][0]
    entry["pdb_path"] = f"{ROOT}/../secret.pdb"
    before = cli.sm.load_latest_parameters()["center"]

    cli.dispatch({"intent": "set_protein_geometry", "name": "center"}, "set up box center as protein center")

    assert cli.sm.load_latest_parameters()["center"] == before
    assert "center" not in cli.pending
