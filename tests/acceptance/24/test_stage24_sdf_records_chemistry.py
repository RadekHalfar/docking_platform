"""Stage 24, EC4 with the real chemistry: RDKit's own supplier drops the record it cannot read,
so the count of what it dropped and the ids of what follows are read here through
`services.ligand_preparer.LigandPreparer` itself.

Chemistry tier (RDKit, Meeko, dimorphite-dl), skipped on the host; run in the ligand-preparer
test image with `--fail-on-skip`, as CLAUDE.md's chemistry command does:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-ligand-preparer-test:<tag> python -m pytest \
      tests/acceptance/24/test_stage24_sdf_records_chemistry.py -p no:cacheprovider --fail-on-skip

This file joins the CI `chemistry` job and CLAUDE.md's chemistry command in the build.
"""

from __future__ import annotations

import pytest

pytest.importorskip("rdkit")
pytest.importorskip("meeko")

from stage24_support import check_one_unreadable_record  # noqa: E402

from tests import harness  # noqa: E402

pytestmark = pytest.mark.acceptance


@pytest.fixture
def preparer(tmp_path):
    from services.ligand_preparer import LigandPreparer

    return LigandPreparer(cache_dir=str(tmp_path / "cache"))


def _prepare(preparer, tmp_path, path):
    return preparer.prepare_ligands([str(path)], str(tmp_path / "prepared"))


def test_rdkit_drops_the_second_record_and_the_third_keeps_its_position(preparer, tmp_path):
    """EC4, with the real supplier: "two prepared ligands with ids `<stem>_1` and `<stem>_3`",
    "one `errors` entry naming the file and record 2", "`status: "partial"`"."""
    path = harness.sdf_with_unreadable_record(tmp_path / "inputs" / "three.sdf", records=3, bad=2)

    result = _prepare(preparer, tmp_path, path)

    check_one_unreadable_record(result, "three", path)


def test_the_builders_bad_record_really_is_unreadable_to_rdkit(tmp_path):
    """The fixture itself: RDKit's supplier yields `None` for record 2 and molecules for 1 and
    3, so the check above is about the preparer and not about a broken builder."""
    from rdkit import Chem

    path = harness.sdf_with_unreadable_record(tmp_path / "inputs" / "three.sdf", records=3, bad=2)

    records = list(Chem.SDMolSupplier(str(path), removeHs=False))

    assert len(records) == 3, records
    assert records[1] is None
    assert records[0] is not None and records[2] is not None


def test_a_clean_file_reads_as_it_did_before(preparer, tmp_path):
    """EC4 and fork 1(a): a file with no bad record keeps its ids, its indexes and `ok`."""
    path = harness.sdf_with_unreadable_record(tmp_path / "inputs" / "clean.sdf", records=3, bad=0)

    result = _prepare(preparer, tmp_path, path)

    assert [entry["id"] for entry in result["prepared_ligands"]] == ["clean_1", "clean_2", "clean_3"]
    assert [entry["molecule_index"] for entry in result["prepared_ligands"]] == [1, 2, 3]
    assert result["errors"] == [] and result["status"] == "ok"


def test_a_file_of_only_unreadable_records_still_fails_with_its_message(preparer, tmp_path):
    """EC4: "An SDF whose every record is unreadable still fails as today (`No valid molecules
    in …`)"."""
    path = harness.sdf_with_unreadable_record(tmp_path / "inputs" / "all_bad.sdf", records=2, bad="all")

    result = _prepare(preparer, tmp_path, path)

    assert result["prepared_ligands"] == [] and result["status"] == "failed"
    assert any(f"No valid molecules in {path}" in (entry.get("error") or "")
               for entry in result["errors"]), result["errors"]
