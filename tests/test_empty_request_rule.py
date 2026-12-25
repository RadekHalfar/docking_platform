"""The one rule for a request with nothing in it: a `failed` carrying one entry that names the
missing input, the same shape in every Tool service (`common/batch_status.empty_request_entry`)."""

from __future__ import annotations

import pytest

from common.batch_status import empty_request_entry
from services.ligand_preparer.status import empty_request_error


@pytest.mark.parametrize("arguments, verb, expected", [
    (["ligand_paths"], "prepare", "nothing to prepare: ligand_paths is empty"),
    (["pose_results"], "convert", "nothing to convert: pose_results is empty"),
    (["protein_id", "ligand_ids"], "download",
     "nothing to download: protein_id and ligand_ids are empty"),
])
def test_the_entry_names_the_missing_inputs_and_what_was_asked_for(arguments, verb, expected):
    assert empty_request_entry(arguments, verb) == {"tool": "request", "error": expected}


def test_every_entry_is_marked_as_being_about_the_request_itself():
    """A caller tells a per-item failure from a refused request by `tool: "request"`."""
    assert empty_request_entry(["protein_paths"], "prepare")["tool"] == "request"


@pytest.mark.parametrize("argument, verb, expected", [
    ("ligand_paths", "prepare", "nothing to prepare: ligand_paths is empty"),
    ("pose_results", "convert", "nothing to convert: pose_results is empty"),
])
def test_the_ligand_tools_name_what_each_of_them_would_have_done(argument, verb, expected):
    """The two ligand Tools reach the rule through their own helper, which must carry the verb
    the caller reads (`prepare_ligands` prepares, `convert_docked_poses` converts)."""
    assert empty_request_error(argument, verb) == [{"tool": "request", "error": expected}]
