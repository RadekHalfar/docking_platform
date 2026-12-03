"""Stage 4 acceptance — every docking run reaches a terminal state; no poses is a failure
(exit criteria 1 and 2; Q1).

Host tier. The engine is the stand-in of `stage4_support` except where the binary is
*missing*, which is the real `subprocess.Popen` on a path that does not exist.

    python3 -m pytest tests/acceptance/4 -p no:cacheprovider
"""

from __future__ import annotations

import pytest
from stage4_support import (
    BOOM,
    EMPTY_FILE,
    NO_FILE,
    NO_TABLE,
    OK,
    RAISE_OTHER,
    TERMINAL_STATES,
    FakeMoldina,
    dock,
    fake_moldina,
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


def _mode_context(mode: str):
    if mode == "parallel":
        return parallel_capacity()
    import contextlib
    return contextlib.nullcontext()


# ---------------------------------------------------------------------------
# EC1 — a missing binary
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mode", list(MODES))
def test_a_missing_binary_fails_every_ligand_by_name_and_ends_the_progress_file_failed(tmp_path, mode):
    """EC1: "A missing Moldina binary fails every ligand with a named per-ligand error, the
    call fails listing them all, and the run's progress file ends `failed`" — in sequential and
    in parallel mode. The binary path does not exist, so `Popen` raises the operating system's
    own `FileNotFoundError` (R0-23)."""
    runner = make_runner(tmp_path, moldina_path=str(tmp_path / "nonexistent" / "moldina"))
    ligands = make_ligands(tmp_path / "ligands", "lig_a", "lig_b")
    out = tmp_path / "docking_results"
    run_id = f"missing_{mode}"

    with _mode_context(mode):
        with pytest.raises(RuntimeError) as raised:
            dock(runner, ligands, out, run_id=run_id, **MODES[mode])

    message = str(raised.value)
    assert "Moldina execution failed for all ligands" in message, message
    assert "lig_a" in message and "lig_b" in message, message
    progress = read_progress(out, run_id)
    assert progress["status"] == "failed", progress
    assert progress["in_progress"] == [], progress


# ---------------------------------------------------------------------------
# EC1 — one ligand's log cannot be written
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mode", list(MODES))
def test_a_blocked_log_path_fails_that_ligand_only_and_the_run_is_partial(tmp_path, mode):
    """EC1: "A log-write `PermissionError` on one ligand fails that ligand only: the others
    are docked, the result is `status: "partial"` with the failure in `failed_ligands`, and the
    progress file ends `completed` with `failed: 1`." The log path is blocked the way the
    real-data example blocks it: a directory already sits at `<stem>_moldina_output.log`
    (`IsADirectoryError` on Linux, `PermissionError` on Windows — both `OSError`)."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a", "lig_b")
    out = tmp_path / "docking_results"
    (out / "lig_b_moldina_output.log").mkdir(parents=True)
    run_id = f"blocked_{mode}"

    with _mode_context(mode), fake_moldina(FakeMoldina(default=OK)):
        result = dock(runner, ligands, out, run_id=run_id, **MODES[mode])

    if mode == "parallel":
        assert result["workers"] == 2, "parallel mode did not run two workers"
    assert result["status"] == "partial", result
    assert result["run_id"] == run_id
    assert (result["total"], result["successful"], result["failed"]) == (2, 1, 1), result
    assert [r["ligand_id"] for r in result["results"]] == ["lig_a"]
    assert len(result["failed_ligands"]) == 1, result["failed_ligands"]
    failure = result["failed_ligands"][0]
    assert failure["ligand_id"] == "lig_b"
    assert failure["ligand_path"] == str(ligands[1])
    assert failure["error"], failure
    assert len(result["errors"]) == 1 and result["errors"][0].startswith("lig_b"), result["errors"]

    progress = read_progress(out, run_id)
    assert progress["status"] == "completed", progress
    assert progress["failed"] == 1, progress
    assert progress["in_progress"] == [], progress
    assert progress["run_id"] == run_id, progress


# ---------------------------------------------------------------------------
# EC1 — any other exception inside the batch
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mode", list(MODES))
def test_any_other_exception_inside_the_batch_ends_the_progress_file_failed(tmp_path, mode):
    """EC1: "any other exception raised inside the batch ends the progress file `failed`".
    The design lets such an exception propagate, and the snapshot carries its text in
    `error`. Nothing stays at `running`."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a", "lig_b")
    out = tmp_path / "docking_results"
    run_id = f"other_{mode}"

    with _mode_context(mode), fake_moldina(FakeMoldina(behaviours={"lig_b": RAISE_OTHER})):
        with pytest.raises(Exception) as raised:
            dock(runner, ligands, out, run_id=run_id, **MODES[mode])

    assert BOOM in str(raised.value), raised.value
    progress = read_progress(out, run_id)
    assert progress["status"] == "failed", progress
    assert BOOM in progress.get("error", ""), progress
    assert progress["in_progress"] == [], progress


@pytest.mark.parametrize("mode", list(MODES))
def test_a_successful_run_ends_completed_with_no_failures(tmp_path, mode):
    """EC1, the other side: "Nothing stays at `running`" holds for the ordinary run too — it
    ends `completed`, `failed: 0`, and its result is `ok` with an empty `failed_ligands`."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a", "lig_b")
    out = tmp_path / "docking_results"
    run_id = f"clean_{mode}"

    with _mode_context(mode), fake_moldina(FakeMoldina(default=OK)):
        result = dock(runner, ligands, out, run_id=run_id, **MODES[mode])

    assert result["status"] == "ok", result
    assert result["failed_ligands"] == []
    assert result["progress_file"].endswith(f"docking_progress_{run_id}.json"), result["progress_file"]
    progress = read_progress(out, run_id)
    assert progress["status"] == "completed", progress
    assert progress["failed"] == 0, progress
    assert progress["status"] in TERMINAL_STATES


# ---------------------------------------------------------------------------
# EC2 — no poses
# ---------------------------------------------------------------------------

NO_POSES_CASES = [
    (NO_TABLE, "no mode table in Moldina's output"),
    (NO_FILE, "no output file"),
    (EMPTY_FILE, "empty output file"),
]


@pytest.mark.parametrize("behaviour,reason", NO_POSES_CASES, ids=[c[0] for c in NO_POSES_CASES])
def test_exit_zero_without_poses_is_a_named_per_ligand_failure(tmp_path, behaviour, reason):
    """EC2: "Moldina exiting 0 with no parseable mode, or with no non-empty output PDBQT, is a
    per-ligand "no poses produced" error, never a success with `best_affinity: None`." The
    design gives the wording: `"<stem>: no poses produced (<reason>)"` (R0-24)."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a", "lig_b")
    out = tmp_path / "docking_results"

    with fake_moldina(FakeMoldina(behaviours={"lig_b": behaviour})):
        result = dock(runner, ligands, out, run_id=f"noposes_{behaviour}")

    assert result["status"] == "partial", result
    assert [r["ligand_id"] for r in result["results"]] == ["lig_a"], result["results"]
    assert all(r["best_affinity"] is not None for r in result["results"])
    assert all(r["output_path"] for r in result["results"])
    assert [f["ligand_id"] for f in result["failed_ligands"]] == ["lig_b"]
    assert "no poses produced" in result["failed_ligands"][0]["error"]
    assert reason in result["failed_ligands"][0]["error"]
    assert result["errors"] == [f"lig_b: no poses produced ({reason})"], result["errors"]


def test_a_run_where_no_ligand_produced_poses_fails_the_call(tmp_path):
    """EC2 with EC1's "the call fails listing them all": when every ligand exits 0 without
    poses, nothing was docked, so the call raises naming each ligand, and the progress file
    ends `failed`."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a", "lig_b")
    out = tmp_path / "docking_results"

    with fake_moldina(FakeMoldina(behaviours={"lig_a": NO_TABLE, "lig_b": NO_FILE})):
        with pytest.raises(RuntimeError) as raised:
            dock(runner, ligands, out, run_id="noposes_all")

    message = str(raised.value)
    assert "Moldina execution failed for all ligands" in message
    assert "lig_a: no poses produced" in message and "lig_b: no poses produced" in message, message
    assert read_progress(out, "noposes_all")["status"] == "failed"
