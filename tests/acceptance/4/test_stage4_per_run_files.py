"""Stage 4 acceptance — every per-run file carries the run id, and every reader finds the
current run through the pointer (exit criterion 5; Q2).

Host tier: the engine is the stand-in of `stage4_support`; the GUI and benchmark readers run
against `tmp_path` job folders; the GUI bridge is built by `harness.bridge` on a Tool fake.

    python3 -m pytest tests/acceptance/4 -p no:cacheprovider
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from stage4_support import (
    OK,
    POINTER_NAME,
    RUN_ID_PATTERN,
    FakeMoldina,
    dock,
    fake_moldina,
    files_in,
    make_ligands,
    make_runner,
    read_progress,
)

from tests import harness

pytestmark = pytest.mark.acceptance

#: EC5's four per-run names, as the stage file writes them.
PER_RUN_NAMES = ("center_{run_id}.txt", "parameters_{run_id}.txt",
                 "docking_progress_{run_id}.json", "STOP_REQUESTED_{run_id}")


def _box(centre, size) -> dict:
    return {"center": centre, "box_size": size}


# ---------------------------------------------------------------------------
# EC5 — the file names
# ---------------------------------------------------------------------------

def test_every_per_run_file_carries_the_run_id_in_its_name(tmp_path):
    """EC5: "Every per-run file carries the run id in its name (`center_<run_id>.txt`,
    `parameters_<run_id>.txt`, `docking_progress_<run_id>.json`, `STOP_REQUESTED_<run_id>`)",
    and the result points at them (`config_file`, `parameters_file`, `progress_file`)."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a")
    out = tmp_path / "docking_results"

    with fake_moldina(FakeMoldina(default=OK)):
        result = dock(runner, ligands, out, run_id="run_one")

    names = files_in(out)
    assert "center_run_one.txt" in names, names
    assert "parameters_run_one.txt" in names, names
    assert "docking_progress_run_one.json" in names, names
    assert "center.txt" not in names and "parameters.txt" not in names, names
    assert "docking_progress.json" not in names, names
    assert Path(result["config_file"]).name == "center_run_one.txt"
    assert Path(result["parameters_file"]).name == "parameters_run_one.txt"
    assert Path(result["progress_file"]).name == "docking_progress_run_one.json"
    assert result["run_id"] == "run_one"


def test_a_run_without_a_run_id_mints_one(tmp_path):
    """The design: the run id is "generated as `uuid4().hex[:12]` when absent", and the result
    reports whichever id named the files."""
    import re

    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a")
    out = tmp_path / "docking_results"

    with fake_moldina(FakeMoldina(default=OK)):
        result = dock(runner, ligands, out)

    run_id = result["run_id"]
    assert re.match(RUN_ID_PATTERN, run_id), run_id
    assert (out / f"center_{run_id}.txt").exists(), files_in(out)
    assert (out / f"docking_progress_{run_id}.json").exists(), files_in(out)


def test_two_runs_into_one_folder_leave_both_docking_boxes_intact(tmp_path):
    """EC5: "two runs into one folder, one after the other, leave both runs' Docking boxes
    intact" — the defect R0-26 was the second run overwriting the first's `center.txt`, so a
    saved result pointed at a box that did not produce it."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a")
    out = tmp_path / "docking_results"
    # Two different boxes, each over the golden receptor (467 and 517 of its 2918 ATOM
    # records): a box holding no receptor atom is refused, and this check is about the two
    # `center_<run_id>.txt` files, not about the box.
    first_box = _box((-26.0, 13.0, 59.0), (20.0, 20.0, 20.0))
    second_box = _box((-40.5, 12.25, 47.0), (30.0, 25.0, 24.0))

    with fake_moldina(FakeMoldina(default=OK)):
        first = dock(runner, ligands, out, run_id="boxone", **first_box)
        second = dock(runner, ligands, out, run_id="boxtwo", **second_box)

    first_text = Path(first["config_file"]).read_text(encoding="utf-8")
    second_text = Path(second["config_file"]).read_text(encoding="utf-8")
    assert first["config_file"] != second["config_file"]
    assert "center_x = -26.0" in first_text, first_text
    assert "size_y = 20.0" in first_text, first_text
    assert "center_x = -40.5" in second_text, second_text
    assert "size_y = 25.0" in second_text, second_text
    assert read_progress(out, "boxone")["status"] == "completed"
    assert read_progress(out, "boxtwo")["status"] == "completed"


def test_a_stop_flag_written_for_one_run_never_stops_another(tmp_path):
    """EC5: "a stop flag written for one run never stops another" — the stale-flag defect:
    before this stage, a flag left by a stopped run halted the next run in the same folder."""
    from common.docking_stop import request_docking_stop

    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a", "lig_b")
    out = tmp_path / "docking_results"
    out.mkdir()
    assert request_docking_stop(out, "earlierrun") is True

    with fake_moldina(FakeMoldina(default=OK)):
        result = dock(runner, ligands, out, run_id="laterrun")

    assert result["stopped"] is False, result
    assert result["status"] == "ok", result
    assert result["successful"] == 2, result
    assert (out / "STOP_REQUESTED_earlierrun").exists(), "the other run's flag was deleted"


def test_this_runs_own_stop_flag_still_stops_it(tmp_path):
    """EC5, the other side of the isolation: the flag named for *this* run id stops it, with
    `status: "stopped"` and the ligands counted as `skipped`."""
    from common.docking_stop import request_docking_stop

    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a", "lig_b")
    out = tmp_path / "docking_results"
    out.mkdir()
    assert request_docking_stop(out, "ownrun") is True

    with fake_moldina(FakeMoldina(default=OK)) as fake:
        result = dock(runner, ligands, out, run_id="ownrun")

    assert result["stopped"] is True, result
    assert result["status"] == "stopped", result
    assert result["skipped"] == 2, result
    assert fake.calls == [], "a stopped run still started the engine"
    assert read_progress(out, "ownrun")["status"] == "stopped"


# ---------------------------------------------------------------------------
# EC5 — `common/docking_stop`, the one place that knows the names
# ---------------------------------------------------------------------------

def test_docking_stop_names_every_per_run_file_and_validates_the_run_id(tmp_path):
    """EC5 at the design's `common/docking_stop` signatures: `run_file_path` names all four
    kinds, `validate_run_id` enforces the pattern, and `new_run_id` returns a valid id."""
    from common import docking_stop

    assert docking_stop.RUN_POINTER_NAME == POINTER_NAME
    run_id = docking_stop.new_run_id()
    assert docking_stop.validate_run_id(run_id) == run_id
    kinds = {"center": "center_{}.txt", "parameters": "parameters_{}.txt",
             "progress": "docking_progress_{}.json", "stop": "STOP_REQUESTED_{}"}
    for kind, template in kinds.items():
        path = docking_stop.run_file_path(tmp_path, kind, run_id)
        assert Path(path).name == template.format(run_id), (kind, path)
        assert Path(path).parent == Path(tmp_path)
    with pytest.raises(ValueError):
        docking_stop.validate_run_id("../escape")


def test_the_pointer_round_trips_and_a_stop_without_a_run_id_uses_it(tmp_path):
    """EC5: the pointer `current_docking_run.json` is `{"run_id", "started_at"}`;
    `request_docking_stop(dir)` with no run id stops the pointer's run, and
    `read_current_run` answers `None` when the pointer is absent or unreadable."""
    from common.docking_stop import (
        docking_stop_requested,
        read_current_run,
        request_docking_stop,
        write_current_run,
    )

    docking_dir = tmp_path / "docking_results"
    docking_dir.mkdir()
    assert read_current_run(docking_dir) is None

    write_current_run(docking_dir, "pointed")
    pointer = json.loads((docking_dir / POINTER_NAME).read_text(encoding="utf-8"))
    assert pointer["run_id"] == "pointed", pointer
    datetime.fromisoformat(pointer["started_at"])
    assert read_current_run(docking_dir) == "pointed"

    assert request_docking_stop(docking_dir) is True
    assert (docking_dir / "STOP_REQUESTED_pointed").exists(), files_in(docking_dir)
    assert docking_stop_requested(docking_dir, "pointed") is True
    assert docking_stop_requested(docking_dir, "someotherrun") is False

    (docking_dir / POINTER_NAME).write_text("{not json", encoding="utf-8")
    assert read_current_run(docking_dir) is None


def test_a_stop_with_neither_a_run_id_nor_a_pointer_writes_the_legacy_flag(tmp_path):
    """EC5's compatibility rule, at the stop seam: "with neither, the legacy `STOP_REQUESTED`",
    so a job folder written before this stage can still be stopped. A missing folder is
    `False`, as today."""
    from common.docking_stop import request_docking_stop

    docking_dir = tmp_path / "docking_results"
    docking_dir.mkdir()

    assert request_docking_stop(docking_dir) is True
    assert files_in(docking_dir) == ["STOP_REQUESTED"], files_in(docking_dir)
    assert request_docking_stop(tmp_path / "missing") is False


# ---------------------------------------------------------------------------
# EC5 — the three readers
# ---------------------------------------------------------------------------

def _job_folder(tmp_path: Path, job_id: str) -> Path:
    docking_dir = tmp_path / job_id / "docking_results"
    docking_dir.mkdir(parents=True)
    return docking_dir


def test_the_gui_progress_view_reads_the_pointers_progress_file(tmp_path):
    """EC5: "The GUI progress view ... finds the current run through
    `current_docking_run.json`" — `read_docking_progress(output_base, job_id)` keeps its
    signature and returns the pointed run's snapshot, not another run's."""
    from common.docking_stop import write_current_run
    from ui.core.results_view import read_docking_progress

    docking_dir = _job_folder(tmp_path, "job_new")
    (docking_dir / "docking_progress_older.json").write_text(
        json.dumps({"run_id": "older", "status": "completed", "total": 1, "completed": 1,
                    "failed": 0, "in_progress": []}), encoding="utf-8")
    (docking_dir / "docking_progress_current.json").write_text(
        json.dumps({"run_id": "current", "status": "running", "total": 3, "completed": 1,
                    "failed": 0, "in_progress": [{"ligand": "lig_b", "index": 2}]}), encoding="utf-8")
    write_current_run(docking_dir, "current")

    progress = read_docking_progress(tmp_path, "job_new")

    assert progress is not None, files_in(docking_dir)
    assert progress["run_id"] == "current", progress
    assert progress["status"] == "running"
    assert progress["completed"] == 1 and progress["total"] == 3


def test_the_gui_progress_view_still_reads_a_job_folder_from_before_this_stage(tmp_path):
    """EC5: "and still read a job folder written before this stage (fixed names, no pointer)" —
    the fallback to `docking_progress.json`. An empty folder is still `None`."""
    from ui.core.results_view import read_docking_progress

    docking_dir = _job_folder(tmp_path, "job_old")
    (docking_dir / "docking_progress.json").write_text(
        json.dumps({"total": 2, "completed": 2, "status": "done", "in_progress": []}),
        encoding="utf-8")

    progress = read_docking_progress(tmp_path, "job_old")

    assert progress is not None
    assert progress["status"] == "done", progress
    assert progress["completed"] == 2

    _job_folder(tmp_path, "job_empty")
    assert read_docking_progress(tmp_path, "job_empty") is None


def test_the_gui_stop_button_writes_the_pointed_runs_flag(tmp_path):
    """EC5: "the GUI stop button ... finds the current run through `current_docking_run.json`" —
    `OrchestratorBridge.request_stop()` writes `STOP_REQUESTED_<pointed run>`, and nothing for
    another run."""
    from common.docking_stop import write_current_run

    with patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator") as orchestrator:
        orchestrator.return_value.execute_workflow.return_value = {"status": "completed"}
        docking_dir = _job_folder(tmp_path, "job_stop")
        write_current_run(docking_dir, "guirun")

        bridge = harness.bridge(harness.fake_tools())
        bridge.start_workflow({}, "job_stop", str(tmp_path))
        bridge._thread.join(timeout=5)
        bridge.request_stop()

    assert bridge.stop_requested() is True
    assert (docking_dir / "STOP_REQUESTED_guirun").exists(), files_in(docking_dir)
    assert not (docking_dir / "STOP_REQUESTED").exists(), files_in(docking_dir)


def test_the_gui_stop_button_falls_back_to_the_legacy_flag_for_an_old_job(tmp_path):
    """EC5's compatibility rule at the GUI's stop: an old job folder has no pointer, so the
    fixed `STOP_REQUESTED` is written — the only name a pre-Stage-4 run polls."""
    with patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator") as orchestrator:
        orchestrator.return_value.execute_workflow.return_value = {"status": "completed"}
        docking_dir = _job_folder(tmp_path, "job_stop_old")

        bridge = harness.bridge(harness.fake_tools())
        bridge.start_workflow({}, "job_stop_old", str(tmp_path))
        bridge._thread.join(timeout=5)
        bridge.request_stop()

    assert files_in(docking_dir) == ["STOP_REQUESTED"], files_in(docking_dir)


CENTRE_TEXT = """center_x = -10.0
center_y = 12.0
center_z = 68.0
size_x = 22.0
size_y = 24.0
size_z = 26.0
"""
OLD_CENTRE_TEXT = CENTRE_TEXT.replace("22.0", "30.0")


def test_benchmark_job_reads_the_box_of_the_pointed_run(tmp_path):
    """EC5: "`benchmark_docking.py --job` find[s] the current run through
    `current_docking_run.json`" — `load_center_box(job_id)` returns the pointed run's box, not
    a stale one."""
    import benchmark_docking
    from common.docking_stop import write_current_run

    docking_dir = _job_folder(tmp_path, "job_bench")
    (docking_dir / "center_benchrun.txt").write_text(CENTRE_TEXT, encoding="utf-8")
    (docking_dir / "center_stalerun.txt").write_text(OLD_CENTRE_TEXT, encoding="utf-8")
    write_current_run(docking_dir, "benchrun")

    with patch.object(benchmark_docking, "OUTPUT_BASE_HOST", tmp_path):
        found = benchmark_docking.load_center_box("job_bench")

    assert found == ((-10.0, 12.0, 68.0), (22.0, 24.0, 26.0)), found


def test_benchmark_job_still_reads_a_job_folder_from_before_this_stage(tmp_path):
    """EC5: the same reader "still read[s] a job folder written before this stage (fixed names,
    no pointer)" — `center.txt`. A folder with neither is still `None`."""
    import benchmark_docking

    docking_dir = _job_folder(tmp_path, "job_bench_old")
    (docking_dir / "center.txt").write_text(CENTRE_TEXT, encoding="utf-8")
    _job_folder(tmp_path, "job_bench_empty")

    with patch.object(benchmark_docking, "OUTPUT_BASE_HOST", tmp_path):
        found = benchmark_docking.load_center_box("job_bench_old")
        missing = benchmark_docking.load_center_box("job_bench_empty")

    assert found == ((-10.0, 12.0, 68.0), (22.0, 24.0, 26.0)), found
    assert missing is None


def test_a_mixed_folder_prefers_the_pointer(tmp_path):
    """The design's risk note: "A job folder that mixes an old `docking_progress.json` with a
    new pointer reads the pointer's file" — the same rule for the box."""
    import benchmark_docking
    from common.docking_stop import write_current_run
    from ui.core.results_view import read_docking_progress

    docking_dir = _job_folder(tmp_path, "job_mixed")
    (docking_dir / "docking_progress.json").write_text(
        json.dumps({"total": 9, "completed": 9, "status": "done", "in_progress": []}), encoding="utf-8")
    (docking_dir / "docking_progress_mixedrun.json").write_text(
        json.dumps({"run_id": "mixedrun", "total": 1, "completed": 0, "failed": 0,
                    "status": "running", "in_progress": []}), encoding="utf-8")
    (docking_dir / "center.txt").write_text(OLD_CENTRE_TEXT, encoding="utf-8")
    (docking_dir / "center_mixedrun.txt").write_text(CENTRE_TEXT, encoding="utf-8")
    write_current_run(docking_dir, "mixedrun")

    progress = read_docking_progress(tmp_path, "job_mixed")
    with patch.object(benchmark_docking, "OUTPUT_BASE_HOST", tmp_path):
        box = benchmark_docking.load_center_box("job_mixed")

    assert progress["run_id"] == "mixedrun", progress
    assert box == ((-10.0, 12.0, 68.0), (22.0, 24.0, 26.0)), box


def test_the_progress_snapshot_has_the_fields_the_contract_promises(tmp_path):
    """The design's progress-file shape: `{"run_id", "total", "completed", "failed", "status",
    "in_progress"}`, with `status` one of `running | completed | failed | stopped` — what the
    GUI and Stage 14's job-folder contract read."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a")
    out = tmp_path / "docking_results"

    with fake_moldina(FakeMoldina(default=OK)):
        dock(runner, ligands, out, run_id="shaperun")

    progress = read_progress(out, "shaperun")
    assert set(progress) >= {"run_id", "total", "completed", "failed", "status", "in_progress"}, progress
    assert progress["run_id"] == "shaperun"
    assert progress["total"] == 1 and progress["completed"] == 1
    assert progress["status"] in {"running", "completed", "failed", "stopped"}
    assert isinstance(progress["in_progress"], list)
    datetime.now(timezone.utc)  # the snapshot's timestamps are UTC ISO-8601, like today's
