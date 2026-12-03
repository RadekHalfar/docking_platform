"""Stage 4 acceptance — the stage's real-data example against the real RCSB
(exit criteria 6 and 8).

Live tier (`-m integration`): two calls' worth of traffic, no LLM, no paid provider:

    python3 -m pytest tests/acceptance/4/test_stage4_rcsb_live.py -m integration -p no:cacheprovider

The stage file's real-data example: "Against the real RCSB (integration tier, one call each):
`download_structures(ligand_ids=["urea"], enable_name_resolution=true)` returns `URE`."
The design's research finding 5 measured today's RCSB: a missing ideal file answers HTTP 404
with a ~1.2 kB HTML page, `HEM_ideal.sdf` is `text/plain` ending `M  END` / `$$$$`, and the
search resolves `"urea"` to `URE`.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = [pytest.mark.acceptance, pytest.mark.integration]


@pytest.fixture
def downloader(tmp_path):
    from services.rcsb_downloader import RCSBDownloader

    return RCSBDownloader(cache_dir=str(tmp_path / "cache"))


def test_urea_resolves_to_ure_against_the_real_rcsb(downloader, tmp_path):
    """EC8's real-data run: `"urea"` is id-shaped and has no ideal file, so the download 404s
    and the search's top hit `URE` is downloaded instead, recorded in `name_resolutions` with
    `via: "search_after_not_found"`."""
    result = downloader.download_structures(
        ligand_ids=["urea"], enable_name_resolution=True, save_dir=str(tmp_path / "data"),
    )

    assert result["failed_ligands"] == [], result["failed_ligands"]
    assert [Path(path).name for path in result["ligand_paths"]] == ["URE.sdf"], result
    assert result["name_resolutions"] == [
        {"query": "urea", "component_id": "URE", "via": "search_after_not_found"}
    ], result["name_resolutions"]
    body = Path(result["ligand_paths"][0]).read_bytes()
    assert b"M  END" in body, body[-200:]


def test_a_real_good_ligand_body_passes_validation_and_caches(downloader, tmp_path):
    """EC6 against the real service: today's `HEM_ideal.sdf` is a sound body, so it is written,
    cached, and served from the cache on the second call without a second request."""
    from services.rcsb_downloader import validate_structure_body

    save_dir = tmp_path / "data"
    first = downloader.download_ligand("HEM", str(save_dir), "sdf")
    second = downloader.download_ligand("HEM", str(save_dir), "sdf")

    assert first["cached"] is False and second["cached"] is True, (first, second)
    body = Path(first["file_path"]).read_bytes()
    validate_structure_body(body, "sdf")
    assert b"M  END" in body
    assert first["checksum"] == second["checksum"], (first, second)
