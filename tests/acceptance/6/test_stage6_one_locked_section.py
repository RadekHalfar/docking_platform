"""Exit criterion "One locked section": allocating a Revision and writing its files happen
under one lock, so concurrent writers never lose or misnumber Revision history (R0-15).

    python3 -m pytest tests/acceptance/6/test_stage6_one_locked_section.py -p no:cacheprovider
"""

from __future__ import annotations

import json
import os
import random
import threading
import time
from pathlib import Path
from typing import Dict, List

import pytest
from stage6_support import MANIFEST, PARAMETERS, PARAMS_A, STATE, make_job, tmp_files

pytestmark = pytest.mark.acceptance

THREADS = 4
OPS_PER_THREAD = 25
RUNS = 10


def _wsm(job_dir: Path):
    from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager

    return WorkflowStateManager(job_dir)


def _checkpoint(job_dir: Path, revision: int, suffix: str) -> Path:
    return job_dir / "checkpoints" / f"rev_{revision:06d}_{suffix}.json"


def _worker(job_dir: Path, thread_no: int, run: int, errors: List[str]) -> None:
    """25 interleaved operations on this thread's own `WorkflowStateManager`: the first two are
    a parameter and a state checkpoint, then a seeded mix of both and restores of a Revision
    this thread wrote."""
    rng = random.Random(run * 100 + thread_no)
    try:
        sm = _wsm(job_dir)
        own: List[int] = []
        for k in range(OPS_PER_THREAD):
            op = ("params", "state")[k] if k < 2 else rng.choice(("params", "state", "restore"))
            if op == "params":
                params = {**PARAMS_A, "center": [float(thread_no), float(k), float(run)]}
                own.append(sm.save_parameters_checkpoint(params, source=f"t{thread_no}-op{k}"))
            elif op == "state":
                own.append(sm.save_execution_state_checkpoint({"thread": thread_no, "op": k},
                                                              step=f"t{thread_no}-op{k}"))
            else:
                sm.restore_revision(rng.choice(own))
    except Exception as exc:  # reported by the test
        errors.append(f"thread {thread_no}: {exc!r}")


def _read(path: Path) -> Dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _check_run(job_dir: Path, run: int) -> None:
    total = THREADS * OPS_PER_THREAD
    manifest = _read(job_dir / MANIFEST)
    revisions = [event["revision"] for event in manifest["events"]]

    # Exactly 1..N, every operation recorded once.
    assert revisions == list(range(1, total + 1)), f"run {run}: event Revisions {revisions}"
    assert manifest["current_revision"] == total, f"run {run}: current_revision {manifest['current_revision']}"

    has = {
        rev: (_checkpoint(job_dir, rev, "parameters").exists(), _checkpoint(job_dir, rev, "state").exists())
        for rev in revisions
    }
    for event in manifest["events"]:
        rev, kind = event["revision"], event["event_type"]
        if kind == "parameters_update":
            assert has[rev][0], f"run {run}: Revision {rev} ({kind}) has no parameters checkpoint"
        elif kind == "state_update":
            assert has[rev][1], f"run {run}: Revision {rev} ({kind}) has no state checkpoint"
        elif kind == "undo_restore":
            source = event["details"]["restored_from_revision"]
            assert has[rev] == has[source], (
                f"run {run}: restore {rev} of {source} wrote {has[rev]}, the source has {has[source]}")
        else:
            raise AssertionError(f"run {run}: unexpected event type {kind!r}")
        for suffix, present in zip(("parameters", "state"), has[rev], strict=True):
            if present:
                assert _read(_checkpoint(job_dir, rev, suffix))["revision"] == rev

    # The "latest" files carry the highest Revision that wrote them, with that content.
    for suffix, latest_name in (("parameters", PARAMETERS), ("state", STATE)):
        highest = max(rev for rev, flags in has.items() if flags[0 if suffix == "parameters" else 1])
        latest = _read(job_dir / latest_name)
        assert latest["revision"] == highest, (
            f"run {run}: {latest_name} carries Revision {latest['revision']}, the highest is {highest}")
        assert latest == _read(_checkpoint(job_dir, highest, suffix)), (
            f"run {run}: {latest_name} differs from checkpoint {highest}")

    assert tmp_files(job_dir) == [], f"run {run}: temp files left: {tmp_files(job_dir)}"


def test_concurrent_writers_allocate_gapless_revisions_with_their_files(tmp_path, monkeypatch):
    """EC "One locked section": "Four threads, each with its own `WorkflowStateManager` on one
    real temp Job folder, interleave parameter checkpoints, state checkpoints and restores (25
    operations each, the whole run repeated 10 times). Afterwards: the manifest's event
    Revisions are exactly 1..N with no gap or duplicate; every event has its checkpoint
    file(s); `workflow_parameters.json` carries the highest Revision that wrote parameters and
    equals that checkpoint's content, and `workflow_state.json` likewise for state; no `*.tmp`
    file is left." N is the number of operations (100).

    Every `os.replace` (the step that publishes a file) is delayed by 0-2 ms, so a write made
    outside the locked section really does interleave with the other writers; inside the lock
    the delay only slows the run down."""
    real_replace = os.replace
    jitter = random.Random(6)

    def slow_replace(src, dst, *args, **kwargs):
        time.sleep(jitter.random() * 0.002)
        return real_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", slow_replace)
    for run in range(RUNS):
        job_dir = tmp_path / f"job_run_{run}"
        _wsm(job_dir)  # the folder and its fresh manifest exist before the writers start
        errors: List[str] = []
        threads = [threading.Thread(target=_worker, args=(job_dir, n, run, errors)) for n in range(THREADS)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=300)

        assert not any(t.is_alive() for t in threads), f"run {run}: a writer never finished"
        assert not errors, f"run {run}: {errors}"
        _check_run(job_dir, run)


def test_a_failed_checkpoint_write_leaves_the_manifest_unchanged(tmp_path):
    """EC "One locked section": "A failure while writing a checkpoint leaves the manifest
    unchanged." The fault is a directory where the next Revision's checkpoint file goes, so
    the write fails at the filesystem."""
    job_dir = tmp_path / "job"
    sm = make_job(job_dir)  # Revisions 1-3
    manifest_before = (job_dir / MANIFEST).read_bytes()
    _checkpoint(job_dir, 4, "parameters").mkdir()

    with pytest.raises(OSError):
        sm.save_parameters_checkpoint({**PARAMS_A, "center": [9.0, 9.0, 9.0]}, source="doomed")

    assert (job_dir / MANIFEST).read_bytes() == manifest_before
    assert [r["revision"] for r in sm.list_revisions()] == [1, 2, 3]
    assert tmp_files(job_dir) == []
