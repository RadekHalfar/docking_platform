"""The ligand batch-status rule, as a pure function.

Host tier: `services.ligand_preparer.status` imports nothing from RDKit or Meeko, so the
rule that decides whether a batch is `ok`, `partial` or `failed` is testable without the
chemistry stack -- the same seam `protein_preparer/naming.py` gives the receptor side.
"""
from __future__ import annotations

import pytest

from services.ligand_preparer.status import batch_status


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
