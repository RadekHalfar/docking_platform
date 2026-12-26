"""`convert_docked_poses`' error entries against the ligand-preparer contract.

The entries are built by `services.ligand_preparer.status`, which needs no RDKit, so the
producer's real output is checked here on the host rather than only through hand-written
examples.

    python3 -m pytest tests/test_pose_error_contract.py -p no:cacheprovider
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from services.ligand_preparer.status import empty_request_error, unwritable_format_error

SCHEMA = Path(__file__).resolve().parent.parent / "contracts/ligand-preparer/ligand-preparer.v1.schema.json"


def _reply_errors(reply: dict) -> list[str]:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    validator = Draft202012Validator({"$schema": schema["$schema"], "$defs": schema["$defs"],
                                      "$ref": "#/$defs/convert_docked_poses"})
    return [error.message for error in validator.iter_errors(reply)]


@pytest.mark.parametrize("errors", [
    [unwritable_format_error("pdbqt", ("sdf", "pdb", "mol2"))],
    empty_request_error("pose_results", "convert"),
], ids=["unwritable format", "empty request"])
def test_a_failed_conversion_reply_meets_the_contract(errors):
    assert _reply_errors({"converted": [], "errors": errors, "status": "failed"}) == []
