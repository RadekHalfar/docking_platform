"""Stage 24, EC4: every SDF record RDKit cannot read gets one `errors` entry carrying its
position in the file, and the records after it keep their ids
(`.scratch/r11-findings/issues/08`).

Host tier: the stand-in ligand preparer (`harness.stubbed_ligand_preparer`), whose reader
reports an unreadable record the way RDKit's supplier does; the chemistry tier runs the same
promise through RDKit (`test_stage24_sdf_records_chemistry.py`).

    python3 -m pytest tests/acceptance/24/test_stage24_sdf_records.py -p no:cacheprovider
"""

from __future__ import annotations

import pytest
from stage24_support import check_one_unreadable_record

from tests import harness

pytestmark = pytest.mark.acceptance


@pytest.fixture
def preparer(tmp_path):
    return harness.stubbed_ligand_preparer(tmp_path / "cache")


def _prepare(preparer, tmp_path, path):
    return preparer.prepare_ligands([str(path)], str(tmp_path / "prepared"))


def test_the_record_after_an_unreadable_one_keeps_its_file_position(preparer, tmp_path):
    """EC4: the three-record file whose second record RDKit cannot read gives ids `<stem>_1`
    and `<stem>_3`, one error naming the file and record 2, and `status: "partial"` (today:
    ids `_1` and `_2`, `errors: []` and `ok`)."""
    path = harness.sdf_with_unreadable_record(tmp_path / "inputs" / "three.sdf", records=3, bad=2)

    result = _prepare(preparer, tmp_path, path)

    check_one_unreadable_record(result, "three", path)


def test_a_file_with_no_bad_record_reads_exactly_as_before(preparer, tmp_path):
    """EC4 and fork 1(a): "A file with no bad record reads the same as before" — the positions
    and the parsed records agree, so nothing changes for a clean file."""
    path = harness.sdf_with_unreadable_record(tmp_path / "inputs" / "clean.sdf", records=3, bad=0)

    result = _prepare(preparer, tmp_path, path)

    assert [entry["id"] for entry in result["prepared_ligands"]] == ["clean_1", "clean_2", "clean_3"]
    assert [entry["molecule_index"] for entry in result["prepared_ligands"]] == [1, 2, 3]
    assert result["errors"] == []
    assert result["status"] == "ok"


def test_a_bad_first_record_leaves_the_others_at_positions_two_and_three(preparer, tmp_path):
    """EC4, the other end of the file: the ids name the records they came from wherever the
    unreadable one sits."""
    path = harness.sdf_with_unreadable_record(tmp_path / "inputs" / "first.sdf", records=3, bad=1)

    result = _prepare(preparer, tmp_path, path)

    assert [entry["id"] for entry in result["prepared_ligands"]] == ["first_2", "first_3"]
    assert [entry["molecule_index"] for entry in result["prepared_ligands"]] == [2, 3]
    assert len(result["errors"]) == 1
    assert result["status"] == "partial"


def test_two_records_one_of_them_unreadable_keep_the_position_in_the_id(preparer, tmp_path):
    """EC4's second shape in the issue: a two-record file with one bad record must not be read
    as a single-molecule file that takes the file's stem as its id."""
    path = harness.sdf_with_unreadable_record(tmp_path / "inputs" / "two.sdf", records=2, bad=2)

    result = _prepare(preparer, tmp_path, path)

    assert [entry["id"] for entry in result["prepared_ligands"]] == ["two_1"]
    assert result["prepared_ligands"][0]["molecule_count"] == 2
    assert len(result["errors"]) == 1
    assert result["status"] == "partial"


def test_a_file_whose_every_record_is_unreadable_still_fails_as_today(preparer, tmp_path):
    """EC4: "An SDF whose every record is unreadable still fails as today (`No valid molecules
    in …`)" — the typed failure naming the file, reported in `errors`, nothing prepared."""
    path = harness.sdf_with_unreadable_record(tmp_path / "inputs" / "all_bad.sdf", records=2, bad="all")

    result = _prepare(preparer, tmp_path, path)

    assert result["prepared_ligands"] == []
    assert result["status"] == "failed"
    assert any(f"No valid molecules in {path}" in (entry.get("error") or "")
               for entry in result["errors"]), result["errors"]


def test_the_counts_in_the_reply_match_the_entries(preparer, tmp_path):
    """Q1 for EC4: the reply's own bookkeeping agrees with what it lists, so a reader of
    `successful`/`failed` sees the lost record too."""
    path = harness.sdf_with_unreadable_record(tmp_path / "inputs" / "three.sdf", records=3, bad=2)

    result = _prepare(preparer, tmp_path, path)

    assert result["successful"] == len(result["prepared_ligands"]) == 2
    assert result["failed"] == len(result["errors"]) == 1
    assert result["total_ligands"] == 2
