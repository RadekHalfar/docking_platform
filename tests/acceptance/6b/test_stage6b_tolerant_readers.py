"""Stage 6b, tolerant readers (R0-63, R0-65): EC7, EC8, EC9.

Hermetic: hand-damaged files in `tmp_path`; `caplog` for the WARNING lines; the failed restore of
a replaced bundle is injected at `os.rename`/`os.replace` (what `Path.rename`/`Path.replace`
call), keyed on the *destination* being the bundle's final path, so the check does not depend on
the names of the staging folders.

    python3 -m pytest tests/acceptance/6b/test_stage6b_tolerant_readers.py -p no:cacheprovider
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

#: The four damage kinds EC7 names, as (results-file bytes) builders.
INVALID_JSON = b'{"status": "completed", "results": {"dock": {"res'


_UNSET = object()


def _results(status="completed", job_name="", results=_UNSET, errors=_UNSET):
    """A results-file dict; an explicit ``None`` is written as JSON ``null``."""
    return {"status": status, "job_name": job_name, "services_executed": ["dock"],
            "results": {} if results is _UNSET else results, "errors": [] if errors is _UNSET else errors}


def _dock(*entries):
    return {"get_input_files": {"protein_path": "/app/x/downloads/6LU7.pdb"},
            "dock": {"docking_algorithm": "vina", "results": list(entries)}}


GOOD_ENTRY = {"ligand_id": "ATP", "best_affinity": -8.0}


def _job(base: Path, job_id: str, content) -> Path:
    job = base / job_id
    job.mkdir(parents=True)
    raw = content if isinstance(content, bytes) else json.dumps(content).encode("utf-8")
    (job / "workflow_results.json").write_bytes(raw)
    return job


def _warnings(caplog):
    return [r for r in caplog.records if r.levelno == logging.WARNING]


# ---------------------------------------------------------------------------
# EC7 — the Sessions listing
# ---------------------------------------------------------------------------

def test_a_damaged_results_file_is_listed_among_the_failed_marked_damaged(tmp_path, caplog):
    """EC7: "The listing shows a damaged Session among the failed ones, marked `damaged` with the
    reason" (design: `damaged: True`, `first_error` "Results file is damaged: <reason>"), and the
    skip is logged at WARNING."""
    from ui.job_history import list_completed_and_failed_jobs

    caplog.set_level(logging.WARNING)
    base = tmp_path / "out"
    _job(base, "job_20261205_000001_good01", _results(results=_dock(GOOD_ENTRY)))
    _job(base, "job_20261205_000002_bad002", INVALID_JSON)

    completed, failed = list_completed_and_failed_jobs(str(base))

    assert [j["job_id"] for j in completed] == ["job_20261205_000001_good01"]
    (damaged,) = [j for j in failed if j["job_id"] == "job_20261205_000002_bad002"]
    assert damaged["damaged"] is True
    assert damaged["first_error"].startswith("Results file is damaged: "), damaged
    assert len(damaged["first_error"]) > len("Results file is damaged: ")
    assert damaged["job_dir"] == str(base / "job_20261205_000002_bad002")
    assert any("workflow_results.json" in r.getMessage() or "job_20261205_000002_bad002" in r.getMessage()
               for r in _warnings(caplog)), [r.getMessage() for r in caplog.records]


@pytest.mark.parametrize(
    "data",
    [
        _results(results=None),
        _results(results=[]),
        _results(results={"dock": None}),
        _results(results={"dock": {"results": None}}),
        _results(results={"dock": "not a dict", "get_input_files": None}),
        _results(results=_dock({"best_affinity": -7.0}, GOOD_ENTRY)),
        _results(results=_dock({"ligand_id": "ATP", "best_affinity": "n/a"})),
        _results(status="failed", results=None, errors=None),
        {"status": "failed", "results": {}, "errors": "not a list"},
    ],
    ids=["results-null", "results-list", "dock-null", "dock-results-null", "dock-string",
         "entry-without-ligand-id", "non-numeric-affinity", "failed-results-null", "failed-errors-string"],
)
def test_malformed_content_does_not_break_the_listing(tmp_path, data):
    """EC7: "`"results": null`, a dock entry without `ligand_id`, and a non-numeric
    `best_affinity` no longer break the Sessions listing" (design: "every nested read checks the
    type"). The malformed Session is listed, and the other Session still is."""
    from ui.job_history import list_completed_and_failed_jobs

    base = tmp_path / "out"
    _job(base, "job_20261205_000001_good01", _results(results=_dock(GOOD_ENTRY)))
    _job(base, "job_20261205_000002_odd002", data)

    completed, failed = list_completed_and_failed_jobs(str(base))

    listed = [j["job_id"] for j in completed + failed]
    assert "job_20261205_000001_good01" in [j["job_id"] for j in completed]
    assert "job_20261205_000002_odd002" in listed, (completed, failed)


# ---------------------------------------------------------------------------
# EC7 — the Comparison
# ---------------------------------------------------------------------------

def test_the_comparison_leaves_out_a_job_it_cannot_read_and_says_so(tmp_path, caplog):
    """EC7: "the Comparison leaves out what it cannot read and lists each omission in
    `warnings`"; design: `compare_jobs` raises only when no job could be read."""
    from services.llm_orchestrator.job_comparator import compare_jobs

    caplog.set_level(logging.WARNING)
    good = _job(tmp_path, "job_good", _results(job_name="trial_a", results=_dock(GOOD_ENTRY)))
    bad = _job(tmp_path, "job_bad", INVALID_JSON)
    missing = tmp_path / "job_missing"
    missing.mkdir()

    comparison = compare_jobs([str(good), str(bad), str(missing)])

    assert comparison["jobs"] == ["trial_a"]
    assert comparison["ligands"] == ["ATP"]
    assert comparison["affinities"] == [[-8.0]]
    warnings = comparison["warnings"]
    assert any("job_bad" in w for w in warnings), warnings
    assert any("job_missing" in w for w in warnings), warnings
    assert _warnings(caplog), "the omissions are logged at WARNING"


@pytest.mark.parametrize(
    "bad_entry",
    [{"best_affinity": -7.0}, {"ligand_id": None, "best_affinity": -7.0}, {"ligand_id": 42, "best_affinity": -7.0},
     "HEM -7.0", None],
    ids=["no-ligand-id", "ligand-id-null", "ligand-id-int", "entry-string", "entry-null"],
)
def test_the_comparison_skips_a_dock_entry_it_cannot_read(tmp_path, caplog, bad_entry):
    """EC7: a dock entry that is not a dict or has no string `ligand_id` is skipped and listed in
    `warnings` (naming the job), the job's other ligands stay."""
    from services.llm_orchestrator.job_comparator import compare_jobs

    caplog.set_level(logging.WARNING)
    job = _job(tmp_path, "job_a", _results(job_name="trial_a", results=_dock(bad_entry, GOOD_ENTRY)))
    other = _job(tmp_path, "job_b", _results(job_name="trial_b", results=_dock({"ligand_id": "ATP",
                                                                                 "best_affinity": -6.5})))

    comparison = compare_jobs([str(job), str(other)])

    assert comparison["jobs"] == ["trial_a", "trial_b"]
    assert comparison["ligands"] == ["ATP"]
    assert comparison["affinities"] == [[-8.0, -6.5]]
    assert comparison["best_per_ligand"]["ATP"] == ("trial_a", -8.0)
    assert len(comparison["warnings"]) >= 1
    assert any("trial_a" in w or "job_a" in w for w in comparison["warnings"]), comparison["warnings"]
    assert _warnings(caplog)


@pytest.mark.parametrize("value", ["n/a", "-7.5", [], {"v": 1}])
def test_the_comparison_survives_a_non_numeric_affinity(tmp_path, value):
    """EC7: "a non-numeric `best_affinity` no longer break[s] … the Comparison"; what it cannot
    read is left out (never shown as a number) and listed in `warnings`."""
    from services.llm_orchestrator.job_comparator import compare_jobs

    job = _job(tmp_path, "job_a", _results(job_name="trial_a",
                                           results=_dock({"ligand_id": "HEM", "best_affinity": value}, GOOD_ENTRY)))
    other = _job(tmp_path, "job_b", _results(job_name="trial_b",
                                             results=_dock({"ligand_id": "HEM", "best_affinity": -6.0})))

    comparison = compare_jobs([str(job), str(other)])

    for row in comparison["affinities"]:
        assert all(cell is None or isinstance(cell, (int, float)) for cell in row), comparison["affinities"]
    assert comparison["best_per_ligand"]["HEM"] == ("trial_b", -6.0)
    assert any("HEM" in w for w in comparison["warnings"]), comparison["warnings"]


def test_a_readable_comparison_has_no_warnings(tmp_path):
    """EC7 negative case: well-formed jobs give `warnings == []`."""
    from services.llm_orchestrator.job_comparator import compare_jobs

    a = _job(tmp_path, "job_a", _results(job_name="trial_a", results=_dock(GOOD_ENTRY)))
    b = _job(tmp_path, "job_b", _results(job_name="trial_b", results=_dock({"ligand_id": "ATP", "best_affinity": -6.5})))

    assert compare_jobs([str(a), str(b)])["warnings"] == []


def test_the_comparison_raises_only_when_no_job_can_be_read(tmp_path):
    """EC7 / interface: `compare_jobs` "raises ValueError only when no job_dir is readable"."""
    from services.llm_orchestrator.job_comparator import compare_jobs

    bad = _job(tmp_path, "job_bad", INVALID_JSON)
    missing = tmp_path / "job_missing"
    missing.mkdir()

    with pytest.raises(ValueError):
        compare_jobs([str(bad), str(missing)])


def test_the_cli_compare_command_prints_the_omissions(tmp_path, capsys):
    """EC7: the omissions are listed "in `warnings`, which both front ends show" — the CLI's
    `compare` command."""
    import nlp_orchestrator as cli
    from services.llm_orchestrator.job_comparator import compare_jobs

    good = _job(tmp_path, "job_good", _results(job_name="trial_a", results=_dock(GOOD_ENTRY)))
    bad = _job(tmp_path, "job_bad", INVALID_JSON)
    expected = compare_jobs([str(good), str(bad)])["warnings"]

    code = cli._run_compare_command([str(good), str(bad)])

    out = capsys.readouterr().out
    assert code == 0
    assert expected
    for warning in expected:
        assert warning in out, out
    assert "ATP" in out and "-8.0" in out


# ---------------------------------------------------------------------------
# EC7 — the affinity chart
# ---------------------------------------------------------------------------

def test_the_affinity_chart_skips_malformed_entries_and_logs_them(caplog):
    """EC7: "the chart skips the entry. Every skip is logged at WARNING." Design: entries without
    a string `ligand_id` or a real number `best_affinity` are skipped."""
    from ui.results import prepare_affinity_data

    caplog.set_level(logging.WARNING)
    dock_results = [
        {"ligand_id": "ATP", "best_affinity": -8.0},
        {"best_affinity": -9.0},
        {"ligand_id": 7, "best_affinity": -9.5},
        {"ligand_id": "BADAFF", "best_affinity": "n/a"},
        {"ligand_id": "LISTAFF", "best_affinity": [-1.0]},
        "not an entry",
        {"ligand_id": "HEM", "best_affinity": -6},
    ]

    data = prepare_affinity_data(dock_results)

    assert data == [("ATP", -8.0), ("HEM", -6)]
    logged = " ".join(r.getMessage() for r in _warnings(caplog))
    assert "BADAFF" in logged and "LISTAFF" in logged, logged


def test_the_affinity_chart_with_nothing_usable_is_none():
    """EC7 edge: only malformed entries → no chart (`None`), not an exception."""
    from ui.results import prepare_affinity_data

    assert prepare_affinity_data([{"ligand_id": "X", "best_affinity": "?"}, {"best_affinity": -1.0}]) is None


# ---------------------------------------------------------------------------
# EC8 — rename_job
# ---------------------------------------------------------------------------

def test_rename_job_reads_and_writes_utf8(tmp_path):
    """EC8: "`rename_job` reads as UTF-8" — a non-ASCII results file keeps its other fields intact
    (on a host whose locale is not UTF-8, a locale read mangles them)."""
    from ui.job_history import rename_job

    job = tmp_path / "job_x"
    job.mkdir()
    data = {"status": "completed", "job_name": "Lösung ✓", "note": "Ångström — μM ✓", "results": {}}
    (job / "workflow_results.json").write_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    rename_job(str(job), "  Neu – ü  ")

    after = json.loads((job / "workflow_results.json").read_bytes().decode("utf-8"))
    assert after["job_name"] == "Neu – ü"
    assert after["note"] == "Ångström — μM ✓"


@pytest.mark.parametrize("content", [INVALID_JSON, b"\xff\xfe\x00garbage", b"[1, 2]"],
                         ids=["invalid-json", "not-utf8", "not-an-object"])
def test_rename_job_on_a_damaged_file_raises_json_file_error_naming_it(tmp_path, content):
    """EC8: "raises `JsonFileError` (naming the file) for a damaged results file, instead of a bare
    `JSONDecodeError`"; the file is left as it was."""
    from common.file_io import JsonFileError
    from ui.job_history import rename_job

    job = tmp_path / "job_x"
    job.mkdir()
    results_file = job / "workflow_results.json"
    results_file.write_bytes(content)

    with pytest.raises(JsonFileError) as caught:
        rename_job(str(job), "new")

    assert Path(caught.value.path) == results_file
    assert "workflow_results.json" in str(caught.value)
    assert results_file.read_bytes() == content


def test_rename_job_on_a_missing_file_raises_file_not_found(tmp_path):
    """EC8 / interface: `rename_job` "raises JsonFileError / FileNotFoundError"."""
    from ui.job_history import rename_job

    job = tmp_path / "job_x"
    job.mkdir()
    with pytest.raises(FileNotFoundError):
        rename_job(str(job), "new")


# ---------------------------------------------------------------------------
# EC9 — saving a bundle
# ---------------------------------------------------------------------------

PARAMS = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}


def _job_with_results(tmp_path: Path) -> Path:
    job = tmp_path / "job_20261205_000000_bundle"
    (job / "docking_results").mkdir(parents=True)
    (job / "docking_results" / "ATP_out.pdbqt").write_text("MODEL 1\n", encoding="utf-8")
    return job


@pytest.mark.parametrize("damage", [b'{"center": [1.0, 2.0', b"[1, 2, 3]", b"\xff\xfe\x00"],
                         ids=["truncated", "json-list", "not-utf8"])
def test_a_damaged_docking_box_file_still_saves_from_the_parameters(tmp_path, caplog, damage):
    """EC9: "Saving a bundle with a damaged `docking_box.json` on disk still saves, with the box
    from the Parameters and `source: parameters_snapshot`, and logs the read error"."""
    from services.llm_orchestrator.interactive_session import save_results_bundle

    caplog.set_level(logging.WARNING)
    job = _job_with_results(tmp_path)
    (job / "docking_box.json").write_bytes(damage)

    outcome = save_results_bundle(job, "trial_a", "docking", 3, dict(PARAMS))

    assert outcome["success"] is True, outcome
    box = json.loads((Path(outcome["bundle_path"]) / "docking_box.json").read_text(encoding="utf-8"))
    assert box["center"] == PARAMS["center"] and box["box_size"] == PARAMS["box_size"]
    assert box["source"] == "parameters_snapshot"
    assert any("docking_box.json" in r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING), \
        [r.getMessage() for r in caplog.records]


def test_a_failed_restore_of_the_replaced_bundle_is_reported_not_raised(tmp_path, caplog, monkeypatch):
    """EC9: "a failed restore of the replaced bundle inside the `OSError` handler is logged and
    reported in the save's `error` instead of escaping"."""
    from services.llm_orchestrator.interactive_session import save_results_bundle

    caplog.set_level(logging.WARNING)
    job = _job_with_results(tmp_path)
    first = save_results_bundle(job, "trial_a", "docking", 1, dict(PARAMS))
    assert first["success"] is True, first
    bundle = Path(first["bundle_path"])

    refusals = []
    real_rename, real_replace = os.rename, os.replace

    def guarded(real):
        def move(src, dst, *args, **kwargs):
            if os.path.normcase(os.path.abspath(os.fspath(dst))) == os.path.normcase(os.path.abspath(bundle)):
                message = "swap-refused" if not refusals else "restore-refused"
                refusals.append(message)
                raise OSError(28, f"No space left on device ({message})", os.fspath(dst))
            return real(src, dst, *args, **kwargs)
        return move

    monkeypatch.setattr(os, "rename", guarded(real_rename))
    monkeypatch.setattr(os, "replace", guarded(real_replace))

    outcome = save_results_bundle(job, "trial_a", "docking", 2, dict(PARAMS), overwrite=True)

    monkeypatch.undo()
    assert refusals[:2] == ["swap-refused", "restore-refused"], refusals
    assert outcome["success"] is False, outcome
    assert "swap-refused" in outcome["error"], outcome
    assert "restore-refused" in outcome["error"], outcome
    logged = " ".join(r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING)
    assert "restore-refused" in logged, logged
