"""Local input files must lie inside the allowed roots (common.file_utils)."""

from __future__ import annotations

import os

import pytest

from common.file_utils import InputOutsideRootsError, refuse_files_outside_roots


def test_files_inside_a_root_pass(tmp_path):
    root = tmp_path / "out"
    (root / "uploads").mkdir(parents=True)
    inside = root / "uploads" / "rec.pdb"
    inside.write_text("x")

    assert refuse_files_outside_roots([str(inside)], [root]) is None


@pytest.mark.parametrize("spelling", ["plain", "dotdot"])
def test_a_file_outside_every_root_is_refused_naming_it(tmp_path, spelling):
    root = tmp_path / "out"
    root.mkdir()
    (tmp_path / "elsewhere").mkdir()
    outside = tmp_path / "elsewhere" / "secret.pdb"
    outside.write_text("x")
    path = str(outside) if spelling == "plain" else os.path.join(str(root), "..", "elsewhere", "secret.pdb")

    with pytest.raises(InputOutsideRootsError, match="secret.pdb") as raised:
        refuse_files_outside_roots([str(root / "ok.pdb"), path], [root, tmp_path / "other"])

    assert "DOCKING_LIGAND_FOLDER_ROOTS" in str(raised.value)


def test_no_roots_refuses_everything(tmp_path):
    with pytest.raises(InputOutsideRootsError):
        refuse_files_outside_roots([str(tmp_path / "a.pdb")], [])
