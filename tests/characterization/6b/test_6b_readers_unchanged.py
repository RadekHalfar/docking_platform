"""What `job_comparator`, `ui/job_history` and `ui/settings.load_settings` do today with
well-formed input, pinned for Stage 6b (EC16).

Left out on purpose (the stage changes them): damaged or malformed files (R0-63, R0-65), the
encoding `rename_job` reads with, a saved empty or non-string setting (R0-67), and the exact key
set of `compare_jobs` (it gains `warnings`) and of a failed listing entry (it may gain `damaged`).

    python3 -m pytest tests/characterization/6b -p no:cacheprovider
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def _job(base: Path, name: str, data: dict) -> Path:
    job = base / name
    job.mkdir(parents=True)
    (job / "workflow_results.json").write_text(json.dumps(data), encoding="utf-8")
    return job


def _completed(job_name="", entries=(), algorithm="vina", protein_path="/app/x/downloads/6LU7.pdb", **steps):
    results = {"get_input_files": {"protein_path": protein_path},
               "dock": {"docking_algorithm": algorithm, "results": list(entries)}, **steps}
    return {"status": "completed", "job_name": job_name, "services_executed": list(results), "results": results,
            "errors": []}


# ---------------------------------------------------------------------------
# job_comparator
# ---------------------------------------------------------------------------

def test_compare_jobs_builds_the_ligand_by_job_table(tmp_path):
    from services.llm_orchestrator.job_comparator import compare_jobs

    a = _job(tmp_path, "job_a", _completed("trial_a", [{"ligand_id": "ATP", "best_affinity": -8.0},
                                                       {"ligand_id": "HEM", "best_affinity": -6.0}]))
    b = _job(tmp_path, "job_b", _completed("", [{"ligand_id": "ATP", "best_affinity": -9.0},
                                                {"ligand_id": "NAD", "best_affinity": None}], algorithm="moldina"))

    comparison = compare_jobs([str(a), str(b)])

    assert {"ligands", "jobs", "algorithms", "preparation", "affinities", "best_per_ligand"} <= set(comparison)
    assert comparison["ligands"] == ["ATP", "HEM", "NAD"]
    assert comparison["jobs"] == ["trial_a", "job_b"]  # an unnamed job shows its folder name
    assert comparison["algorithms"] == ["vina", "moldina"]
    assert comparison["affinities"] == [[-8.0, -9.0], [-6.0, None], [None, None]]
    assert comparison["best_per_ligand"] == {"ATP": ("job_b", -9.0), "HEM": ("trial_a", -6.0)}


def test_compare_jobs_tells_apart_two_jobs_with_one_name_and_repeated_ligands(tmp_path):
    from services.llm_orchestrator.job_comparator import compare_jobs

    a = _job(tmp_path, "job_a", _completed("same", [{"ligand_id": "WWO", "best_affinity": -5.0},
                                                    {"ligand_id": "WWO", "best_affinity": -5.5}]))
    b = _job(tmp_path, "job_b", _completed("same", [{"ligand_id": "WWO", "best_affinity": -4.0}]))

    comparison = compare_jobs([str(a), str(b)])

    assert comparison["jobs"] == ["same (job_a)", "same (job_b)"]
    assert comparison["ligands"] == ["WWO", "WWO #2"]
    assert comparison["affinities"] == [[-5.0, -4.0], [-5.5, None]]


def test_compare_jobs_reports_each_jobs_preparation(tmp_path):
    from services.llm_orchestrator.job_comparator import compare_jobs

    steps = {
        "prepare_protein": {"preparation_version": 2, "prepared_proteins": [
            {"conversion_method": "meeko_polymer", "charges": "amber"}]},
        "prepare_ligands": {"preparation_version": 2, "prepared_ligands": [
            {"conversion_method": "meeko", "charges": "gasteiger", "ph_method": "dimorphite-dl"}]},
    }
    a = _job(tmp_path, "job_a", _completed("a", [{"ligand_id": "ATP", "best_affinity": -8.0}], **steps))
    b = _job(tmp_path, "job_b", _completed("b", [{"ligand_id": "ATP", "best_affinity": -7.0}]))

    preparation = compare_jobs([str(a), str(b)])["preparation"]

    assert preparation[0] == {"version": 2, "method": "meeko_polymer", "charges": "amber",
                              "ligand": {"version": 2, "method": "meeko", "charges": "gasteiger",
                                         "ph_method": "dimorphite-dl"}}
    assert preparation[1] == {"version": None, "method": None, "charges": None,
                              "ligand": {"version": None, "method": None, "charges": None, "ph_method": None}}


def test_compare_jobs_of_no_jobs_raises_value_error():
    from services.llm_orchestrator.job_comparator import compare_jobs

    with pytest.raises(ValueError):
        compare_jobs([])


def test_load_job_affinities_maps_ligand_to_best_affinity(tmp_path):
    from services.llm_orchestrator.job_comparator import load_job_affinities

    job = _job(tmp_path, "job_a", _completed("a", [{"ligand_id": "ATP", "best_affinity": -8.0},
                                                   {"ligand_id": "ATP", "best_affinity": -7.0}]))

    assert load_job_affinities(str(job)) == {"ATP": -8.0, "ATP #2": -7.0}


# ---------------------------------------------------------------------------
# ui/job_history
# ---------------------------------------------------------------------------

def test_the_listing_splits_completed_from_failed_and_cancelled_newest_first(tmp_path):
    from ui.job_history import list_completed_and_failed_jobs

    base = tmp_path / "out"
    _job(base, "job_20261201_000001_aaaaaa", _completed("first", [{"ligand_id": "ATP", "best_affinity": -8.0}]))
    _job(base, "job_20261201_000003_cccccc", _completed("", [{"ligand_id": "A", "best_affinity": -1.0},
                                                             {"ligand_id": "B", "best_affinity": -2.0}],
                                                        protein_path=None))
    _job(base, "job_20261201_000002_bbbbbb", {"status": "failed", "job_name": "broke",
                                              "results": {"get_input_files": {"protein_path": "/x/1abc.pdb"}},
                                              "errors": ["dock exploded", "second"]})
    _job(base, "job_20261201_000004_dddddd", {"status": "cancelled", "results": {}, "errors": []})
    _job(base, "job_20261201_000005_eeeeee", {"status": "running", "results": {}})
    (base / "job_without_results").mkdir()

    completed, failed = list_completed_and_failed_jobs(str(base))

    assert completed == [
        {"job_id": "job_20261201_000003_cccccc", "job_dir": str(base / "job_20261201_000003_cccccc"),
         "job_name": "", "protein_id": "?", "ligand_count": 2},
        {"job_id": "job_20261201_000001_aaaaaa", "job_dir": str(base / "job_20261201_000001_aaaaaa"),
         "job_name": "first", "protein_id": "6LU7", "ligand_count": 1},
    ]
    assert [j["job_id"] for j in failed] == ["job_20261201_000004_dddddd", "job_20261201_000002_bbbbbb"]
    expected_failed = [
        {"job_id": "job_20261201_000004_dddddd", "job_dir": str(base / "job_20261201_000004_dddddd"),
         "job_name": "", "protein_id": "?", "first_error": "Unknown error"},
        {"job_id": "job_20261201_000002_bbbbbb", "job_dir": str(base / "job_20261201_000002_bbbbbb"),
         "job_name": "broke", "protein_id": "1abc", "first_error": "dock exploded"},
    ]
    for entry, expected in zip(failed, expected_failed, strict=True):
        assert {k: entry[k] for k in expected} == expected
        assert not entry.get("damaged")


def test_the_listing_of_a_missing_base_is_empty(tmp_path):
    from ui.job_history import list_completed_and_failed_jobs

    assert list_completed_and_failed_jobs(str(tmp_path / "nowhere")) == ([], [])


def test_the_listing_returns_fresh_dicts_and_sees_a_changed_file(tmp_path):
    from ui.job_history import list_completed_and_failed_jobs

    base = tmp_path / "out"
    job = _job(base, "job_20261201_000001_aaaaaa", _completed("first", []))
    completed, _ = list_completed_and_failed_jobs(str(base))
    completed[0]["job_name"] = "mutated by a caller"

    (job / "workflow_results.json").write_text(json.dumps(_completed("renamed on disk", [
        {"ligand_id": "ATP", "best_affinity": -8.0}])), encoding="utf-8")
    again, _ = list_completed_and_failed_jobs(str(base))

    assert again[0]["job_name"] == "renamed on disk"
    assert again[0]["ligand_count"] == 1


def test_rename_job_strips_truncates_and_keeps_everything_else(tmp_path):
    from ui.job_history import JOB_NAME_MAX_CHARS, rename_job

    data = _completed("old", [{"ligand_id": "ATP", "best_affinity": -8.0}])
    job = _job(tmp_path, "job_a", data)

    rename_job(str(job), "   " + "n" * 80 + "   ")

    after = json.loads((job / "workflow_results.json").read_text(encoding="utf-8"))
    assert JOB_NAME_MAX_CHARS == 60
    assert after["job_name"] == "n" * 60
    assert {k: v for k, v in after.items() if k != "job_name"} == {k: v for k, v in data.items() if k != "job_name"}


# ---------------------------------------------------------------------------
# ui/settings.load_settings
# ---------------------------------------------------------------------------

@pytest.fixture
def settings_env(tmp_path, monkeypatch):
    import ui.settings as settings

    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings, "SETTINGS_FILE", path)
    for variable in ("LLM_PROVIDER", "LLM_MODEL", "LLM_ENDPOINT", "LLM_API_KEY", "LLM_BASE_URL"):
        monkeypatch.delenv(variable, raising=False)
    return path, monkeypatch


def test_without_a_saved_file_the_settings_come_from_the_environment(settings_env):
    from services.llm_orchestrator.llm_factory import NO_LLM_PROVIDER
    from ui.settings import DEFAULT_ENDPOINT, load_settings

    _, env = settings_env
    assert load_settings() == {"provider": NO_LLM_PROVIDER, "model": "", "endpoint": DEFAULT_ENDPOINT,
                               "api_key": "", "base_url": "", "remember_api_key": False}

    env.setenv("LLM_PROVIDER", " OpenAI ")
    env.setenv("LLM_MODEL", "gpt-x")
    env.setenv("LLM_ENDPOINT", "http://e:1")
    env.setenv("LLM_API_KEY", "env-key-placeholder")
    env.setenv("LLM_BASE_URL", "http://b")
    assert load_settings() == {"provider": "openai", "model": "gpt-x", "endpoint": "http://e:1",
                               "api_key": "env-key-placeholder", "base_url": "http://b", "remember_api_key": False}


def test_non_empty_saved_values_override_the_environment(settings_env):
    from ui.settings import load_settings

    path, env = settings_env
    env.setenv("LLM_PROVIDER", "ollama")
    env.setenv("LLM_MODEL", "env-model")
    env.setenv("LLM_ENDPOINT", "http://env:11434")
    env.setenv("LLM_BASE_URL", "http://env-base")
    path.write_text(json.dumps({"provider": "openai", "model": "saved-model", "endpoint": "http://saved:1",
                                "base_url": "http://saved-base", "remember_api_key": False}), encoding="utf-8")

    loaded = load_settings()

    assert (loaded["provider"], loaded["model"], loaded["endpoint"], loaded["base_url"]) == (
        "openai", "saved-model", "http://saved:1", "http://saved-base")
    assert loaded["remember_api_key"] is False


def test_a_remembered_api_key_is_used_only_when_remember_is_true(settings_env):
    from ui.settings import load_settings

    path, env = settings_env
    env.setenv("LLM_API_KEY", "env-key-placeholder")

    path.write_text(json.dumps({"remember_api_key": True, "api_key": "saved-key-placeholder"}), encoding="utf-8")
    loaded = load_settings()
    assert (loaded["api_key"], loaded["remember_api_key"]) == ("saved-key-placeholder", True)

    path.write_text(json.dumps({"remember_api_key": "yes", "api_key": "saved-key-placeholder"}), encoding="utf-8")
    loaded = load_settings()
    assert (loaded["api_key"], loaded["remember_api_key"]) == ("env-key-placeholder", False)
