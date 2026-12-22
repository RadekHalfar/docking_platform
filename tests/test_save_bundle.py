"""Tests for save_results named bundles."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from services.llm_orchestrator.interactive_session import (
    save_results_bundle,
    timestamped_bundle_name,
    validate_bundle_name,
)
from services.llm_orchestrator.intent import deterministic_intent


# ---------------------------------------------------------------------------
# validate_bundle_name
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", [
    "hem_box_a",
    "trial-1",
    "ATP.v2",
    "a",
    "A" * 64,
])
def test_validate_bundle_name_valid(name):
    assert validate_bundle_name(name) is None


@pytest.mark.parametrize("name,expected_fragment", [
    ("", "empty"),
    ("   ", "empty"),
    ("../evil", "path separators"),
    ("a/b", "path separators"),
    ("a\\b", "path separators"),
    ("-leading", "start with"),
    ("has space", "only"),
    ("checkpoints", "reserved"),
    ("visualization", "reserved"),
    ("docking_results", "reserved"),
])
def test_validate_bundle_name_invalid(name, expected_fragment):
    error = validate_bundle_name(name)
    assert error is not None
    assert expected_fragment.lower() in error.lower()


# ---------------------------------------------------------------------------
# save_results_bundle — filesystem behaviour
# ---------------------------------------------------------------------------

PARAMS = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0], "box_size": [25.0, 25.0, 25.0]}


@pytest.fixture
def job_dir(tmp_path):
    """Create a minimal job directory with docking and visualization artifacts."""
    d = tmp_path / "job_test"
    d.mkdir()

    # Docking artifacts
    dock = d / "docking_results"
    dock.mkdir()
    (dock / "ATP_docked.pdbqt").write_text("ATOM 1 dummy\n")

    # Visualization artifacts
    viz = d / "visualization"
    viz.mkdir()
    (viz / "scene.png").write_bytes(b"\x89PNG dummy")

    # Docking box snapshot
    (d / "docking_box.json").write_text('{"center": [1, 2, 3]}')

    return d


def test_save_bundle_all_scope(job_dir):
    result = save_results_bundle(job_dir, "trial_a", "all", 5, PARAMS)

    assert result["success"] is True
    bundle = Path(result["bundle_path"])
    assert (bundle / "docking_results" / "ATP_docked.pdbqt").exists()
    assert (bundle / "visualization" / "scene.png").exists()
    assert (bundle / "docking_box.json").exists()
    assert "docking_results" in result["artifacts"]
    assert "visualization" in result["artifacts"]
    assert "docking_box.json" in result["artifacts"]

    # docking_box.json must reflect CURRENT parameters, not the stale disk file.
    with (bundle / "docking_box.json").open() as f:
        box = json.load(f)
    assert box["center"] == PARAMS["center"]
    assert box["box_size"] == PARAMS["box_size"]


def test_save_bundle_docking_box_from_params_overrides_stale_disk(tmp_path):
    """Bundle docking_box.json must use updated parameters even when disk file is stale."""
    job = tmp_path / "job_stale"
    job.mkdir()
    (job / "docking_results").mkdir()
    (job / "docking_results" / "ATP_docked.pdbqt").write_text("ATOM")
    # Stale disk file with old box
    stale_box = {"job_id": job.name, "center": [0.0, 0.0, 0.0], "box_size": [10.0, 10.0, 10.0], "source": "old"}
    (job / "docking_box.json").write_text(json.dumps(stale_box))

    updated_params = {**PARAMS, "center": [5.0, 6.0, 7.0], "box_size": [20.0, 20.0, 20.0]}
    result = save_results_bundle(job, "after_update", "docking", 9, updated_params)

    assert result["success"] is True
    with (Path(result["bundle_path"]) / "docking_box.json").open() as f:
        box = json.load(f)
    assert box["center"] == [5.0, 6.0, 7.0]
    assert box["box_size"] == [20.0, 20.0, 20.0]
    # source should indicate this came from parameters, not the stale disk entry
    assert box["source"] != "old"


def test_save_bundle_docking_only(job_dir):
    result = save_results_bundle(job_dir, "dock_only", "docking", 3, PARAMS)

    assert result["success"] is True
    bundle = Path(result["bundle_path"])
    assert (bundle / "docking_results").exists()
    assert not (bundle / "visualization").exists()
    assert "docking_results" in result["artifacts"]
    assert "visualization" not in result["artifacts"]


def test_save_bundle_visualization_only(job_dir):
    result = save_results_bundle(job_dir, "viz_only", "visualization", 4, PARAMS)

    assert result["success"] is True
    bundle = Path(result["bundle_path"])
    assert (bundle / "visualization").exists()
    assert not (bundle / "docking_results").exists()


def test_save_bundle_metadata_content(job_dir):
    result = save_results_bundle(job_dir, "meta_check", "all", 7, PARAMS)

    assert result["success"] is True
    meta_path = Path(result["bundle_path"]) / "metadata.json"
    assert meta_path.exists()

    with meta_path.open() as f:
        meta = json.load(f)

    assert meta["name"] == "meta_check"
    assert meta["source_revision"] == 7
    assert meta["scope"] == "all"
    assert meta["parameters"] == PARAMS
    assert meta["job_id"] == job_dir.name
    assert "timestamp" in meta
    assert isinstance(meta["artifacts"], list)


def test_save_bundle_overwrite_protection(job_dir):
    # First save succeeds.
    r1 = save_results_bundle(job_dir, "my_bundle", "all", 1, PARAMS)
    assert r1["success"] is True

    # Second save with same name and overwrite=False fails.
    r2 = save_results_bundle(job_dir, "my_bundle", "all", 2, PARAMS, overwrite=False)
    assert r2["success"] is False
    assert r2["error"] == "exists"


def test_save_bundle_overwrite_allowed(job_dir):
    save_results_bundle(job_dir, "replaceable", "all", 1, PARAMS)

    updated_params = {**PARAMS, "ligand_ids": ["HEM"]}
    r = save_results_bundle(job_dir, "replaceable", "all", 2, updated_params, overwrite=True)
    assert r["success"] is True

    meta_path = Path(r["bundle_path"]) / "metadata.json"
    with meta_path.open() as f:
        meta = json.load(f)
    assert meta["source_revision"] == 2
    assert meta["parameters"]["ligand_ids"] == ["HEM"]



def test_an_overwrite_waits_out_a_folder_windows_reports_busy(job_dir, monkeypatch):
    """R9-13 (.scratch/stage12b-findings/issues/02): Windows refused the staging folder's rename
    once ("Access is denied") while another process held a handle in it; the save then failed.
    A rename refused as busy is retried."""
    import common.file_io as file_io

    monkeypatch.setattr(file_io, "_WINDOWS_RETRY_POLL_SECONDS", 0)
    save_results_bundle(job_dir, "replaceable", "all", 1, PARAMS)
    real_rename = Path.rename
    refused: list = []

    def rename(self, target):
        if self.name.endswith(".partial") and len(refused) < 2:
            refused.append(self)
            raise PermissionError(5, "Access is denied", str(self))
        return real_rename(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    r = save_results_bundle(job_dir, "replaceable", "all", 2, {**PARAMS, "ligand_ids": ["HEM"]}, overwrite=True)

    assert r["success"] is True, r["error"]
    assert len(refused) == 2
    assert json.loads((Path(r["bundle_path"]) / "metadata.json").read_text())["source_revision"] == 2

def test_save_bundle_invalid_name_rejected(job_dir):
    result = save_results_bundle(job_dir, "../escape", "all", 1, PARAMS)
    assert result["success"] is False
    assert result["error"] is not None
    # No directory should have been created.
    assert not (job_dir / "saved_results" / "../escape").exists()


def test_save_bundle_no_artifacts_does_not_fail(tmp_path):
    """Bundle creation succeeds even when source artifact dirs are absent."""
    empty_job = tmp_path / "empty_job"
    empty_job.mkdir()

    result = save_results_bundle(empty_job, "empty_bundle", "all", 1, {})
    assert result["success"] is True
    assert result["artifacts"] == []
    assert (Path(result["bundle_path"]) / "metadata.json").exists()


# ---------------------------------------------------------------------------
# Intent parser — scope extraction (deterministic)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("command,expected_scope", [
    ("save results as trial_a", "all"),
    ("save docking results as dock_v1", "docking"),
    ("save docking as dock_v2", "docking"),
    ("save visualization as viz_v1", "visualization"),
    ("save viz as vis2", "visualization"),
    ("save as quick_name", "all"),
])
def test_deterministic_save_scope(command, expected_scope):
    result = deterministic_intent(command)
    assert result is not None
    assert result["intent"] == "save_results"
    assert result["scope"] == expected_scope


def test_deterministic_save_name_extraction():
    result = deterministic_intent("save results as hem_box_a")
    assert result["name"] == "hem_box_a"


def test_deterministic_save_no_name():
    result = deterministic_intent("save results")
    assert result["intent"] == "save_results"
    assert result["name"] is None


# ---------------------------------------------------------------------------
# Overwrite replaces, I/O failures, suffixed fallback name
# ---------------------------------------------------------------------------

def test_save_bundle_overwrite_with_narrower_scope_drops_stale_artifacts(job_dir):
    save_results_bundle(job_dir, "replaceable", "all", 1, PARAMS)

    r = save_results_bundle(job_dir, "replaceable", "docking", 2, PARAMS, overwrite=True)

    bundle = Path(r["bundle_path"])
    assert r["artifacts"] == ["docking_results", "docking_box.json"]
    assert (bundle / "docking_results").exists()
    # Previously left over from the "all" save, contradicting scope=docking.
    assert not (bundle / "visualization").exists()


def test_save_bundle_os_error_is_a_failed_result_with_no_partial_bundle(job_dir, monkeypatch):
    def _disk_full(src, dst, *args, **kwargs):
        Path(dst).mkdir()
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("services.llm_orchestrator.interactive_session.shutil.copytree", _disk_full)

    result = save_results_bundle(job_dir, "trial_a", "all", 1, PARAMS)

    assert result["success"] is False
    assert "No space left on device" in result["error"]
    assert not (job_dir / "saved_results" / "trial_a").exists()
    assert "save_results_bundle 'trial_a' failed" in (job_dir / "job.log").read_text()


def test_save_bundle_failed_overwrite_keeps_the_old_bundle(job_dir, monkeypatch):
    # The old bundle is only replaced once the new copy is complete, so a
    # failed overwrite keeps it.
    save_results_bundle(job_dir, "trial_a", "all", 1, PARAMS)

    def _disk_full(src, dst, *args, **kwargs):
        Path(dst).mkdir()
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("services.llm_orchestrator.interactive_session.shutil.copytree", _disk_full)

    result = save_results_bundle(job_dir, "trial_a", "docking", 2, PARAMS, overwrite=True)

    assert result["success"] is False
    bundle = job_dir / "saved_results" / "trial_a"
    assert json.loads((bundle / "metadata.json").read_text())["source_revision"] == 1
    assert (bundle / "visualization").exists()
    assert sorted(p.name for p in (job_dir / "saved_results").iterdir()) == ["trial_a"]


def test_save_bundle_never_replaces_a_bundle_unless_told_to(job_dir):
    first = save_results_bundle(job_dir, "trial_a", "all", 1, PARAMS)

    assert save_results_bundle(job_dir, "trial_a", "all", 2, PARAMS) == {
        "success": False, "bundle_path": first["bundle_path"], "artifacts": [], "error": "exists"}


@pytest.mark.parametrize("restorable", [True, False])
def test_save_bundle_whose_swap_fails_keeps_the_old_bundle(job_dir, monkeypatch, restorable):
    save_results_bundle(job_dir, "trial_a", "all", 1, PARAMS)
    rename = Path.rename

    def _rename(self, target):
        if self.name == ".trial_a.partial" or (self.name == ".trial_a.replaced" and not restorable):
            raise OSError(13, f"cannot move {self.name}")
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", _rename)

    result = save_results_bundle(job_dir, "trial_a", "docking", 2, PARAMS, overwrite=True)

    kept = "trial_a" if restorable else ".trial_a.replaced"
    saved = job_dir / "saved_results"
    assert [p.name for p in saved.iterdir()] == [kept]
    assert json.loads((saved / kept / "metadata.json").read_text())["source_revision"] == 1
    assert (result["success"], result["bundle_path"], result["artifacts"]) == (False, None, [])
    assert result["error"].startswith("Could not write bundle: ") and "cannot move .trial_a.partial" in result["error"]
    assert ("kept at" in result["error"]) is not restorable


def test_timestamped_bundle_name_format(tmp_path):
    name = timestamped_bundle_name(tmp_path, "trial_a")

    assert len(name) == len("trial_a_") + 6
    assert name.startswith("trial_a_") and name[-6:].isdigit()
    assert validate_bundle_name(name) is None


def test_timestamped_bundle_name_skips_taken_names(tmp_path, monkeypatch):
    from datetime import datetime as real_datetime

    class _FrozenDatetime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime(2026, 10, 1, 12, 34, 56, tzinfo=tz)

    monkeypatch.setattr("services.llm_orchestrator.interactive_session.datetime", _FrozenDatetime)
    (tmp_path / "saved_results" / "trial_a_123456").mkdir(parents=True)
    (tmp_path / "saved_results" / "trial_a_123456_2").mkdir()

    assert timestamped_bundle_name(tmp_path, "trial_a") == "trial_a_123456_3"


def test_timestamped_bundle_name_truncates_long_names_to_stay_valid(tmp_path):
    name = timestamped_bundle_name(tmp_path, "A" * 64)

    assert len(name) == 64
    assert validate_bundle_name(name) is None


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_saved_results_dir_is_writable_by_every_uid(job_dir, umask_022):
    # A bundle saved by one uid (e.g. a root container) must not stop
    # another (the non-root GUI) saving
    # the next one.
    result = save_results_bundle(job_dir, "trial_a", "all", 5, PARAMS)
    assert result["success"] is True
    assert (job_dir / "saved_results").stat().st_mode & 0o777 == 0o777


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_bundle_directories_are_writable_by_every_uid(job_dir, umask_022):
    # Replacing a bundle deletes its files, so a bundle one
    # GUI's uid saved (0o755 copytree dirs) blocked the other's overwrite --
    # and the silently failed cleanup then blocked every later one.
    result = save_results_bundle(job_dir, "trial_a", "all", 5, PARAMS)
    bundle = Path(result["bundle_path"])
    dirs = [bundle, *(d for d in bundle.rglob("*") if d.is_dir())]
    assert len(dirs) >= 3  # the bundle, docking_results/, visualization/
    assert all(d.stat().st_mode & 0o777 == 0o777 for d in dirs)


class TestBundleRecordsThePreparationVersion:
    """CF-3: a bundle saved before the receptor fix and one saved after it must be
    distinguishable, or they would sit side by side with nothing to tell them apart."""

    @staticmethod
    def _job(tmp_path, *, version):
        job_dir = tmp_path / "job_x"
        (job_dir / "docking_results").mkdir(parents=True)
        (job_dir / "docking_results" / "ATP_docked.pdbqt").write_text("ATOM 1\n")
        entry = {"id": "6LU7", "conversion_method": "meeko_polymer"}
        block = {"status": "ok", "prepared_proteins": [entry]}
        if version is not None:
            entry["preparation_version"] = version
            block["preparation_version"] = version
        else:
            entry["conversion_method"] = "manual_rigid"
        (job_dir / "workflow_results.json").write_text(
            json.dumps({"status": "completed", "results": {"prepare_protein": block}})
        )
        return job_dir

    def _metadata(self, job_dir, name):
        result = save_results_bundle(job_dir, name, "all", 1, {"protein_id": "6lu7"})
        assert result["success"] is True, result
        return json.loads((Path(result["bundle_path"]) / "metadata.json").read_text())

    def test_a_post_fix_job_records_its_version(self, tmp_path):
        metadata = self._metadata(self._job(tmp_path, version=2), "after")

        assert metadata["preparation_version"] == 2

    def test_a_pre_fix_job_claims_no_version_it_did_not_have(self, tmp_path):
        metadata = self._metadata(self._job(tmp_path, version=None), "before")

        assert metadata.get("preparation_version") is None

    def test_a_job_with_no_results_file_does_not_crash_the_save(self, tmp_path):
        job_dir = tmp_path / "bare"
        (job_dir / "docking_results").mkdir(parents=True)
        (job_dir / "docking_results" / "ATP_docked.pdbqt").write_text("ATOM 1\n")

        metadata = self._metadata(job_dir, "bare")

        assert metadata.get("preparation_version") is None
        assert metadata["name"] == "bare"

    def test_an_unreadable_results_file_does_not_crash_the_save(self, tmp_path):
        job_dir = tmp_path / "broken"
        (job_dir / "docking_results").mkdir(parents=True)
        (job_dir / "docking_results" / "ATP_docked.pdbqt").write_text("ATOM 1\n")
        (job_dir / "workflow_results.json").write_text("{not json")

        metadata = self._metadata(job_dir, "broken")

        assert metadata.get("preparation_version") is None

    def test_a_results_file_whose_results_is_not_a_mapping_does_not_crash_the_save(
        self, tmp_path
    ):
        job_dir = tmp_path / "odd"
        (job_dir / "docking_results").mkdir(parents=True)
        (job_dir / "docking_results" / "ATP_docked.pdbqt").write_text("ATOM 1\n")
        (job_dir / "workflow_results.json").write_text(json.dumps({"results": ["x"]}))

        metadata = self._metadata(job_dir, "odd")

        assert metadata.get("preparation_version") is None


class TestBundleRecordsBothPreparationSides:
    """The receptor and the ligand pipelines are versioned separately, so a bundle that
    recorded only the receptor's version could not tell a receptor-v2/ligand-v1 run from a
    v2/v2 one, although their affinities are not comparable."""

    @staticmethod
    def _job(tmp_path, *, ligand_version, ph_method):
        job_dir = tmp_path / "job_y"
        (job_dir / "docking_results").mkdir(parents=True)
        (job_dir / "docking_results" / "ATP_docked.pdbqt").write_text("ATOM 1\n")
        protein = {"preparation_version": 2, "conversion_method": "meeko_polymer",
                   "charges": "amber"}
        ligand = {"conversion_method": "meeko", "charges": "gasteiger", "ph_method": ph_method}
        ligands_block = {"status": "ok", "prepared_ligands": [ligand]}
        if ligand_version is not None:
            ligand["preparation_version"] = ligand_version
            ligands_block["preparation_version"] = ligand_version
        results = {
            "prepare_protein": {"status": "ok", "preparation_version": 2,
                                "prepared_proteins": [protein]},
            "prepare_ligands": ligands_block,
        }
        (job_dir / "workflow_results.json").write_text(
            json.dumps({"status": "completed", "results": results})
        )
        return job_dir

    def _metadata(self, job_dir):
        result = save_results_bundle(job_dir, "both", "all", 1, {"protein_id": "6lu7"})
        assert result["success"] is True, result
        return json.loads((Path(result["bundle_path"]) / "metadata.json").read_text())

    def test_the_bundle_records_the_ligand_side_next_to_the_receptor_version(self, tmp_path):
        metadata = self._metadata(
            self._job(tmp_path, ligand_version=2, ph_method="dimorphite-dl")
        )

        assert metadata["preparation_version"] == 2
        assert metadata["preparation"]["version"] == 2
        assert metadata["preparation"]["ligand"]["version"] == 2
        assert metadata["preparation"]["ligand"]["ph_method"] == "dimorphite-dl"

    def test_a_pre_versioning_ligand_side_reads_as_none_not_as_the_receptors_version(
        self, tmp_path
    ):
        metadata = self._metadata(self._job(tmp_path, ligand_version=None, ph_method=None))

        assert metadata["preparation_version"] == 2
        assert metadata["preparation"]["ligand"]["version"] is None


# ---------------------------------------------------------------------------
# Only the last run's Poses enter a bundle
# ---------------------------------------------------------------------------

def _job_with_an_older_runs_poses(tmp_path, results):
    """A Job whose last run docked MK1, beside ATP files an earlier run left."""
    job = tmp_path / "job_two_runs"
    dock = job / "docking_results"
    viz = job / "visualization"
    dock.mkdir(parents=True)
    viz.mkdir()
    for name in ("MK1_out.pdbqt", "MK1_out.log", "MK1_moldina_output.log",
                 "ATP_out.pdbqt", "ATP_out.log", "ATP_moldina_output.log", "parameters.txt"):
        (dock / name).write_text(name)
    for name in ("MK1_poses.sdf", "MK1_poses.pdb", "ATP_poses.sdf"):
        (viz / name).write_text(name)
    (job / "workflow_results.json").write_text(json.dumps(results))
    return job


_MK1_ONLY = {
    "status": "completed",
    "results": {"dock": {"status": "ok", "results": [{"ligand_id": "MK1", "output_path": "/app/x/MK1_out.pdbqt"}]}},
}


def test_a_bundle_holds_only_the_poses_the_last_run_docked(tmp_path):
    # An earlier run's ATP Poses stayed in the folder; the bundle is labelled
    # with Parameters that dock MK1 only, so ATP must not ride along.
    job = _job_with_an_older_runs_poses(tmp_path, _MK1_ONLY)

    result = save_results_bundle(job, "mk1_only", "all", 3, {**PARAMS, "ligand_ids": ["MK1"]})

    bundle = Path(result["bundle_path"])
    assert sorted(p.name for p in (bundle / "docking_results").iterdir()) == [
        "MK1_moldina_output.log", "MK1_out.log", "MK1_out.pdbqt", "parameters.txt",
    ]
    assert sorted(p.name for p in (bundle / "visualization").iterdir()) == ["MK1_poses.pdb", "MK1_poses.sdf"]


@pytest.mark.parametrize("results", [
    {"status": "completed", "results": {}},
    {"status": "completed", "results": {"dock": None}},
    {"status": "completed", "results": {"dock": {"results": "not a list"}}},
], ids=["no-dock-step", "dock-null", "dock-results-not-a-list"])
def test_a_run_that_lists_no_poses_puts_no_ligands_files_in_the_bundle(tmp_path, results):
    job = _job_with_an_older_runs_poses(tmp_path, results)

    result = save_results_bundle(job, "nothing_docked", "all", 3, PARAMS)

    bundle = Path(result["bundle_path"])
    assert sorted(p.name for p in (bundle / "docking_results").iterdir()) == ["parameters.txt"]
    assert not (bundle / "visualization").exists()
    assert "visualization" not in result["artifacts"]


def test_a_bundle_holds_only_the_last_runs_own_run_files(tmp_path):
    # Each run writes center_<run>.txt, parameters_<run>.txt and its progress;
    # an earlier run's would show the old box beside the new Poses.
    job = _job_with_an_older_runs_poses(tmp_path, _MK1_ONLY)
    dock = job / "docking_results"
    for run in ("old1", "new2"):
        for name in (f"center_{run}.txt", f"parameters_{run}.txt", f"docking_progress_{run}.json",
                     f"STOP_REQUESTED_{run}"):
            (dock / name).write_text(run)
    (dock / "current_docking_run.json").write_text(json.dumps({"run_id": "new2"}))

    result = save_results_bundle(job, "own_run", "docking", 3, {**PARAMS, "ligand_ids": ["MK1"]})

    names = sorted(p.name for p in (Path(result["bundle_path"]) / "docking_results").iterdir())
    assert not [n for n in names if "old1" in n]
    assert {"center_new2.txt", "parameters_new2.txt", "docking_progress_new2.json",
            "current_docking_run.json"} <= set(names)


def test_a_ligand_whose_id_is_not_a_safe_file_name_keeps_its_files_under_the_sanitised_name(tmp_path):
    # The runner names a ligand's files after sanitize_filename(id), so "A/B" docks into A%2FB_*.
    job = _job_with_an_older_runs_poses(tmp_path, {
        "status": "completed",
        "results": {"dock": {"results": [{"ligand_id": "A/B"}]}},
    })
    (job / "docking_results" / "A%2FB_out.pdbqt").write_text("x")

    result = save_results_bundle(job, "sanitised", "docking", 3, {**PARAMS, "ligand_ids": ["A/B"]})

    names = sorted(p.name for p in (Path(result["bundle_path"]) / "docking_results").iterdir())
    assert names == ["A%2FB_out.pdbqt", "parameters.txt"]


def test_malformed_dock_entries_are_skipped_and_the_listed_ligand_still_counts(tmp_path):
    job = _job_with_an_older_runs_poses(tmp_path, {
        "status": "completed",
        "results": {"dock": {"results": ["not a dict", {"ligand_id": 5}, {"ligand_id": "MK1"}]}},
    })

    result = save_results_bundle(job, "malformed", "docking", 3, {**PARAMS, "ligand_ids": ["MK1"]})

    names = sorted(p.name for p in (Path(result["bundle_path"]) / "docking_results").iterdir())
    assert names == ["MK1_moldina_output.log", "MK1_out.log", "MK1_out.pdbqt", "parameters.txt"]


def test_a_subfolder_and_a_file_named_only_by_a_suffix_are_copied_as_shared_files(tmp_path):
    job = _job_with_an_older_runs_poses(tmp_path, _MK1_ONLY)
    dock = job / "docking_results"
    (dock / "extra").mkdir()
    (dock / "extra" / "note.txt").write_text("kept")
    (dock / "_out.log").write_text("no ligand in this name")

    result = save_results_bundle(job, "shared", "docking", 3, {**PARAMS, "ligand_ids": ["MK1"]})

    bundle_dock = Path(result["bundle_path"]) / "docking_results"
    assert (bundle_dock / "extra" / "note.txt").read_text() == "kept"
    assert (bundle_dock / "_out.log").exists()


def test_what_a_killed_save_left_behind_does_not_block_its_name(job_dir):
    leftover = job_dir / "saved_results" / ".trial_a.partial"
    leftover.mkdir(parents=True)
    (leftover / "half.txt").write_text("x")

    assert save_results_bundle(job_dir, "trial_a", "all", 1, PARAMS)["success"] is True
    assert not (job_dir / "saved_results" / "trial_a" / "half.txt").exists()


def test_a_failed_first_save_reports_only_the_write_error(job_dir, monkeypatch):
    """With no earlier bundle there is nothing to put back, so the error says
    only that the write failed, never that a previous bundle was kept."""
    def _disk_full(src, dst, *args, **kwargs):
        Path(dst).mkdir()
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("services.llm_orchestrator.interactive_session.shutil.copytree", _disk_full)

    result = save_results_bundle(job_dir, "trial_a", "all", 1, PARAMS)

    assert result == {"success": False, "bundle_path": None, "artifacts": [],
                      "error": "Could not write bundle: [Errno 28] No space left on device"}


@pytest.mark.parametrize("missing", ["center", "box_size"])
def test_parameters_without_a_whole_box_copy_the_jobs_box_file_unchanged(job_dir, missing):
    on_disk = (job_dir / "docking_box.json").read_bytes()
    parameters = {k: v for k, v in PARAMS.items() if k != missing}

    result = save_results_bundle(job_dir, "half_box", "all", 2, parameters)

    assert (Path(result["bundle_path"]) / "docking_box.json").read_bytes() == on_disk


def test_the_metadata_timestamp_is_utc(job_dir):
    result = save_results_bundle(job_dir, "when", "all", 1, PARAMS)

    meta = json.loads((Path(result["bundle_path"]) / "metadata.json").read_text())
    assert meta["timestamp"].endswith("+00:00")
