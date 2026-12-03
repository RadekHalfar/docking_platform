"""Stage 4 acceptance — duplicate stems and one live run per output folder
(exit criteria 3 and 4; Q2).

Host tier: the engine is the stand-in of `stage4_support`.

    python3 -m pytest tests/acceptance/4 -p no:cacheprovider
"""

from __future__ import annotations

import contextlib
import os
import re
import threading
from pathlib import Path

import pytest
from stage4_support import (
    BLOCK,
    OK,
    RUN_ID_PATTERN,
    FakeMoldina,
    dock,
    fake_moldina,
    files_in,
    make_ligands,
    make_runner,
    parallel_capacity,
    read_progress,
)

pytestmark = pytest.mark.acceptance

MODES = {
    "sequential": {},
    "parallel": {"parallel": True, "max_workers": 2},
}


# ---------------------------------------------------------------------------
# EC3 — duplicate stems
# ---------------------------------------------------------------------------

def _duplicate_cases(tmp_path: Path):
    first = make_ligands(tmp_path / "a", "x")[0]
    second = make_ligands(tmp_path / "b", "x")[0]
    return {
        "different_folders": [first, second],
        "same_path_twice": [first, first],
    }


@pytest.mark.parametrize("mode", list(MODES))
@pytest.mark.parametrize("case", ["different_folders", "same_path_twice"])
def test_duplicate_ligand_stems_refuse_the_whole_call_before_anything_is_written(tmp_path, mode, case):
    """EC3: "Two ligand paths with the same stem (from different folders, or the same path
    twice) make `run_docking` refuse the whole call before any file is written, naming the
    stem and both paths, in sequential and in parallel mode." The design's typed error is
    `DuplicateLigandStemError(ValueError)`."""
    from services.moldina_runner import DuplicateLigandStemError

    assert issubclass(DuplicateLigandStemError, ValueError)
    runner = make_runner(tmp_path)
    ligands = _duplicate_cases(tmp_path)[case]
    out = tmp_path / "docking_results"
    fake = FakeMoldina(default=OK)

    with parallel_capacity() if mode == "parallel" else contextlib.nullcontext(), fake_moldina(fake):
        with pytest.raises(DuplicateLigandStemError) as raised:
            dock(runner, ligands, out, run_id="dup", **MODES[mode])

    message = str(raised.value)
    assert "'x'" in message, message
    for path in ligands:
        assert str(path) in message, message
    assert fake.calls == [], "the engine ran although the call was refused"
    assert files_in(out) == [], files_in(out)


def test_distinct_stems_in_different_folders_still_dock(tmp_path):
    """EC3, the negative: only a *shared* stem is refused; ligands from two folders with
    different stems dock as before."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "a", "x") + make_ligands(tmp_path / "b", "y")

    with fake_moldina(FakeMoldina(default=OK)):
        result = dock(runner, ligands, tmp_path / "docking_results", run_id="distinct")

    assert result["status"] == "ok" and result["successful"] == 2, result


# ---------------------------------------------------------------------------
# EC4 — one live run per output_dir
# ---------------------------------------------------------------------------

class BackgroundRun:
    """A docking call running in a thread, its outcome kept for the test."""

    def __init__(self, target):
        self.result = None
        self.error = None
        self._thread = threading.Thread(target=self._run, args=(target,), daemon=True)
        self._thread.start()

    def _run(self, target):
        try:
            self.result = target()
        except BaseException as exc:  # noqa: BLE001 (kept for the assertion)
            self.error = exc

    def join(self, timeout: float = 20.0):
        self._thread.join(timeout)
        assert not self._thread.is_alive(), "the docking run did not end"


def test_a_second_run_into_a_live_folder_is_refused_naming_the_live_run(tmp_path):
    """EC4: "A second `run_docking` into an `output_dir` whose run is still live is refused
    with a message naming the live run id." The design's error is
    `DockingRunInProgressError(RuntimeError)`, and the refused call writes nothing. Once the
    live run ends, the folder takes a new run again."""
    from services.moldina_runner import DockingRunInProgressError

    assert issubclass(DockingRunInProgressError, RuntimeError)
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "slow")
    out = tmp_path / "docking_results"
    fake = FakeMoldina(behaviours={"slow": BLOCK})

    with fake_moldina(fake):
        live = BackgroundRun(lambda: dock(runner, ligands, out, run_id="liverun"))
        try:
            assert fake.started.wait(10), "the first run never started the engine"

            with pytest.raises(DockingRunInProgressError) as raised:
                dock(runner, ligands, out, run_id="secondrun")

            assert "liverun" in str(raised.value), raised.value
            assert not [name for name in files_in(out) if "secondrun" in name], files_in(out)
        finally:
            fake.release.set()
            live.join()

        assert live.error is None, live.error
        assert live.result["status"] == "ok", live.result
        third = dock(runner, ligands, out, run_id="thirdrun")
        assert third["status"] == "ok", third


def test_the_same_folder_spelled_differently_is_still_one_folder(tmp_path):
    """EC4 edge: the design keys the registry by `os.path.realpath(output_dir)`, so
    `<dir>/../<dir-name>` is refused while `<dir>` is live."""
    from services.moldina_runner import DockingRunInProgressError

    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "slow")
    out = tmp_path / "docking_results"
    out.mkdir()
    fake = FakeMoldina(behaviours={"slow": BLOCK})

    with fake_moldina(fake):
        live = BackgroundRun(lambda: dock(runner, ligands, out, run_id="liverun"))
        try:
            assert fake.started.wait(10)
            with pytest.raises(DockingRunInProgressError):
                dock(runner, ligands, Path(os.path.join(str(out), "..", out.name)), run_id="aliasrun")
        finally:
            fake.release.set()
            live.join()


def test_a_live_run_in_another_folder_does_not_block_this_one(tmp_path):
    """EC4, the negative: the refusal is per `output_dir`; two jobs dock side by side."""
    runner = make_runner(tmp_path)
    slow = make_ligands(tmp_path / "ligands", "slow")
    quick = make_ligands(tmp_path / "ligands", "quick")
    fake = FakeMoldina(behaviours={"slow": BLOCK})

    with fake_moldina(fake):
        live = BackgroundRun(lambda: dock(runner, slow, tmp_path / "job_1", run_id="jobone"))
        try:
            assert fake.started.wait(10)
            other = dock(runner, quick, tmp_path / "job_2", run_id="jobtwo")
            assert other["status"] == "ok", other
        finally:
            fake.release.set()
            live.join()


def test_stop_live_run_stops_the_run_registered_for_that_folder(tmp_path):
    """EC4 through the design's `MoldinaRunner.stop_live_run(output_dir) -> str | None`: it
    writes the live run's stop flag and returns its id; the run then ends `stopped`. With no
    live run it returns `None`."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "slow")
    out = tmp_path / "docking_results"
    out.mkdir()
    fake = FakeMoldina(behaviours={"slow": BLOCK})

    assert runner.stop_live_run(str(out)) is None
    with fake_moldina(fake):
        live = BackgroundRun(lambda: dock(runner, ligands, out, run_id="tostop"))
        try:
            assert fake.started.wait(10)
            assert runner.stop_live_run(str(out)) == "tostop"
            assert (out / "STOP_REQUESTED_tostop").exists()
            live.join()
        finally:
            fake.release.set()

    assert live.error is None, live.error
    assert live.result["status"] == "stopped", live.result
    assert fake.terminated, "the running engine process was not ended"
    assert read_progress(out, "tostop")["status"] == "stopped"
    assert runner.stop_live_run(str(out)) is None


@pytest.mark.parametrize("bad", ["../escape", "has space", "", "x" * 65, "a/b"])
def test_an_invalid_run_id_is_refused_before_anything_is_written(tmp_path, bad):
    """The design's errors: "`ValueError` for ... an invalid `run_id`" — the id becomes part of
    file names, so `^[A-Za-z0-9_-]{1,64}$` is enforced before the first write."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a")
    out = tmp_path / "docking_results"
    fake = FakeMoldina(default=OK)

    with fake_moldina(fake):
        with pytest.raises(ValueError):
            dock(runner, ligands, out, run_id=bad)

    assert fake.calls == []
    assert files_in(out) == [], files_in(out)
    assert not re.match(RUN_ID_PATTERN, bad)
