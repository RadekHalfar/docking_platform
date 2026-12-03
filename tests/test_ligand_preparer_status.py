"""The ligand batch-status rule, as a pure function.

Host tier: `services.ligand_preparer.status` imports nothing from RDKit or Meeko, so the
rule that decides whether a batch is `ok`, `partial` or `failed` is testable without the
chemistry stack -- the same seam `protein_preparer/naming.py` gives the receptor side.
"""
from __future__ import annotations

import pytest

from services.ligand_preparer.status import batch_status, pose_status, skipped_pose_error


def meeko(ligand_id="benzene"):
    return {"id": ligand_id, "conversion_method": "meeko"}


def openbabel(ligand_id="benzene"):
    return {"id": ligand_id, "conversion_method": "openbabel"}


def provided(ligand_id="ethanol"):
    return {"id": ligand_id, "conversion_method": "provided"}


def failure(ligand="bad.sdf"):
    return {"ligand": ligand, "error": "boom", "tool": "rdkit"}


def test_every_ligand_through_meeko_is_ok():
    assert batch_status([meeko("a"), meeko("b")], [], total=2) == "ok"


def test_a_provided_pdbqt_keeps_the_batch_ok():
    """The caller asked for that file to be used as-is and the entry says so; the partial
    rule is for output the tool degraded, which this is not."""
    assert batch_status([meeko(), provided()], [], total=2) == "ok"


def test_one_failure_among_many_is_partial():
    prepared = [meeko(f"ligand_{index}") for index in range(9)]
    assert batch_status(prepared, [failure()], total=10) == "partial"


def test_an_open_babel_fallback_forces_partial_even_with_no_failures():
    """The batch did not deliver what it was asked for: Meeko was unavailable."""
    assert batch_status([meeko("a"), openbabel("b")], [], total=2) == "partial"


def test_every_ligand_failed_is_failed():
    assert batch_status([], [failure("a.sdf"), failure("b.sdf")], total=2) == "failed"


def test_an_empty_batch_is_failed_not_ok_on_zero_work():
    assert batch_status([], [], total=0) == "failed"


@pytest.mark.parametrize("total", [0, 5])
def test_nothing_prepared_is_never_ok(total):
    assert batch_status([], [], total=total) == "failed"


# ---------------------------------------------------------------------------
# pose_status / skipped_pose_error -- the same rule for convert_docked_poses
# ---------------------------------------------------------------------------

def converted(ligand_id="ethanol"):
    return {"ligand_id": ligand_id, "num_poses": 2, "conversion_method": "meeko"}


def test_a_fully_converted_pose_batch_is_ok():
    assert pose_status([converted("a"), converted("b")], []) == "ok"


def test_one_skipped_pose_file_makes_the_batch_partial():
    """R0-76 on the pose side: a batch that lost a ligand's poses cannot say plain `ok`."""
    assert pose_status([converted("a")], [skipped_pose_error("b", None)]) == "partial"


def test_no_poses_converted_is_failed():
    assert pose_status([], [skipped_pose_error("a", None)]) == "failed"


def test_an_empty_pose_request_is_failed():
    assert pose_status([], []) == "failed"


def test_a_pose_batch_that_fell_back_to_open_babel_is_not_degraded():
    """Unlike ligand preparation, the Open Babel pose path loses only the per-pose
    affinity metadata, not the bond orders that decide whether the file is usable, and the
    entry says which method ran. It is a complete conversion, so it stays `ok`."""
    batch = [converted("a"), {"ligand_id": "b", "conversion_method": "openbabel"}]
    assert pose_status(batch, []) == "ok"


def test_a_missing_output_path_is_named_with_a_reason():
    error = skipped_pose_error("no_path", None)
    assert error["ligand_id"] == "no_path"
    assert "no" in error["error"] and "path" in error["error"]


def test_a_vanished_pose_file_is_named_with_its_path():
    error = skipped_pose_error("lost", "/jobs/7/lost_out.pdbqt")
    assert error["ligand_id"] == "lost"
    assert "/jobs/7/lost_out.pdbqt" in error["error"]


def test_a_nameless_ligand_still_produces_an_error_entry():
    """The id comes from the docking result; a result without one must not vanish."""
    error = skipped_pose_error(None, "/jobs/7/out.pdbqt")
    assert "ligand_id" in error
    assert str(error["error"]).strip()


# ---------------------------------------------------------------------------
# Survivors the stage-close mutation run found
# ---------------------------------------------------------------------------

def test_one_ligand_asked_for_and_one_prepared_is_ok():
    """The commonest batch of all, and no test covered it: two mutants of the `total <= 0`
    guard (`total <= 1`, `total < 0`) survived because every case either had an empty
    `prepared` or more than one ligand."""
    assert batch_status([meeko("ATP")], [], total=1) == "ok"


def test_a_prepared_entry_cannot_make_a_zero_ligand_request_succeed():
    """`total <= 0` is a guard on the *request*, not on the result: nobody asked for work,
    so no entry can turn it into success. The mutant `total < 0` returns `ok` here."""
    assert batch_status([meeko("ATP")], [], total=0) == "failed"


def test_the_no_output_path_reason_says_which_field_is_missing():
    """The message is what a caller reads to find the cause, so it is pinned: a mutant that
    replaced the whole string survived a looser assertion on it."""
    error = skipped_pose_error("no_path", None)

    assert error["error"] == (
        "the docking result carries no output_path, so there is no pose file to convert"
    )
