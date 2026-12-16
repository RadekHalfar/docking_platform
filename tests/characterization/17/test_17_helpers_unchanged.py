"""Stage 17, EC10: what `common.path_utils`, `common.utils` and `common.file_utils` do today,
outside the defects the stage names (`from_container_path` for paths outside its root, the lossy
`sanitize_filename`, non-ASCII PDB ids, the unbounded `ligand_folder`). Green before and after the
stage.

`file_utils` is pinned through the orchestrator (`harness.orchestrator` on `harness.fake_tools`):
`scan_ligand_folder`'s signature changes in the stage, the Workflow's use of it does not.

    python3 -m pytest tests/characterization/17 -p no:cacheprovider
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import sys
from pathlib import Path, PurePosixPath

import pytest

from common.path_utils import from_container_path, normalize_path_for_docker, to_container_path
from common.utils import (
    compute_file_checksum,
    ensure_directory,
    ensure_shared_directory,
    generate_job_id,
    sanitize_filename,
    validate_pdb_id,
    whole_number,
)
from tests import harness

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "acceptance" / "13"))

from stage13_support import world_handlers  # noqa: E402

pytestmark = pytest.mark.acceptance

# ---------------------------------------------------------------------------
# path_utils
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("given, expected", [
    ("C:\\Users\\a\\job\\x.pdb", "C:/Users/a/job/x.pdb"),
    ("/app/orchestrator_output/job/x.pdb", "/app/orchestrator_output/job/x.pdb"),
    ("job\\sub/x.pdb", "job/sub/x.pdb"),
])
def test_normalize_path_for_docker_turns_backslashes_into_slashes(given, expected):
    assert normalize_path_for_docker(given) == expected


def test_normalize_path_for_docker_takes_a_path_object():
    assert normalize_path_for_docker(PurePosixPath("/a/b")) == "/a/b"


def test_to_container_path_maps_a_path_under_the_workspace_onto_the_container_root(tmp_path):
    inside = tmp_path / "orchestrator_output" / "job_x" / "in.sdf"

    assert to_container_path(str(inside), tmp_path) == "/app/orchestrator_output/job_x/in.sdf"
    assert to_container_path(str(inside), tmp_path, "/workspace") == "/workspace/orchestrator_output/job_x/in.sdf"


def test_to_container_path_keeps_a_path_outside_the_workspace_as_its_resolved_posix_form(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "elsewhere" / "in.sdf"

    assert to_container_path(str(outside), workspace) == outside.resolve().as_posix()


@pytest.mark.parametrize("given", [
    "/app/orchestrator_output/job_x/docking/ATP_out.pdbqt",
    "\\app\\orchestrator_output\\job_x\\docking\\ATP_out.pdbqt",
])
def test_from_container_path_maps_a_path_under_its_root_onto_the_local_root(tmp_path, given):
    assert from_container_path(given, tmp_path) == tmp_path / "job_x" / "docking" / "ATP_out.pdbqt"


def test_from_container_path_honours_a_custom_container_root(tmp_path):
    mapped = from_container_path("/workspace/orchestrator_output/job_x/a.pdb", tmp_path,
                                 container_root="/workspace/orchestrator_output")

    assert mapped == tmp_path / "job_x" / "a.pdb"


# ---------------------------------------------------------------------------
# utils
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["ATP", "MK1", "lig_a-1.2.sdf", "complex_2xATP", "x.y.z", "A1I98", "receptor.pdbqt"])
def test_sanitize_filename_keeps_a_name_made_of_letters_digits_dot_dash_and_underscore(name):
    assert sanitize_filename(name) == name


@pytest.mark.parametrize("pdb_id", ["1HSG", "1hsg", "6LU7", "abcd", "1234"])
def test_validate_pdb_id_accepts_four_ascii_alphanumerics(pdb_id):
    assert validate_pdb_id(pdb_id) is True


@pytest.mark.parametrize("pdb_id", ["", "1HS", "1HSGX", "1HS-", "1H G", "1HS_", None, 1234])
def test_validate_pdb_id_rejects_other_lengths_punctuation_and_non_strings(pdb_id):
    assert validate_pdb_id(pdb_id) is False


@pytest.mark.parametrize("value, expected", [
    (4, 4), ("4", 4), ("4.0", 4), (4.7, 4), (1, 1),
    (0, None), (-3, None), ("all", None), ("", None), (None, None), (True, None), (False, None),
])
def test_whole_number_reads_a_whole_number_of_at_least_one(value, expected):
    assert whole_number(value) == expected


def test_ensure_directory_creates_the_nested_folder_and_returns_it(tmp_path):
    made = ensure_directory(str(tmp_path / "a" / "b"))

    assert made == tmp_path / "a" / "b" and made.is_dir()
    assert ensure_directory(str(tmp_path / "a" / "b")) == made


def test_ensure_shared_directory_creates_the_folder_writable_by_everyone(tmp_path):
    made = ensure_shared_directory(tmp_path / "shared" / "deeper")

    assert Path(made) == tmp_path / "shared" / "deeper" and Path(made).is_dir()
    if os.name == "posix":
        assert stat.S_IMODE(os.stat(made).st_mode) == 0o777


@pytest.mark.parametrize("algorithm", ["md5", "sha256"])
def test_compute_file_checksum_is_the_hex_digest_of_the_file(tmp_path, algorithm):
    path = tmp_path / "f.bin"
    path.write_bytes(b"docking\n" * 1000)

    assert compute_file_checksum(str(path), algorithm) == hashlib.new(algorithm, b"docking\n" * 1000).hexdigest()


def test_compute_file_checksum_defaults_to_md5(tmp_path):
    path = tmp_path / "f.bin"
    path.write_bytes(b"abc")

    assert compute_file_checksum(str(path)) == "900150983cd24fb0d6963f7d28e17f72"


def test_generate_job_id_is_job_date_time_and_six_hex_digits():
    ids = {generate_job_id() for _ in range(20)}

    assert all(re.fullmatch(r"job_\d{8}_\d{6}_[0-9a-f]{6}", one) for one in ids), ids
    assert len(ids) > 1


# ---------------------------------------------------------------------------
# file_utils, through the Workflow's ligand folder
# ---------------------------------------------------------------------------

SDF = (REPO / "tests" / "fixtures" / "benzene.sdf").read_text(encoding="utf-8")
BOX = {"center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}


def _run(base: Path, folder: Path):
    calls = []
    handlers = world_handlers()

    def recorded(name, run):
        def handler(arguments):
            calls.append((name, dict(arguments)))
            return run(arguments)
        return handler

    tools = harness.fake_tools({name: recorded(name, run) for name, run in handlers.items()})
    built = harness.orchestrator(base, tools, on_message=lambda _m: None)
    results = built.execute_workflow({"services": ["get_input_files", "prepare_ligands"],
                                      "parameters": {"protein_id": "1HSG", "ligand_folder": str(folder), **BOX}})
    prepared = [arguments["ligand_paths"] for name, arguments in calls if name == "prepare_ligands"]
    return results, prepared


@pytest.fixture
def base(tmp_path):
    path = tmp_path / "orchestrator_output"
    path.mkdir()
    return path


def test_the_ligand_folder_yields_every_ligand_file_recursively_sorted_by_path_ignoring_others(base):
    folder = base / "ligs_c17"
    (folder / "sub").mkdir(parents=True)
    for name in ("b.sdf", "a.MOL2", "c.pdbqt", "sub/d.Mol", "sub/e.SDF"):
        (folder / name).write_text(SDF, encoding="utf-8")
    for name in ("notes.txt", "f.pdb", "g.sdf.bak", "sub/h.xyz"):
        (folder / name).write_text("x\n", encoding="utf-8")

    results, prepared = _run(base, folder)

    assert results["status"] == "completed", results["errors"]
    assert len(prepared) == 1
    assert [PurePosixPath(normalize_path_for_docker(p)).name for p in prepared[0]] == [
        "a.MOL2", "b.sdf", "c.pdbqt", "d.Mol", "e.SDF"]


def test_a_ligand_folder_with_no_ligand_files_fails_the_run_naming_it(base):
    folder = base / "empty_c17"
    folder.mkdir()
    (folder / "readme.txt").write_text("x\n", encoding="utf-8")

    results, prepared = _run(base, folder)

    assert results["status"] == "failed"
    assert prepared == []
    assert any(f"No ligand files found in {folder}" in str(error) for error in results["errors"]), results["errors"]
