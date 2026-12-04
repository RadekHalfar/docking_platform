"""Exit criteria "Corrupt manifest", "Unreadable manifest", "Missing manifest" and "Corrupt
checkpoint": `WorkflowStateManager` refuses instead of overwriting Revision history.

Every refusal is checked against a snapshot of the whole Job folder: the manifest and every file
in `checkpoints/` byte-identical, nothing else appeared or changed.

    python3 -m pytest tests/acceptance/6/test_stage6_manifest_refusal.py -p no:cacheprovider
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from stage6_support import (
    CORRUPT_MANIFESTS,
    MANIFEST,
    PARAMS_A,
    deny_open,
    diff_snapshots,
    make_job,
    snapshot,
)

pytestmark = pytest.mark.acceptance

JOB_ID = "job_20261204_000001_abcdef"

#: The three writers that must refuse on an instance built before the corruption.
WRITERS = {
    "save_parameters_checkpoint": lambda sm: sm.save_parameters_checkpoint(dict(PARAMS_A), source="after"),
    "save_execution_state_checkpoint": lambda sm: sm.save_execution_state_checkpoint({"x": 1}, step="after"),
    "restore_revision": lambda sm: sm.restore_revision(1),
}


def _wsm(job_dir: Path):
    from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager

    return WorkflowStateManager(job_dir)


def _corrupt_json_error():
    from common.file_io import CorruptJsonError

    return CorruptJsonError


def _unreadable_json_error():
    from common.file_io import UnreadableJsonError

    return UnreadableJsonError


def _assert_names_manifest(err, job_dir: Path) -> None:
    assert Path(err.path) == job_dir / MANIFEST, err.path
    assert MANIFEST in str(err), str(err)


def _assert_unchanged(job_dir: Path, before) -> None:
    changes = diff_snapshots(before, snapshot(job_dir))
    assert not changes, f"the refused call touched the Job folder: {changes}"


# ---------------------------------------------------------------------------
# Corrupt manifest
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("case", sorted(CORRUPT_MANIFESTS))
def test_constructing_on_a_corrupt_manifest_raises_and_writes_nothing(tmp_path, case):
    """EC "Corrupt manifest": "constructing a `WorkflowStateManager` on the folder raises
    `CorruptJsonError` naming the manifest path" for each of the five corruptions."""
    job_dir = tmp_path / JOB_ID
    make_job(job_dir)
    (job_dir / MANIFEST).write_bytes(CORRUPT_MANIFESTS[case])
    before = snapshot(job_dir)

    with pytest.raises(_corrupt_json_error()) as caught:
        _wsm(job_dir)

    _assert_names_manifest(caught.value, job_dir)
    _assert_unchanged(job_dir, before)


@pytest.mark.parametrize("writer", sorted(WRITERS))
@pytest.mark.parametrize("case", sorted(CORRUPT_MANIFESTS))
def test_an_instance_built_before_the_corruption_refuses_to_write(tmp_path, case, writer):
    """EC "Corrupt manifest": "on an instance built before the corruption,
    `save_parameters_checkpoint`, `save_execution_state_checkpoint` and `restore_revision`
    raise it too", and the Job folder is unchanged afterwards."""
    job_dir = tmp_path / JOB_ID
    sm = make_job(job_dir)
    (job_dir / MANIFEST).write_bytes(CORRUPT_MANIFESTS[case])
    before = snapshot(job_dir)

    with pytest.raises(_corrupt_json_error()) as caught:
        WRITERS[writer](sm)

    _assert_names_manifest(caught.value, job_dir)
    _assert_unchanged(job_dir, before)


def test_a_boolean_current_revision_is_corrupt(tmp_path):
    """Edge case from the design: `current_revision` must be an `int` that is not a `bool`."""
    job_dir = tmp_path / JOB_ID
    make_job(job_dir)
    (job_dir / MANIFEST).write_text(json.dumps({"current_revision": True, "events": []}))
    before = snapshot(job_dir)

    with pytest.raises(_corrupt_json_error()):
        _wsm(job_dir)
    _assert_unchanged(job_dir, before)


# ---------------------------------------------------------------------------
# Unreadable manifest
# ---------------------------------------------------------------------------

def _manifest_becomes_a_directory(job_dir: Path) -> None:
    manifest = job_dir / MANIFEST
    manifest.unlink()
    manifest.mkdir()


def test_constructing_on_a_directory_at_the_manifest_path_raises_unreadable(tmp_path):
    """EC "Unreadable manifest": a directory at the manifest path raises
    `UnreadableJsonError`, with the same preservation."""
    job_dir = tmp_path / JOB_ID
    make_job(job_dir)
    _manifest_becomes_a_directory(job_dir)
    before = snapshot(job_dir)

    with pytest.raises(_unreadable_json_error()) as caught:
        _wsm(job_dir)

    _assert_names_manifest(caught.value, job_dir)
    _assert_unchanged(job_dir, before)


@pytest.mark.parametrize("writer", sorted(WRITERS))
def test_writers_refuse_on_a_directory_at_the_manifest_path(tmp_path, writer):
    """EC "Unreadable manifest" (directory), on an instance built before."""
    job_dir = tmp_path / JOB_ID
    sm = make_job(job_dir)
    _manifest_becomes_a_directory(job_dir)
    before = snapshot(job_dir)

    with pytest.raises(_unreadable_json_error()) as caught:
        WRITERS[writer](sm)

    _assert_names_manifest(caught.value, job_dir)
    _assert_unchanged(job_dir, before)


def test_constructing_with_a_permission_error_on_the_manifest_raises_unreadable(tmp_path, monkeypatch):
    """EC "Unreadable manifest": "a `PermissionError` injected on open" raises
    `UnreadableJsonError`, with the same preservation."""
    job_dir = tmp_path / JOB_ID
    make_job(job_dir)
    before = snapshot(job_dir)

    with monkeypatch.context() as patched:
        deny_open(patched, [job_dir / MANIFEST])
        with pytest.raises(_unreadable_json_error()) as caught:
            _wsm(job_dir)

    _assert_names_manifest(caught.value, job_dir)
    _assert_unchanged(job_dir, before)


@pytest.mark.parametrize("writer", sorted(WRITERS))
def test_writers_refuse_with_a_permission_error_on_the_manifest(tmp_path, monkeypatch, writer):
    """EC "Unreadable manifest" (injected `PermissionError`), on an instance built before."""
    job_dir = tmp_path / JOB_ID
    sm = make_job(job_dir)
    before = snapshot(job_dir)

    with monkeypatch.context() as patched:
        deny_open(patched, [job_dir / MANIFEST])
        with pytest.raises(_unreadable_json_error()) as caught:
            WRITERS[writer](sm)

    _assert_names_manifest(caught.value, job_dir)
    _assert_unchanged(job_dir, before)


# ---------------------------------------------------------------------------
# Missing manifest
# ---------------------------------------------------------------------------

def test_a_missing_manifest_without_checkpoints_starts_a_fresh_one(tmp_path):
    """EC "Missing manifest": "With no checkpoint files a missing manifest starts a fresh one
    (as today)" — for a new folder and for an existing folder with an empty `checkpoints/`."""
    for job_dir in (tmp_path / "new_job", tmp_path / "existing_job"):
        if job_dir.name == "existing_job":
            (job_dir / "checkpoints").mkdir(parents=True)
        sm = _wsm(job_dir)

        assert json.loads((job_dir / MANIFEST).read_text()) == {"current_revision": 0, "events": []}
        assert sm.get_current_revision() == 0
        assert sm.list_revisions() == []
        assert sm.save_parameters_checkpoint(dict(PARAMS_A), source="initial_parse") == 1


@pytest.mark.parametrize("which", ["one_state_checkpoint", "all_checkpoints"])
def test_a_missing_manifest_beside_checkpoints_raises_and_writes_nothing(tmp_path, which):
    """EC "Missing manifest": "beside one or more `checkpoints/rev_*` files it raises
    `ManifestMissingError` and writes nothing". Public interface: a `ValueError` with
    `.job_dir`."""
    from services.llm_orchestrator.workflow_state_manager import ManifestMissingError

    job_dir = tmp_path / JOB_ID
    make_job(job_dir)
    (job_dir / MANIFEST).unlink()
    if which == "one_state_checkpoint":
        for path in (job_dir / "checkpoints").iterdir():
            if not path.name.endswith("_state.json"):
                path.unlink()
        assert [p.name for p in (job_dir / "checkpoints").iterdir()] == ["rev_000003_state.json"]
    before = snapshot(job_dir)

    with pytest.raises(ManifestMissingError) as caught:
        _wsm(job_dir)

    assert isinstance(caught.value, ValueError)
    assert Path(caught.value.job_dir) == job_dir
    assert not (job_dir / MANIFEST).exists(), "a fresh manifest was written over lost history"
    _assert_unchanged(job_dir, before)


# ---------------------------------------------------------------------------
# Corrupt checkpoint
# ---------------------------------------------------------------------------

CORRUPT_CHECKPOINTS = {
    "truncated": b'{"revision": 1, "timestamp": "2026-12-01", "parameters": {"protein_id": "6l',
    "json_list": b"[]",
}


@pytest.mark.parametrize("case", sorted(CORRUPT_CHECKPOINTS))
@pytest.mark.parametrize("revision,suffix", [(1, "parameters"), (3, "state")])
def test_a_corrupt_checkpoint_is_refused_by_load_and_restore(tmp_path, case, revision, suffix):
    """EC "Corrupt checkpoint": "`load_checkpoint` and `restore_revision` raise
    `CorruptJsonError` for a corrupt checkpoint file of that Revision instead of reporting 'no
    parameters at that Revision', and a refused restore writes nothing"."""
    job_dir = tmp_path / JOB_ID
    sm = make_job(job_dir)
    checkpoint = job_dir / "checkpoints" / f"rev_{revision:06d}_{suffix}.json"
    assert checkpoint.exists()
    checkpoint.write_bytes(CORRUPT_CHECKPOINTS[case])
    before = snapshot(job_dir)
    CorruptJsonError = _corrupt_json_error()

    with pytest.raises(CorruptJsonError) as loaded:
        sm.load_checkpoint(revision)
    assert Path(loaded.value.path) == checkpoint

    with pytest.raises(CorruptJsonError) as restored:
        sm.restore_revision(revision)
    assert Path(restored.value.path) == checkpoint

    _assert_unchanged(job_dir, before)


def test_the_corrupt_checkpoint_does_not_block_other_revisions(tmp_path):
    """Edge: a corrupt checkpoint of Revision 1 leaves Revision 2 restorable."""
    job_dir = tmp_path / JOB_ID
    sm = make_job(job_dir)
    (job_dir / "checkpoints" / "rev_000001_parameters.json").write_bytes(b"{")

    data = sm.restore_revision(2)

    assert data["parameters"]["center"] == [5.0, 6.0, 7.0]
    assert sm.get_current_revision() == 4


def test_the_manifest_is_restored_by_hand_and_history_is_intact(tmp_path):
    """The real-data example's last step: after the owner puts the original manifest back,
    every Revision is listed again."""
    job_dir = tmp_path / JOB_ID
    make_job(job_dir)
    saved = tmp_path / "manifest.bak"
    shutil.copyfile(job_dir / MANIFEST, saved)
    (job_dir / MANIFEST).write_bytes(CORRUPT_MANIFESTS["truncated_mid_object"])
    with pytest.raises(_corrupt_json_error()):
        _wsm(job_dir)

    shutil.copyfile(saved, job_dir / MANIFEST)

    assert [r["revision"] for r in _wsm(job_dir).list_revisions()] == [1, 2, 3]
