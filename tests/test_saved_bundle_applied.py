"""A saved bundle takes from the dock's result only the four search numbers it really ran with.

The result file sits in a Job folder every service uid can write, so a name the runner never
reports there (the receptor, a ligand folder) must not overwrite the Parameters the bundle
records.

    python3 -m pytest tests/test_saved_bundle_applied.py -p no:cacheprovider
"""
from __future__ import annotations

import pytest

from tests import harness

ASKED = {"protein_file": "receptor.pdb", "exhaustiveness": 8,
         "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}


def test_a_name_outside_the_search_numbers_in_the_result_is_not_recorded(tmp_path):
    metadata = harness.saved_bundle_metadata(
        tmp_path, parameters=ASKED,
        applied={"exhaustiveness": 16, "protein_file": "planted.pdb", "box_size": [1, 1, 1]})

    assert metadata["parameters"]["protein_file"] == "receptor.pdb"
    assert metadata["parameters"]["box_size"] == [20.0, 20.0, 20.0]
    assert metadata["parameters"]["exhaustiveness"] == 16


def test_a_search_number_that_is_not_a_finite_number_is_not_recorded(tmp_path):
    metadata = harness.saved_bundle_metadata(
        tmp_path, parameters=ASKED, applied={"exhaustiveness": "lots", "population": True, "num_modes": float("nan")})

    assert metadata["parameters"]["exhaustiveness"] == 8
    assert "population" not in metadata["applied"]
    assert "num_modes" not in metadata["applied"]


def test_a_whole_number_too_large_for_a_float_is_not_recorded(tmp_path):
    metadata = harness.saved_bundle_metadata(tmp_path, parameters=ASKED, applied={"exhaustiveness": 10 ** 400})

    assert metadata["parameters"]["exhaustiveness"] == 8


@pytest.mark.parametrize("reported, recorded", [(4242, 4242), (1, 1), ("4242", None), (True, None),
                                                (4.5, None), (0, None), (-1, None)])
def test_only_a_seed_the_result_reports_as_a_whole_number_is_recorded(tmp_path, reported, recorded):
    """The same guard for the seed: a bundle records the seed of the run it saved, and nothing
    a writer of the Job folder could put there instead."""
    metadata = harness.saved_bundle_metadata(tmp_path, parameters=ASKED, applied={}, seed=reported)

    assert metadata.get("seed") == recorded
