"""Stage 4 acceptance — a truncated or wrong RCSB download never becomes a result or a
permanent cache hit (exit criteria 6, 7 and 8; Q1).

Host tier: the downloader is built with the `requests`-shaped stand-in of `stage4_support`
through its own seam (`RCSBDownloader(http=...)`); the stand-in's bodies are the real files
committed under `tests/golden/` and the real 404 page's shape (measured with curl on 2026-12-03). The `rcsb-downloader` server is built by
`harness.tool_server` and driven through Flask's test client with the shared secret.

    python3 -m pytest tests/acceptance/4 -p no:cacheprovider
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from stage4_support import (
    GOOD_CIF,
    GOOD_PDB,
    GOOD_SDF,
    HTML_404,
    SMALL_SDF,
    FakeRCSB,
    fake_rcsb,
    files_in,
    leftovers,
    rcsb_http,
    truncated_cif,
    truncated_pdb,
    truncated_sdf,
)

from tests import harness

pytestmark = pytest.mark.acceptance


def _downloader(tmp_path: Path):
    from services.rcsb_downloader import RCSBDownloader

    return RCSBDownloader(cache_dir=str(tmp_path / "cache"), http=rcsb_http())


def _good_files() -> dict:
    return {
        "HEM_ideal.sdf": (200, GOOD_SDF, "text/plain"),
        "URE_ideal.sdf": (200, SMALL_SDF, "text/plain"),
        "1HSG.pdb": (200, GOOD_PDB, "text/plain"),
        "6LU7.cif": (200, GOOD_CIF, "text/plain"),
    }


# ---------------------------------------------------------------------------
# EC6 — the body rules
# ---------------------------------------------------------------------------

BAD_BODIES = {
    "empty_sdf": ("sdf", b"", "empty"),
    "html_sdf": ("sdf", HTML_404, "html"),
    "truncated_sdf": ("sdf", truncated_sdf(), "truncated"),
    "empty_pdb": ("pdb", b"", "empty"),
    "truncated_pdb": ("pdb", truncated_pdb(), "truncated"),
    "html_cif": ("cif", HTML_404, "html"),
    "truncated_cif": ("cif", truncated_cif(), "truncated"),
}
GOOD_BODIES = {
    "sdf": GOOD_SDF,
    "pdb": GOOD_PDB,
    "cif": GOOD_CIF,
}


@pytest.mark.parametrize("case", list(BAD_BODIES))
def test_validate_structure_body_names_the_reason_a_body_is_not_a_structure(case):
    """EC6: "An empty, HTML, or truncated body (an SDF without `M  END`, a PDB without its
    final `END` record, an mmCIF that does not start with `data_` or end with `#`) is a
    download failure". The design's seam is module-level
    `validate_structure_body(content, file_format)` raising
    `InvalidStructureBody(RuntimeError)` with the reason (`empty`, `html`, `truncated: ...`)."""
    from services.rcsb_downloader import InvalidStructureBody, validate_structure_body

    assert issubclass(InvalidStructureBody, RuntimeError)
    file_format, body, reason = BAD_BODIES[case]

    with pytest.raises(InvalidStructureBody) as raised:
        validate_structure_body(body, file_format)

    assert reason in str(raised.value), (case, str(raised.value))


def test_an_mmcif_without_its_data_header_is_also_refused():
    """EC6 lists "an mmCIF that does not start with `data_`" beside the truncation rules. The
    design's reason vocabulary (`empty`, `html`, `truncated: ...`) has no word for a wrong
    header, so this asserts the refusal and a reason, not which word it uses."""
    from services.rcsb_downloader import InvalidStructureBody, validate_structure_body

    with pytest.raises(InvalidStructureBody) as raised:
        validate_structure_body(b"loop_\n_atom_site.id\n1\n#\n", "cif")

    assert str(raised.value).strip(), "the refusal carries no reason"


@pytest.mark.parametrize("file_format", list(GOOD_BODIES))
def test_validate_structure_body_accepts_todays_real_rcsb_bodies(file_format):
    """EC6, the other side: the real committed `HEM_ideal.sdf`, `6LU7.cif` and a complete PDB
    pass. A rule that rejected a good body would break every download."""
    from services.rcsb_downloader import validate_structure_body

    assert validate_structure_body(GOOD_BODIES[file_format], file_format) is None


@pytest.mark.parametrize("case", ["empty_sdf", "html_sdf", "truncated_sdf"])
def test_a_bad_ligand_body_is_never_written_to_save_dir_or_the_cache(tmp_path, case):
    """EC6: a bad body "is never written to `save_dir` or the cache; after a simulated
    truncation the next call downloads again" — nothing is left behind for a later call to
    serve."""
    from services.rcsb_downloader import InvalidStructureBody

    _, body, _ = BAD_BODIES[case]
    downloader = _downloader(tmp_path)
    save_dir = tmp_path / "data"
    fake = FakeRCSB(files={"HEM_ideal.sdf": (200, body, "text/plain")})

    with fake_rcsb(fake):
        with pytest.raises(InvalidStructureBody):
            downloader.download_ligand("HEM", str(save_dir), "sdf")

        assert leftovers(save_dir) == [], files_in(save_dir)
        assert files_in(tmp_path / "cache") == [], files_in(tmp_path / "cache")

        fake.files = _good_files()
        result = downloader.download_ligand("HEM", str(save_dir), "sdf")

    assert result["cached"] is False, result
    assert Path(result["file_path"]).read_bytes() == GOOD_SDF
    assert fake.gets_of("HEM_ideal.sdf") == 2, fake.gets


def test_a_bad_protein_body_is_never_written_to_save_dir_or_the_cache(tmp_path):
    """EC6 for the protein path: a truncated PDB (no final `END` record) is a download
    failure, leaves no file, and the next call downloads again."""
    from services.rcsb_downloader import InvalidStructureBody

    downloader = _downloader(tmp_path)
    save_dir = tmp_path / "data"
    fake = FakeRCSB(files={"1HSG.pdb": (200, truncated_pdb(), "text/plain")})

    with fake_rcsb(fake):
        with pytest.raises(InvalidStructureBody):
            downloader.download_protein("1HSG", str(save_dir), "pdb")

        assert leftovers(save_dir) == [], files_in(save_dir)
        assert files_in(tmp_path / "cache") == [], files_in(tmp_path / "cache")

        fake.files = _good_files()
        result = downloader.download_protein("1HSG", str(save_dir), "pdb")

    assert Path(result["file_path"]).read_bytes() == GOOD_PDB


def test_a_cached_file_that_fails_the_check_is_not_served_and_is_replaced(tmp_path):
    """EC6: "A file already in the cache that fails the same check is not served and is
    replaced by a fresh download." This is the cache-poisoning defect R0-28: a truncated cache
    entry was a permanent hit."""
    downloader = _downloader(tmp_path)
    save_dir = tmp_path / "data"
    cached = tmp_path / "cache" / "HEM.sdf"
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(truncated_sdf())
    fake = FakeRCSB(files=_good_files())

    with fake_rcsb(fake):
        result = downloader.download_ligand("HEM", str(save_dir), "sdf")

    assert result["cached"] is False, result
    assert Path(result["file_path"]).read_bytes() == GOOD_SDF
    assert cached.read_bytes() == GOOD_SDF, "the bad cache entry was not replaced"
    assert fake.gets_of("HEM_ideal.sdf") == 1, fake.gets


def test_a_good_cached_file_is_still_served_without_a_download(tmp_path):
    """EC6, the other side: a sound cache entry is still a hit — the fix must not turn the
    cache off."""
    downloader = _downloader(tmp_path)
    save_dir = tmp_path / "data"
    fake = FakeRCSB(files=_good_files())

    with fake_rcsb(fake):
        first = downloader.download_ligand("HEM", str(save_dir), "sdf")
        second = downloader.download_ligand("HEM", str(save_dir), "sdf")

    assert first["cached"] is False and second["cached"] is True, (first, second)
    assert fake.gets_of("HEM_ideal.sdf") == 1, fake.gets
    assert Path(second["file_path"]).read_bytes() == GOOD_SDF


def _replace_failing_in(folder: Path):
    """`os.replace` as if the machine died while publishing a file into *folder*."""
    real_replace = os.replace

    def _failing_replace(src, dst, *args, **kwargs):
        if Path(dst).parent == Path(folder):
            raise OSError(5, "simulated interruption")
        return real_replace(src, dst, *args, **kwargs)

    return patch("os.replace", _failing_replace)


def test_a_save_dir_write_interrupted_mid_file_leaves_nothing_and_fails_the_call(tmp_path):
    """EC6: "A write interrupted mid-file leaves neither a partial file at the final path nor a
    temporary file behind." The interruption is `os.replace` failing, which is the moment the
    design's `_write_atomically` publishes the file; a download that could not be published is
    a failure, never a success pointing at a missing or partial file. Either the operating
    system's `OSError` or a `RuntimeError` the service converted it into is a pass."""
    downloader = _downloader(tmp_path)
    save_dir = tmp_path / "data"

    with fake_rcsb(FakeRCSB(files=_good_files())), _replace_failing_in(save_dir):
        with pytest.raises((OSError, RuntimeError)):
            downloader.download_ligand("HEM", str(save_dir), "sdf")

    assert leftovers(save_dir) == [], files_in(save_dir)


def test_a_cache_write_interrupted_mid_file_leaves_nothing_in_the_cache(tmp_path):
    """EC6 for the cache copy: an interrupted cache write leaves neither a partial entry nor a
    temporary file, so no later call can serve a half-written file. Whether the call itself
    fails is the implementation's choice — what must not happen is a leftover."""
    downloader = _downloader(tmp_path)
    save_dir = tmp_path / "data"
    cache_dir = tmp_path / "cache"

    with fake_rcsb(FakeRCSB(files=_good_files())), _replace_failing_in(cache_dir):
        with contextlib.suppress(Exception):
            downloader.download_ligand("HEM", str(save_dir), "sdf")

    assert leftovers(cache_dir) == [], files_in(cache_dir)


# ---------------------------------------------------------------------------
# EC7 — max_results
# ---------------------------------------------------------------------------

HITS = ["URE", "URX", "A1I98", "UR1", "UR2", "UR3", "UR4", "UR5"]


def test_a_float_max_results_returns_the_same_five_candidates_fresh_and_cached(tmp_path):
    """EC7: "`search_ligands(name, max_results=5.0)` returns the same five candidates on the
    first call and on the identical cached call". The defect R0-29 was the cached path slicing
    with the raw value, so a float sliced differently (or raised)."""
    downloader = _downloader(tmp_path)
    fake = FakeRCSB(hits=HITS)

    with fake_rcsb(fake):
        first = downloader.search_ligands("urea", max_results=5.0)
        second = downloader.search_ligands("urea", max_results=5.0)

    assert len(first) == 5, first
    assert [c["component_id"] for c in first] == HITS[:5], first
    assert first == second, (first, second)
    assert len(fake.posts) >= 1 and len(fake.posts) <= 2, fake.posts


@pytest.mark.parametrize("value", ["5", 5, 5.9])
def test_other_numeric_max_results_values_are_coerced_the_same_way(tmp_path, value):
    """EC7 and the design: "`int(float(x))` clamped to 1–50, `None` → 10" — an int, a numeric
    string and a float all mean five."""
    downloader = _downloader(tmp_path)

    with fake_rcsb(FakeRCSB(hits=HITS)):
        assert len(downloader.search_ligands("urea", max_results=value)) == 5


@pytest.mark.parametrize("value", ["five", object(), [5]])
def test_a_non_numeric_max_results_is_a_value_error_fresh_and_cached(tmp_path, value):
    """EC7: "a non-numeric `max_results` is a `ValueError` on both" — the fresh call and the
    identical cached call."""
    downloader = _downloader(tmp_path)

    with fake_rcsb(FakeRCSB(hits=HITS)):
        with pytest.raises(ValueError):
            downloader.search_ligands("urea", max_results=value)

        assert len(downloader.search_ligands("urea")) == len(HITS[:10])

        with pytest.raises(ValueError):
            downloader.search_ligands("urea", max_results=value)


def test_max_results_none_means_ten(tmp_path):
    """EC7's documented default, on the cached path too: `None` → 10."""
    downloader = _downloader(tmp_path)
    many = [f"L{index:03d}" for index in range(30)]

    with fake_rcsb(FakeRCSB(hits=many)):
        first = downloader.search_ligands("urea", max_results=None)
        cached = downloader.search_ligands("urea", max_results=None)

    assert len(first) == 10 and len(cached) == 10, (len(first), len(cached))


# ---------------------------------------------------------------------------
# EC8 — the name fallback
# ---------------------------------------------------------------------------

def test_urea_resolves_to_ure_through_the_search_after_a_not_found(tmp_path):
    """EC8: "With `enable_name_resolution: true`, `"urea"` downloads `URE` (the search's top
    hit) instead of failing as `UREA`, and the result's `name_resolutions` lists
    `{"query": "urea", "component_id": "URE", "via": "search_after_not_found"}`." The defect
    R0-30: `"urea"` is four characters, so it is taken for a component id and never searched."""
    downloader = _downloader(tmp_path)
    save_dir = tmp_path / "data"
    fake = FakeRCSB(files=_good_files(), hits=HITS)

    with fake_rcsb(fake):
        result = downloader.download_structures(
            ligand_ids=["urea"], enable_name_resolution=True, save_dir=str(save_dir),
        )

    assert result["failed_ligands"] == [], result["failed_ligands"]
    assert len(result["ligand_paths"]) == 1, result
    assert Path(result["ligand_paths"][0]).name == "URE.sdf", result["ligand_paths"]
    assert result["name_resolutions"] == [
        {"query": "urea", "component_id": "URE", "via": "search_after_not_found"}
    ], result["name_resolutions"]
    assert result["status"] in {"ok", "partial"}, result


def test_with_name_resolution_off_urea_fails_and_the_error_says_so(tmp_path):
    """EC8: "With name resolution off, `"urea"` still fails as not found, and the error says
    that name resolution is off." No search call is made."""
    downloader = _downloader(tmp_path)
    save_dir = tmp_path / "data"
    fake = FakeRCSB(files=_good_files(), hits=HITS)

    with fake_rcsb(fake):
        result = downloader.download_structures(
            ligand_ids=["urea"], enable_name_resolution=False, save_dir=str(save_dir),
        )

    assert result["ligand_paths"] == [], result
    assert len(result["failed_ligands"]) == 1, result["failed_ligands"]
    failure = result["failed_ligands"][0]
    assert failure["ligand_id"].upper() == "UREA", failure
    assert "name resolution is off" in failure["error"], failure
    assert "enable_name_resolution" in failure["error"], failure
    assert result["name_resolutions"] == [], result["name_resolutions"]
    assert fake.posts == [], "the search was called although name resolution is off"


def test_a_name_resolved_up_front_is_recorded_as_via_search(tmp_path):
    """EC8 and the design: "A name resolved up front (not id-shaped) is recorded with
    `via: "search"`" — the two routes are distinguishable in the result."""
    downloader = _downloader(tmp_path)
    save_dir = tmp_path / "data"
    fake = FakeRCSB(files=_good_files(), hits=["HEM", "HEC"])

    with fake_rcsb(fake):
        result = downloader.download_structures(
            ligand_ids=["protoporphyrin"], enable_name_resolution=True, save_dir=str(save_dir),
        )

    assert result["name_resolutions"] == [
        {"query": "protoporphyrin", "component_id": "HEM", "via": "search"}
    ], result["name_resolutions"]
    assert [Path(path).name for path in result["ligand_paths"]] == ["HEM.sdf"], result


def test_a_plain_component_id_download_records_no_resolution(tmp_path):
    """EC8's default shape: `name_resolutions` is "always present, `[]` when none", so a
    consumer can read it without a key check."""
    downloader = _downloader(tmp_path)
    save_dir = tmp_path / "data"

    with fake_rcsb(FakeRCSB(files=_good_files(), hits=HITS)):
        result = downloader.download_structures(
            ligand_ids=["HEM"], enable_name_resolution=True, save_dir=str(save_dir),
        )

    assert result["name_resolutions"] == [], result
    assert [Path(path).name for path in result["ligand_paths"]] == ["HEM.sdf"], result


def test_an_unresolvable_name_still_fails_as_not_found(tmp_path):
    """EC8's edge: with resolution on and no search hit at all, the ligand fails — the
    fallback must not invent a component id. `LigandNotFound(RuntimeError)` is the typed error
    the design names for a 404."""
    from services.rcsb_downloader import LigandNotFound

    assert issubclass(LigandNotFound, RuntimeError)
    downloader = _downloader(tmp_path)
    save_dir = tmp_path / "data"

    with fake_rcsb(FakeRCSB(files=_good_files(), hits=[])):
        result = downloader.download_structures(
            ligand_ids=["zzzz"], enable_name_resolution=True, save_dir=str(save_dir),
        )

    assert result["ligand_paths"] == [], result
    assert len(result["failed_ligands"]) == 1, result["failed_ligands"]
    assert "not found" in result["failed_ligands"][0]["error"].lower(), result["failed_ligands"]


def test_a_404_on_a_plain_component_id_raises_ligand_not_found(tmp_path):
    """EC8 at the download seam: "`download_ligand` raises `LigandNotFound(RuntimeError)` on a
    404 (its message is unchanged)", and the real 404 body (HTML) is never written."""
    from services.rcsb_downloader import LigandNotFound

    downloader = _downloader(tmp_path)
    save_dir = tmp_path / "data"

    with fake_rcsb(FakeRCSB(files=_good_files())):
        with pytest.raises(LigandNotFound) as raised:
            downloader.download_ligand("ZZZZ", str(save_dir), "sdf")

    assert "not found" in str(raised.value).lower(), raised.value
    assert leftovers(save_dir) == [], files_in(save_dir)
    assert files_in(tmp_path / "cache") == [], files_in(tmp_path / "cache")


def test_download_structures_declares_its_new_result_field(tmp_path):
    """The design's Files table: "`services/rcsb_downloader/server.py`: the `returns` map gains
    `name_resolutions` and `failed_ligands`", so a consumer reading `tools/list` sees them."""
    server = harness.tool_server("rcsb_downloader", tmp_path)
    server.setup_tools()
    reply = server.app.test_client().post(
        "/mcp", json={"jsonrpc": "2.0", "id": "l", "method": "tools/list"},
        headers=harness.auth_headers()).get_json()

    tool = next(t for t in reply["result"]["tools"] if t["name"] == "download_structures")
    assert "name_resolutions" in tool["returns"], tool["returns"]
    assert "failed_ligands" in tool["returns"], tool["returns"]
