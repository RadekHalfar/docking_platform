"""Stage 22 acceptance: the real-data example against RCSB itself (live tier).

    python3 -m pytest tests/acceptance/22/test_stage22_live.py -m integration -p no:cacheprovider

Real-data example: "`search_ligands("urea")` and `download_structures(protein_id="6LU7", ...)`
through the real adapter against RCSB return what they do today: the same candidates and the same
file checksums." "Today" is the reply recorded on 2026-12-18
(`docs/stages/22/rcsb-fixtures/`). Three requests in all, to a free public API.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from stage22_support import md5, recorded_body, recorded_hits

pytestmark = [pytest.mark.acceptance, pytest.mark.integration]

FILES_URL = "https://files.rcsb.org/download"


@pytest.fixture
def downloader(tmp_path):
    from services.rcsb_downloader import RCSBDownloader
    from services.rcsb_downloader.structure_source import RcsbStructureSource

    return RCSBDownloader(cache_dir=str(tmp_path / "cache"), source=RcsbStructureSource())


def test_search_ligands_urea_through_the_real_adapter_gives_todays_candidates(downloader):
    candidates = downloader.search_ligands("urea")

    assert [c["component_id"] for c in candidates] == [i for i, _ in recorded_hits("urea")], (
        "RCSB's hits for 'urea' changed since 2026-12-18 or the adapter changed them; "
        "re-record docs/stages/22/rcsb-fixtures/search_urea.json if RCSB did")
    assert candidates[0] == {"component_id": "URE", "name": "URE", "score": 1.0}


def test_download_structures_6lu7_through_the_real_adapter_gives_todays_checksum(downloader, tmp_path):
    result = downloader.download_structures(protein_id="6LU7", save_dir=str(tmp_path / "data"))

    assert result["status"] == "ok", result
    assert result["sources"]["protein"] == f"{FILES_URL}/6LU7.pdb"
    assert result["checksums"]["protein"] == md5(recorded_body("6LU7.pdb")), (
        "6LU7.pdb differs from the 2026-12-18 recording; RCSB remediated the entry or the adapter "
        "changed the body")
    assert Path(result["protein_path"]).read_bytes() == recorded_body("6LU7.pdb")
