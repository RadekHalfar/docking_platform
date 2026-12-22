"""Stage 6b, local inputs confined to the allowed roots (added 2026-12-22, `/amend-acceptance 6b`,
owner decision R9-1 (b)).

A local `protein_file` or `ligand_files` entry is accepted only when it resolves (symbolic links
followed, `..` collapsed) inside the roots a Ligand folder may lie in: the orchestrator's
`ligand_folder_roots` — the output base (which holds the upload folder `<output base>/uploads`),
then each folder `DOCKING_LIGAND_FOLDER_ROOTS` names (`common.config.load_ligand_folder_roots`),
and, for the CLI, its working directory. A file outside them is refused at `get_input_files`
before anything is fetched or copied: the run fails naming the file, no Tool is called, no Step
is checkpointed, and the file's bytes land nowhere in the Job folder.

`execute_workflow` is the one route every Workflow takes to a copy (the GUI and CLI after the
parser, and a Redock, which skips the parser), so the checks run there.

Hermetic: `execute_workflow` against the fake tool services of `stage6b_support`.

    python3 -m pytest tests/acceptance/6b/test_stage6b_input_roots.py -p no:cacheprovider
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from stage6b_support import BOX, job_dir, read, run_workflow, uploads

pytestmark = pytest.mark.acceptance

#: Bytes that must never reach the Job folder from a refused file.
MARKER = "OUTSIDE-THE-ROOTS-7f3c"


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _outside_file(tmp_path: Path, name: str, how: str) -> str:
    """A structure file outside the output base, given as a path in one of three spellings."""
    target = _write(tmp_path / "elsewhere" / name, f"{MARKER} {name}\n")
    if how == "plain":
        return str(target)
    if how == "dotdot":
        # Starts with the output base as text; resolves outside it.
        return os.path.join(str(tmp_path / "out" / "uploads"), "..", "..", "elsewhere", name)
    if how == "symlink":
        link = uploads(tmp_path) / "linked" / name
        link.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"cannot create a symbolic link here: {exc}")
        return str(link)
    raise AssertionError(how)


def _assert_refused_before_any_copy(results, fake, state_manager, tmp_path, name):
    assert results["status"] == "failed", results
    assert any(name in e for e in results["errors"]), results["errors"]
    assert fake.tools_called() == [], fake.tools_called()
    assert state_manager.checkpointed_steps == [], state_manager.checkpointed_steps
    assert "get_input_files" not in results["services_executed"]
    job = job_dir(tmp_path)
    local = job / "local"
    copied = [p for p in local.rglob("*") if p.is_file()] if local.exists() else []
    assert copied == [], copied
    leaked = []
    if job.exists():
        for path in job.rglob("*"):
            if path.is_file() and MARKER.encode() in path.read_bytes():
                leaked.append(path)
    assert leaked == [], leaked


SPELLINGS = ["plain", "dotdot", "symlink"]


@pytest.mark.parametrize("how", SPELLINGS)
def test_a_local_protein_file_outside_the_allowed_roots_is_refused_before_anything_is_copied(tmp_path, how):
    """R9-1 (b): a `protein_file` outside the output base, the upload folder and
    `DOCKING_LIGAND_FOLDER_ROOTS` is refused at `get_input_files`, before any download or copy,
    and its bytes reach no file in the Job folder (also when the path only looks inside: `..`,
    or a symbolic link under the upload folder pointing out)."""
    protein = _outside_file(tmp_path, "secret.pdb", how)
    params = {"protein_file": protein, "ligand_ids": ["ATP"], **BOX}

    results, fake, _, state_manager = run_workflow(tmp_path, params)

    _assert_refused_before_any_copy(results, fake, state_manager, tmp_path, "secret.pdb")


@pytest.mark.parametrize("how", SPELLINGS)
def test_a_local_ligand_file_outside_the_allowed_roots_is_refused_before_anything_is_copied(tmp_path, how):
    """R9-1 (b): one `ligand_files` entry outside the roots refuses the whole input before any
    copy — the allowed ligand and the protein listed beside it are not copied either."""
    protein = _write(uploads(tmp_path) / "rec.pdb", "PROTEIN ATOMS\n")
    allowed = _write(uploads(tmp_path) / "HEM.sdf", "LOCAL HEM\n")
    outside = _outside_file(tmp_path, "secret.sdf", how)
    params = {"protein_file": str(protein), "ligand_files": [str(allowed), outside], **BOX}

    results, fake, _, state_manager = run_workflow(tmp_path, params)

    _assert_refused_before_any_copy(results, fake, state_manager, tmp_path, "secret.sdf")


def test_local_files_in_the_upload_folder_are_accepted(tmp_path):
    """R9-1 (b): the output base, and so the upload folder under it, is an allowed root with no
    configuration; its files reach preparation with their own content."""
    protein = _write(uploads(tmp_path) / "rec.pdb", "PROTEIN ATOMS\n")
    ligand = _write(uploads(tmp_path) / "HEM.sdf", "LOCAL HEM\n")
    params = {"protein_file": str(protein), "ligand_files": [str(ligand)], **BOX}

    results, fake, _, _ = run_workflow(tmp_path, params)

    assert results["status"] == "completed", results["errors"]
    assert [read(p).strip() for p in fake.call("prepare_ligands")["arguments"]["ligand_paths"]] == ["LOCAL HEM"]
    assert [read(p).strip() for p in fake.call("prepare_proteins")["arguments"]["protein_paths"]] == ["PROTEIN ATOMS"]


def test_local_files_under_a_folder_named_in_docking_ligand_folder_roots_are_accepted(tmp_path):
    """R9-1 (b): a folder `DOCKING_LIGAND_FOLDER_ROOTS` names is an allowed root for local files
    too, as for a Ligand folder: the orchestrator built with the roots
    `common.config.load_ligand_folder_roots` reads from that variable docks a protein and a
    ligand from it (here a ligand named `ATP.pdb`, as EC2's real-data run uses)."""
    from common.config import load_ligand_folder_roots

    shared = tmp_path / "shared_inputs"
    protein = _write(shared / "proteins" / "rec.pdb", "PROTEIN ATOMS\n")
    ligand = _write(shared / "ligands" / "ATP.pdb", "LIGAND ATOMS\n")
    roots = load_ligand_folder_roots(tmp_path / "out", {"DOCKING_LIGAND_FOLDER_ROOTS": str(shared)})
    params = {"protein_file": str(protein), "ligand_files": [str(ligand)], **BOX}

    results, fake, _, _ = run_workflow(tmp_path, params, orchestrator_kwargs={"ligand_folder_roots": roots})

    assert results["status"] == "completed", results["errors"]
    (docked_ligand,) = fake.call("run_docking")["inputs"].values()
    assert "FROM LIGAND ATOMS" in docked_ligand, docked_ligand
    assert "FROM PROTEIN ATOMS" in fake.call("run_docking")["receptor"]


def test_a_local_file_outside_a_configured_root_is_still_refused(tmp_path):
    """R9-1 (b): naming one extra root does not open the others — a file beside it, outside
    every root, is refused before any copy."""
    from common.config import load_ligand_folder_roots

    shared = tmp_path / "shared_inputs"
    shared.mkdir()
    roots = load_ligand_folder_roots(tmp_path / "out", {"DOCKING_LIGAND_FOLDER_ROOTS": str(shared)})
    protein = _outside_file(tmp_path, "secret.pdb", "plain")
    params = {"protein_file": protein, "ligand_ids": ["ATP"], **BOX}

    results, fake, _, state_manager = run_workflow(
        tmp_path, params, orchestrator_kwargs={"ligand_folder_roots": roots}
    )

    _assert_refused_before_any_copy(results, fake, state_manager, tmp_path, "secret.pdb")
