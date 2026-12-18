"""Stage 22 acceptance: the downloader on the `StructureSource` port, offline (exit criterion 3 and
the real-data example's fake half; Q1, Q4, Q6).

Host tier. Every check builds `RCSBDownloader(cache_dir, source=...)` on `FakeStructureSource`
(through `harness.fake_structure_source`, fed from the recorded RCSB replies or from the bodies a
check needs). The suite's own guard (`tests/suite_plugin.py`) fails the session on any socket
connect in this tier, so a check that reached the network could not pass unnoticed.

    python3 -m pytest tests/acceptance/22 -p no:cacheprovider
"""

from __future__ import annotations

import inspect
import socket
from pathlib import Path

import pytest
import requests
from stage22_support import LIGANDS_URL, SMALL_SDF, md5, recorded_body, recorded_hits

from tests import harness

pytestmark = pytest.mark.acceptance

FILES_URL = "https://files.rcsb.org/download"
HINT = "; name resolution is off (enable_name_resolution or search_ligands)"


def _downloader(cache: Path, source):
    from services.rcsb_downloader import RCSBDownloader

    return RCSBDownloader(cache_dir=str(cache), source=source)


def _recorded():
    return harness.fake_structure_source(**harness.structure_source_fixtures())


def _error(kind: str, key: str):
    return harness.structure_source_error(kind, f"https://rcsb.test/{key}")


def _files(folder: Path) -> list:
    return sorted(p.name for p in Path(folder).rglob("*") if p.is_file()) if Path(folder).exists() else []


def _mcp_tool_error():
    from common.tool_errors import MCPToolError

    return MCPToolError


# ---------------------------------------------------------------------------
# The real-data example, fake half
# ---------------------------------------------------------------------------

def test_the_real_data_example_through_the_fake_returns_the_recorded_replies_with_sockets_blocked(tmp_path):
    """Real-data example: "The same calls through the fake return the recorded fixtures, in a test
    with sockets blocked." `search_ligands("urea")` gives RCSB's recorded candidates and
    `download_structures(protein_id="6LU7")` delivers the recorded file, with today's reply shape."""
    assert socket.socket.connect.__module__ == "tests.suite_plugin", (
        "the suite's socket guard is not installed: run this check in the host tier (no -m tier)")
    downloader = _downloader(tmp_path / "cache", _recorded())
    save_dir = tmp_path / "data"

    candidates = downloader.search_ligands("urea")
    result = downloader.download_structures(protein_id="6LU7", save_dir=str(save_dir))

    assert candidates == [{"component_id": i, "name": i, "score": s} for i, s in recorded_hits("urea")][:10]
    assert Path(result["protein_path"]).read_bytes() == recorded_body("6LU7.pdb")
    assert result["checksums"]["protein"] == md5(recorded_body("6LU7.pdb"))
    assert result["sources"]["protein"] == f"{FILES_URL}/6LU7.pdb"
    assert (result["status"], result["ligand_paths"], result["failed_ligands"]) == ("ok", [], [])


def test_the_downloader_takes_source_and_http_by_keyword():
    """Public interface: `RCSBDownloader(cache_dir=None, *, source=None, http=None)`."""
    from services.rcsb_downloader import RCSBDownloader

    parameters = inspect.signature(RCSBDownloader).parameters
    for name in ("source", "http"):
        assert parameters[name].kind is inspect.Parameter.KEYWORD_ONLY, name
        assert parameters[name].default is None, name


# ---------------------------------------------------------------------------
# Cache hit and cache miss
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["ligand", "protein"])
def test_a_cached_file_is_served_without_asking_the_source(tmp_path, kind):
    """EC3, cache hit: a second downloader on the same cache serves the file although its source
    knows nothing (every fetch would be `NotFound`)."""
    cache = tmp_path / "cache"
    fetch = {"ligand": lambda d, where: d.download_ligand("HEM", str(where), "sdf"),
             "protein": lambda d, where: d.download_protein("6LU7", str(where), "pdb")}[kind]
    body = recorded_body("HEM_ideal.sdf" if kind == "ligand" else "6LU7.pdb")

    first = fetch(_downloader(cache, _recorded()), tmp_path / "a")
    second = fetch(_downloader(cache, harness.fake_structure_source()), tmp_path / "b")

    assert (first["cached"], second["cached"]) == (False, True)
    assert Path(second["file_path"]).read_bytes() == body
    assert second["checksum"] == first["checksum"] == md5(body)
    assert second["source_url"] == first["source_url"]


def test_a_cache_miss_fetches_and_fills_the_cache(tmp_path):
    """EC3, cache miss: an empty cache is filled from the source."""
    cache = tmp_path / "cache"

    result = _downloader(cache, _recorded()).download_ligand("HEM", str(tmp_path / "data"), "sdf")

    assert result["cached"] is False
    assert result["source_url"] == f"{LIGANDS_URL}/HEM_ideal.sdf"
    assert (cache / "HEM.sdf").read_bytes() == recorded_body("HEM_ideal.sdf")


def test_a_cached_file_that_fails_the_body_check_is_fetched_again_and_replaced(tmp_path):
    """EC3, cache miss on a bad entry (Q1: Stage 4's rule, kept): a truncated cached SDF is not
    served; the source's body replaces it."""
    cache = tmp_path / "cache"
    cache.mkdir()
    good = recorded_body("HEM_ideal.sdf")
    (cache / "HEM.sdf").write_bytes(good[: good.index(b"M  END")])

    result = _downloader(cache, _recorded()).download_ligand("HEM", str(tmp_path / "data"), "sdf")

    assert result["cached"] is False
    assert (cache / "HEM.sdf").read_bytes() == good


def test_a_truncated_body_from_the_source_is_refused_and_written_nowhere(tmp_path):
    """Q1 through the port: the body check stays in the downloader, so a bad body from any source
    is `InvalidStructureBody` and leaves no file in `save_dir` or the cache."""
    from services.rcsb_downloader import InvalidStructureBody

    good = recorded_body("HEM_ideal.sdf")
    source = harness.fake_structure_source(components={"HEM.sdf": good[: good.index(b"M  END")]})

    with pytest.raises(InvalidStructureBody):
        _downloader(tmp_path / "cache", source).download_ligand("HEM", str(tmp_path / "data"), "sdf")

    assert [n for n in _files(tmp_path / "data") if not n.endswith("_download_meta.json")] == []
    assert _files(tmp_path / "cache") == []


# ---------------------------------------------------------------------------
# Name resolution: the 404-by-name fallback and the up-front search
# ---------------------------------------------------------------------------

def test_an_id_shaped_name_that_is_not_found_is_resolved_through_the_search(tmp_path):
    """EC3, 404-by-name fallback: "urea" is id-shaped, `UREA` is `NotFound`, the search's top hit
    `URE` is downloaded and recorded with `via: "search_after_not_found"`."""
    source = harness.fake_structure_source(components={"URE.sdf": SMALL_SDF},
                                           searches={"urea": recorded_hits("urea")})
    save_dir = tmp_path / "data"

    result = _downloader(tmp_path / "cache", source).download_structures(
        ligand_ids=["urea"], enable_name_resolution=True, save_dir=str(save_dir))

    assert [Path(p).name for p in result["ligand_paths"]] == ["URE.sdf"]
    assert result["sources"]["ligands"] == [f"{LIGANDS_URL}/URE_ideal.sdf"]
    assert result["name_resolutions"] == [{"query": "urea", "component_id": "URE", "via": "search_after_not_found"}]
    assert (result["failed_ligands"], result["status"]) == ([], "ok")


def test_with_name_resolution_off_a_not_found_ligand_fails_with_the_hint(tmp_path):
    source = harness.fake_structure_source(components={"URE.sdf": SMALL_SDF},
                                           searches={"urea": recorded_hits("urea")})

    result = _downloader(tmp_path / "cache", source).download_structures(
        ligand_ids=["urea"], enable_name_resolution=False, save_dir=str(tmp_path / "data"))

    assert result["failed_ligands"] == [{"ligand_id": "UREA", "error": "Ligand UREA not found on RCSB" + HINT}]
    assert (result["ligand_paths"], result["name_resolutions"], result["status"]) == ([], [], "failed")


def test_a_name_is_resolved_up_front_through_the_search(tmp_path):
    source = harness.fake_structure_source(components={"HEM.sdf": recorded_body("HEM_ideal.sdf")},
                                           searches={"protoporphyrin": [("HEM", 1.0), ("HEC", 0.9)]})

    result = _downloader(tmp_path / "cache", source).download_structures(
        ligand_ids=["protoporphyrin"], enable_name_resolution=True, save_dir=str(tmp_path / "data"))

    assert result["name_resolutions"] == [{"query": "protoporphyrin", "component_id": "HEM", "via": "search"}]
    assert [Path(p).name for p in result["ligand_paths"]] == ["HEM.sdf"]


def test_a_search_with_no_hits_leaves_the_not_found_failure(tmp_path):
    """The fallback must not invent a component: no hit, so the ligand fails as not found."""
    result = _downloader(tmp_path / "cache", harness.fake_structure_source()).download_structures(
        ligand_ids=["zzzz"], enable_name_resolution=True, save_dir=str(tmp_path / "data"))

    assert result["failed_ligands"] == [{"ligand_id": "ZZZZ", "error": "Ligand ZZZZ not found on RCSB"}]
    assert result["name_resolutions"] == []


# ---------------------------------------------------------------------------
# Failure paths: typed errors become today's replies
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["SourceUnavailable", "BadResponse"])
def test_a_ligand_the_source_cannot_deliver_is_a_failed_ligand_not_an_exception(tmp_path, kind):
    """EC3, failure path: the per-ligand loop catches the port's errors (in place of `requests`')."""
    source = harness.fake_structure_source(fail={"HEM": _error(kind, "HEM")})

    result = _downloader(tmp_path / "cache", source).download_structures(
        ligand_ids=["HEM"], save_dir=str(tmp_path / "data"))

    assert [entry["ligand_id"] for entry in result["failed_ligands"]] == ["HEM"]
    assert result["failed_ligands"][0]["error"].startswith("Failed to download ligand HEM"), result["failed_ligands"]
    assert (result["ligand_paths"], result["status"]) == ([], "failed")


@pytest.mark.parametrize("kind", ["SourceUnavailable", "BadResponse"])
def test_a_ligand_the_source_cannot_deliver_does_not_stop_the_next_one(tmp_path, kind):
    source = harness.fake_structure_source(components={"HEM.sdf": recorded_body("HEM_ideal.sdf")},
                                           fail={"ATP": _error(kind, "ATP")})

    result = _downloader(tmp_path / "cache", source).download_structures(
        ligand_ids=["ATP", "HEM"], save_dir=str(tmp_path / "data"))

    assert [Path(p).name for p in result["ligand_paths"]] == ["HEM.sdf"]
    assert [entry["ligand_id"] for entry in result["failed_ligands"]] == ["ATP"]
    assert result["status"] == "partial"


@pytest.mark.parametrize("kind, pdb_id", [("SourceUnavailable", "6LU7"), ("BadResponse", "6LU7"), (None, "0000")])
def test_a_protein_the_source_cannot_deliver_is_todays_mcp_tool_error(tmp_path, kind, pdb_id):
    """EC3: "errors are typed, not raw `requests` exceptions"; the downloader's own error stays
    `MCPToolError("Failed to download <ID>: ...")`. A missing entry (`NotFound`) is that error too,
    not `LigandNotFound`."""
    from services.rcsb_downloader import LigandNotFound

    fail = {pdb_id: _error(kind, pdb_id)} if kind else {}
    source = harness.fake_structure_source(fail=fail)

    with pytest.raises(_mcp_tool_error()) as caught:
        _downloader(tmp_path / "cache", source).download_protein(pdb_id, str(tmp_path / "data"), "pdb")

    assert str(caught.value).startswith(f"Failed to download {pdb_id}"), str(caught.value)
    assert not isinstance(caught.value, LigandNotFound)
    assert not isinstance(caught.value, requests.RequestException)


@pytest.mark.parametrize("kind", ["SourceUnavailable", "BadResponse"])
def test_a_search_the_source_cannot_answer_is_todays_mcp_tool_error(tmp_path, kind):
    source = harness.fake_structure_source(fail={"urea": _error(kind, "urea")})

    with pytest.raises(_mcp_tool_error()) as caught:
        _downloader(tmp_path / "cache", source).search_ligands("urea")

    assert str(caught.value).startswith("Failed to search ligands for 'urea'"), str(caught.value)
    assert not isinstance(caught.value, requests.RequestException)


def test_a_failed_search_during_the_fallback_leaves_the_not_found_failure(tmp_path):
    """The fallback's search fails: the ligand fails with its own not-found error; nothing else is
    downloaded and no exception escapes."""
    source = harness.fake_structure_source(components={"URE.sdf": SMALL_SDF},
                                           fail={"urea": _error("SourceUnavailable", "urea")})

    result = _downloader(tmp_path / "cache", source).download_structures(
        ligand_ids=["urea"], enable_name_resolution=True, save_dir=str(tmp_path / "data"))

    assert result["failed_ligands"] == [{"ligand_id": "UREA", "error": "Ligand UREA not found on RCSB"}]
    assert (result["ligand_paths"], result["name_resolutions"]) == ([], [])


def test_a_failed_up_front_search_falls_back_to_the_literal_name(tmp_path):
    source = harness.fake_structure_source(fail={"protoporphyrin": _error("SourceUnavailable", "protoporphyrin")})

    result = _downloader(tmp_path / "cache", source).download_structures(
        ligand_ids=["protoporphyrin"], enable_name_resolution=True, save_dir=str(tmp_path / "data"))

    assert [entry["ligand_id"] for entry in result["failed_ligands"]] == ["protoporphyrin"]
    assert result["name_resolutions"] == [] and result["ligand_paths"] == []


# ---------------------------------------------------------------------------
# The one component-ID shape check, seen from the downloader
# ---------------------------------------------------------------------------

def test_the_downloader_accepts_five_character_component_ids(tmp_path):
    """EC6: the downloader uses the default `max_length=5` (RCSB issues five-character IDs)."""
    source = harness.fake_structure_source(components={"A1II9.sdf": SMALL_SDF})

    result = _downloader(tmp_path / "cache", source).download_ligand("A1II9", str(tmp_path / "data"), "sdf")

    assert result["source_url"] == f"{LIGANDS_URL}/A1II9_ideal.sdf"
    assert Path(result["file_path"]).read_bytes() == SMALL_SDF


@pytest.mark.parametrize("bad", ["ABCDEF", "HEM!", "", "../HEM"])
def test_the_downloader_refuses_an_id_that_is_not_component_shaped(tmp_path, bad):
    with pytest.raises(ValueError, match="Invalid ligand ID"):
        _downloader(tmp_path / "cache", _recorded()).download_ligand(bad, str(tmp_path / "data"), "sdf")
