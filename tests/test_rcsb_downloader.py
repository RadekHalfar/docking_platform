"""
Unit tests for RCSB Downloader service.
"""
import pytest
import os
import json
import requests
from unittest.mock import patch, Mock
from services.rcsb_downloader import RCSBDownloader
from services.rcsb_downloader.structure_source import RcsbStructureSource


class _Wire:
    """The `requests`-shaped client every downloader here is given (`http=`); a test answers
    through it with `patch.object(WIRE, "get" | "post", ...)`."""

    def get(self, url, timeout=None):
        raise AssertionError(f"unexpected GET {url}")

    def post(self, url, json=None, timeout=None):
        raise AssertionError(f"unexpected POST {url}")


WIRE = _Wire()


@pytest.fixture
def downloader(tmp_path):
    """Create RCSBDownloader instance with temp cache."""
    cache_dir = str(tmp_path / "cache")
    return RCSBDownloader(cache_dir=cache_dir, http=WIRE)


@pytest.fixture
def sample_pdb_content():
    """Sample PDB file content."""
    return b"HEADER    TEST PROTEIN\nATOM      1  CA  ALA A   1\nEND\n"


@pytest.fixture
def sample_sdf_content():
    """Sample SDF file content."""
    return b"""
  Mrv0541 02231512123D          

  6  5  0  0  0  0            999 V2000
    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
M  END
$$$$
"""


def test_download_protein_success(downloader, tmp_path, sample_pdb_content):
    """Test successful protein download."""
    with patch.object(WIRE, "get") as mock_get:
        mock_response = Mock()
        mock_response.content = sample_pdb_content
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response
        
        save_dir = str(tmp_path / "downloads")
        result = downloader.download_protein("1ABC", save_dir, "pdb")
        
        assert result["file_path"].endswith("1ABC.pdb")
        assert os.path.exists(result["file_path"])
        assert "checksum" in result
        assert "source_url" in result
        assert "1ABC.pdb" in result["source_url"]


def test_download_protein_invalid_id(downloader, tmp_path):
    """Test protein download with invalid PDB ID."""
    with pytest.raises(ValueError, match="Invalid PDB ID"):
        downloader.download_protein("INVALID", str(tmp_path))


def test_download_protein_unsupported_format(downloader, tmp_path):
    """Test protein download with unsupported format."""
    with pytest.raises(ValueError, match="Unsupported format"):
        downloader.download_protein("1ABC", str(tmp_path), "xyz")


def test_download_protein_network_error(downloader, tmp_path):
    """Test protein download with network error."""
    import requests
    with patch.object(WIRE, "get") as mock_get:
        mock_get.side_effect = requests.RequestException("Network error")
        
        with pytest.raises(RuntimeError, match="Failed to download"):
            downloader.download_protein("1ABC", str(tmp_path))


def test_download_ligand_success(downloader, tmp_path, sample_sdf_content):
    """Test successful ligand download."""
    with patch.object(WIRE, "get") as mock_get:
        mock_response = Mock()
        mock_response.content = sample_sdf_content
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response
        
        save_dir = str(tmp_path / "ligands")
        result = downloader.download_ligand("ATP", save_dir, "sdf")
        
        assert result["file_path"].endswith("ATP.sdf")
        assert os.path.exists(result["file_path"])
        assert "checksum" in result
        assert "ATP_ideal.sdf" in result["source_url"]


def test_download_ligand_unsupported_format(downloader, tmp_path):
    """Test ligand download with unsupported format."""
    with pytest.raises(ValueError, match="Unsupported ligand format"):
        downloader.download_ligand("ATP", str(tmp_path), "xyz")


@pytest.mark.parametrize(
    "bad_ligand_id",
    ["", "TOOLONG", "has space", "../../etc/passwd", "a/b"],
)
def test_download_ligand_rejects_invalid_id_before_building_url(downloader, tmp_path, bad_ligand_id):
    """ligand_id is spliced directly into the outbound RCSB URL -- unlike
    protein_id (validated via validate_pdb_id), it wasn't validated before
    this, so any value reached files.rcsb.org unchecked. Must now be
    rejected before any network call, same as an unsupported format."""
    with patch.object(WIRE, "get") as mock_get:
        with pytest.raises(ValueError, match="Invalid ligand ID"):
            downloader.download_ligand(bad_ligand_id, str(tmp_path), "sdf")
        mock_get.assert_not_called()


def test_download_structures_skips_invalid_ligand_id_without_crashing_batch(
    downloader, tmp_path, sample_pdb_content, sample_sdf_content
):
    """An invalid ligand_id reaching download_ligand (e.g. name resolution
    disabled and the token isn't chem_comp-shaped) must be skipped like any
    other per-ligand failure, not raise out of the whole batch call."""
    def mock_response_factory(url, timeout=None):
        mock_resp = Mock()
        if url.endswith(".pdb"):
            mock_resp.content = sample_pdb_content
        else:
            mock_resp.content = sample_sdf_content
        mock_resp.raise_for_status = Mock()
        return mock_resp

    with patch.object(WIRE, "get", side_effect=mock_response_factory):
        result = downloader.download_structures(
            protein_id="1ABC",
            ligand_ids=["ATP", "not-a-valid-chem-comp-id"],
            save_dir=str(tmp_path / "mixed"),
        )

    assert result["status"] == "partial"  # a ligand was lost
    assert len(result["ligand_paths"]) == 1
    assert result["ligand_paths"][0].endswith("ATP.sdf")
    assert result["failed_ligands"] == [
        {"ligand_id": "not-a-valid-chem-comp-id", "error": "Invalid ligand ID: 'not-a-valid-chem-comp-id'"}
    ]


def test_download_structures_complete(downloader, tmp_path, sample_pdb_content, sample_sdf_content):
    """Test complete download of protein and ligands."""
    with patch.object(WIRE, "get") as mock_get:
        # Mock responses for protein and ligands
        def mock_response_factory(url, timeout=None):
            mock_resp = Mock()
            if ".pdb" in url:
                mock_resp.content = sample_pdb_content
            else:
                mock_resp.content = sample_sdf_content
            mock_resp.raise_for_status = Mock()
            return mock_resp
        
        mock_get.side_effect = mock_response_factory
        
        save_dir = str(tmp_path / "complete")
        result = downloader.download_structures(
            protein_id="1ABC",
            ligand_ids=["ATP", "HEM"],
            formats={"protein": "pdb", "ligand": "sdf"},
            save_dir=save_dir
        )
        
        assert result["status"] == "ok"
        assert result["protein_path"].endswith("1ABC.pdb")
        assert len(result["ligand_paths"]) == 2
        assert os.path.exists(result["protein_path"])
        
        # Check metadata was saved
        metadata_file = os.path.join(save_dir, "1ABC_download_meta.json")
        assert os.path.exists(metadata_file)
        
        with open(metadata_file, 'r') as f:
            metadata = json.load(f)
            assert metadata["status"] == "ok"


def test_download_structures_protein_only(downloader, tmp_path, sample_pdb_content):
    """Test download with protein only (no ligands)."""
    with patch.object(WIRE, "get") as mock_get:
        mock_response = Mock()
        mock_response.content = sample_pdb_content
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response
        
        save_dir = str(tmp_path / "protein_only")
        result = downloader.download_structures(
            protein_id="2XYZ",
            ligand_ids=[],
            save_dir=save_dir
        )
        
        assert result["status"] == "ok"
        assert result["protein_path"].endswith("2XYZ.pdb")
        assert len(result["ligand_paths"]) == 0


def test_download_structures_caching(downloader, tmp_path, sample_pdb_content):
    """Test that caching works for repeated downloads."""
    with patch.object(WIRE, "get") as mock_get:
        mock_response = Mock()
        mock_response.content = sample_pdb_content
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response
        
        save_dir1 = str(tmp_path / "download1")
        save_dir2 = str(tmp_path / "download2")
        
        # First download
        result1 = downloader.download_protein("1ABC", save_dir1, "pdb")
        assert result1["cached"] is False
        assert mock_get.call_count == 1
        
        # Second download should use cache
        result2 = downloader.download_protein("1ABC", save_dir2, "pdb")
        assert result2["cached"] is True
        assert mock_get.call_count == 1  # Should not make another request


def test_download_structures_partial_ligand_failure(downloader, tmp_path, sample_pdb_content, sample_sdf_content):
    """Test that protein download succeeds even if some ligands fail."""
    call_count = [0]
    
    def mock_response_factory(url, timeout=None):
        mock_resp = Mock()
        call_count[0] += 1
        
        if ".pdb" in url:
            mock_resp.content = sample_pdb_content
            mock_resp.raise_for_status = Mock()
        elif "ATP" in url:
            mock_resp.content = sample_sdf_content
            mock_resp.raise_for_status = Mock()
        else:
            # Simulate failure for second ligand
            mock_resp.raise_for_status = Mock(side_effect=requests.HTTPError("Not found"))
        
        return mock_resp
    
    with patch.object(WIRE, "get") as mock_get:
        mock_get.side_effect = mock_response_factory
        
        save_dir = str(tmp_path / "partial")
        result = downloader.download_structures(
            protein_id="1ABC",
            ligand_ids=["ATP", "BADLIG"],
            save_dir=save_dir
        )
        
        # Protein should succeed
        assert result["status"] == "partial"  # a ligand was lost
        assert os.path.exists(result["protein_path"])
        
        # Only one ligand should be downloaded; the other is reported
        assert len(result["ligand_paths"]) == 1
        assert result["failed_ligands"] == [
            {"ligand_id": "BADLIG", "error": "Invalid ligand ID: 'BADLIG'"}
        ]


def test_search_ligands_success(downloader):
    """Test ligand name search returns ranked candidates."""
    payload = {
        "result_set": [
            {"identifier": "ASP", "score": 1.0},
            {"identifier": "AIN", "score": 0.8},
        ]
    }
    with patch.object(WIRE, "post") as mock_post:
        mock_resp = Mock()
        mock_resp.json.return_value = payload
        mock_resp.raise_for_status = Mock()
        mock_post.return_value = mock_resp

        result = downloader.search_ligands("aspirin", max_results=5)

        assert len(result) == 2
        assert result[0]["component_id"] == "ASP"
        assert result[1]["component_id"] == "AIN"


def test_search_ligands_request_failure_raises(downloader):
    """Test search errors are surfaced as RuntimeError."""
    with patch.object(WIRE, "post") as mock_post:
        mock_post.side_effect = requests.RequestException("timeout")
        with pytest.raises(RuntimeError, match="Failed to search ligands"):
            downloader.search_ligands("aspirin")


def test_search_ligands_http_error_includes_response_body(downloader):
    """HTTPError messages should include the response body for debugging (M2 split handler)."""
    with patch.object(WIRE, "post") as mock_post:
        http_error = requests.HTTPError("400 Bad Request")
        mock_body = Mock()
        mock_body.text = "Invalid query syntax from server"
        http_error.response = mock_body

        resp = Mock()
        resp.raise_for_status.side_effect = http_error
        mock_post.return_value = resp

        with pytest.raises(RuntimeError) as exc_info:
            downloader.search_ligands("aspirin")

        assert "Invalid query syntax from server" in str(exc_info.value)
        assert "response=" in str(exc_info.value)


def test_search_ligands_connection_error_excludes_response_prefix(downloader):
    """ConnectionError should not add 'response=' to the message (M2 split handler)."""
    with patch.object(WIRE, "post") as mock_post:
        mock_post.side_effect = requests.ConnectionError("Connection refused: aspirin")

        with pytest.raises(RuntimeError) as exc_info:
            downloader.search_ligands("aspirin")

        error_msg = str(exc_info.value)
        assert "refused" in error_msg
        assert "response=" not in error_msg


def test_download_structures_resolves_name_when_enabled(downloader, tmp_path, sample_pdb_content, sample_sdf_content):
    """Common ligand names should resolve to chem_comp IDs before download."""

    def mock_get(url, timeout=None):
        mock_resp = Mock()
        if url.endswith(".pdb"):
            mock_resp.content = sample_pdb_content
        else:
            mock_resp.content = sample_sdf_content
        mock_resp.raise_for_status = Mock()
        return mock_resp

    with patch.object(WIRE, "get", side_effect=mock_get):
        with patch.object(downloader, "resolve_ligand_name", return_value="AIN") as mock_resolve:
            result = downloader.download_structures(
                protein_id="1ABC",
                ligand_ids=["aspirin"],
                enable_name_resolution=True,
                save_dir=str(tmp_path / "resolved"),
            )

            mock_resolve.assert_called_once_with("aspirin")
            assert len(result["ligand_paths"]) == 1
            assert result["ligand_paths"][0].endswith("AIN.sdf")


# ---------------------------------------------------------------------------
# search_ligands: RCSB answers "no hits" with 204 and an empty body
# ---------------------------------------------------------------------------

def _search_response(status_code, payload=None):
    response = Mock()
    response.status_code = status_code
    response.content = json.dumps(payload).encode() if payload is not None else b""
    response.json = Mock(return_value=payload) if payload is not None else Mock(
        side_effect=ValueError("Expecting value: line 1 column 1 (char 0)")
    )
    response.raise_for_status = Mock()
    return response


def test_search_ligands_with_no_match_returns_no_candidates(downloader):
    with patch.object(WIRE, "post", return_value=_search_response(204)) as post:
        assert downloader.search_ligands("aspirin") == []
        # Cached like a hit: a repeat doesn't ask RCSB again.
        assert downloader.search_ligands("aspirin") == []

    post.assert_called_once()


def test_search_ligands_parses_a_match(downloader):
    payload = {"result_set": [{"identifier": "adn", "score": 0.96}]}
    with patch.object(WIRE, "post", return_value=_search_response(200, payload)):
        assert downloader.search_ligands("adenosine") == [
            {"component_id": "ADN", "name": "ADN", "score": 0.96}
        ]


def test_search_ligands_still_fails_on_an_http_error(downloader):
    response = _search_response(400)
    response.raise_for_status.side_effect = requests.HTTPError("400", response=Mock(text="bad query"))
    with patch.object(WIRE, "post", return_value=response):
        with pytest.raises(RuntimeError, match="Failed to search ligands"):
            downloader.search_ligands("adenosine")


def test_resolve_ligand_name_with_no_match_is_none(downloader):
    with patch.object(WIRE, "post", return_value=_search_response(204)):
        assert downloader.resolve_ligand_name("aspirin") is None


def test_search_ligands_tool_answers_an_empty_candidate_list(tmp_path):
    from common.config import ServerSettings
    from services.rcsb_downloader.server import RCSBDownloaderServer

    server = RCSBDownloaderServer(port=0, cache_dir=str(tmp_path / "cache"), settings=ServerSettings(),
                                  shared_secret="unit-test-secret-" + "1" * 20,
                                  downloader=RCSBDownloader(cache_dir=str(tmp_path / "cache"), http=WIRE))
    server.setup_tools()
    with patch.object(WIRE, "post", return_value=_search_response(204)):
        result = server.tools["search_ligands"].handler(name="aspirin")

    assert result == {"query": "aspirin", "candidates": []}


def _http_error_response(status):
    response = requests.Response()
    response.status_code = status
    response._content = b"Not Found"
    response.url = "https://files.rcsb.org/ligands/download/ATP_ideal.sdf"
    return response


@pytest.mark.parametrize(
    "outcome",
    [
        pytest.param({"return_value": _http_error_response(404)}, id="404"),
        pytest.param({"return_value": _http_error_response(503)}, id="503"),
        pytest.param({"side_effect": requests.ConnectionError("no route")}, id="connection"),
        pytest.param({"side_effect": requests.Timeout("read timed out")}, id="timeout"),
    ],
)
def test_download_ligand_failure_raises_and_writes_nothing(downloader, tmp_path, outcome):
    save_dir = tmp_path / "ligands"
    with patch.object(WIRE, "get", **outcome) as mock_get:
        with pytest.raises(RuntimeError, match="Failed to download ligand ATP|Ligand ATP not found on RCSB"):
            downloader.download_ligand("ATP", str(save_dir), "sdf")

    assert mock_get.call_args.args[0].endswith("/ATP_ideal.sdf")
    assert mock_get.call_args.kwargs["timeout"] == 30
    assert list(save_dir.iterdir()) == []
    cache = tmp_path / "cache"
    assert not cache.exists() or not any(p.name.startswith("ATP") for p in cache.rglob("*"))


def test_a_failed_ligand_download_is_retried_not_served_from_cache(downloader, tmp_path, sample_sdf_content):
    save_dir = str(tmp_path / "ligands")
    ok = Mock(content=sample_sdf_content, raise_for_status=Mock())
    with patch.object(
        WIRE, "get",
        side_effect=[requests.ConnectionError("flaky"), ok],
    ) as mock_get:
        with pytest.raises(RuntimeError):
            downloader.download_ligand("ATP", save_dir, "sdf")
        result = downloader.download_ligand("ATP", save_dir, "sdf")

    assert mock_get.call_count == 2
    assert result["cached"] is False
    assert open(result["file_path"], "rb").read() == sample_sdf_content


def test_download_structures_with_every_ligand_failing_returns_no_ligands(downloader, tmp_path):
    save_dir = tmp_path / "all_fail"
    with patch.object(
        WIRE, "get", return_value=_http_error_response(404)
    ):
        result = downloader.download_structures(
            protein_id=None, ligand_ids=["ATP", "HEM"], save_dir=str(save_dir)
        )

    assert result["status"] == "failed"  # nothing arrived
    assert result["ligand_paths"] == []
    assert result["protein_path"] is None
    hint = "; name resolution is off (enable_name_resolution or search_ligands)"
    assert result["failed_ligands"] == [
        {"ligand_id": "ATP", "error": "Ligand ATP not found on RCSB" + hint},
        {"ligand_id": "HEM", "error": "Ligand HEM not found on RCSB" + hint},
    ]
    assert sorted(p.name for p in save_dir.iterdir()) == ["ligands_download_meta.json"]


def test_a_ligand_rcsb_does_not_have_is_named_as_not_found(downloader, tmp_path):
    with patch.object(WIRE, "get", return_value=_http_error_response(404)):
        with pytest.raises(RuntimeError) as excinfo:
            downloader.download_ligand("atpp", str(tmp_path), "sdf")

    assert str(excinfo.value) == "Ligand ATPP not found on RCSB"


def test_other_http_errors_keep_the_download_failure_message(downloader, tmp_path):
    with patch.object(WIRE, "get", return_value=_http_error_response(503)):
        with pytest.raises(RuntimeError) as excinfo:
            downloader.download_ligand("ATP", str(tmp_path), "sdf")

    assert str(excinfo.value).startswith("Failed to download ligand ATP: 503")


def test_download_structures_reports_no_failed_ligands_when_all_succeed(
    downloader, tmp_path, sample_sdf_content
):
    response = Mock(content=sample_sdf_content, raise_for_status=Mock())
    with patch.object(WIRE, "get", return_value=response):
        result = downloader.download_structures(ligand_ids=["ATP"], save_dir=str(tmp_path / "ok"))

    assert result["failed_ligands"] == []
    saved = json.loads((tmp_path / "ok" / "ligands_download_meta.json").read_text())
    assert saved["failed_ligands"] == []


def test_downloaded_and_cached_files_are_readable_by_other_users(downloader, tmp_path, sample_sdf_content):
    """The preparers read these files from other containers, as other users."""
    import stat
    import sys

    response = Mock(content=sample_sdf_content, raise_for_status=Mock())
    with patch.object(WIRE, "get", return_value=response):
        result = downloader.download_ligand("ATP", str(tmp_path / "out"), "sdf")

    if sys.platform != "win32":
        for path in (result["file_path"], tmp_path / "cache" / "ATP.sdf"):
            assert stat.S_IMODE(os.stat(path).st_mode) & 0o044 == 0o044, path


def test_a_failed_write_removes_its_temporary_file(tmp_path):
    from services.rcsb_downloader import _write_atomically

    target = tmp_path / "x.sdf"
    with patch("services.rcsb_downloader.os.replace", side_effect=OSError("disk gone")):
        with pytest.raises(OSError):
            _write_atomically(str(target), b"data")

    assert list(tmp_path.iterdir()) == []


def test_write_atomically_replaces_an_existing_file(tmp_path):
    from services.rcsb_downloader import _write_atomically

    target = tmp_path / "x.sdf"
    target.write_bytes(b"old")
    _write_atomically(str(target), b"new")

    assert target.read_bytes() == b"new"
    assert [p.name for p in tmp_path.iterdir()] == ["x.sdf"]


def test_the_not_found_hint_is_only_added_for_a_missing_ligand(downloader, tmp_path):
    with patch.object(WIRE, "get", return_value=_http_error_response(503)):
        result = downloader.download_structures(ligand_ids=["ATP"], save_dir=str(tmp_path))

    assert "name resolution" not in result["failed_ligands"][0]["error"]


# --- body validation, max_results coercion (unit level) ---------------------

from services.rcsb_downloader import (  # noqa: E402
    InvalidStructureBody,
    _coerce_max_results,
    validate_structure_body,
)

GOOD_SDF_BODY = b"X\n  t\n\n  1  0  0  0  0  0  0  0  0  0999 V2000\nM  END\n$$$$\n"
GOOD_PDB_BODY = b"HEADER x\nATOM      1  CA  ALA A   1\nEND\n"
GOOD_CIF_BODY = b"data_X\n_entry.id X\n#\n"


@pytest.mark.parametrize("body,fmt,reason", [
    (b"", "sdf", "empty body"),
    (b"  \n\t\n", "sdf", "empty body"),
    (b"<?xml version='1.0'?><x/>", "sdf", "html:"),
    (b"\n  <!DOCTYPE html><HTML><body>404</body></HTML>", "pdb", "html:"),
    (b"<html><body>Not Found</body></html>", "cif", "html:"),
    (b"X\n  t\n\nM  EN", "sdf", "truncated: no 'M  END' line"),
    (b"X\n  t\n\n", "mol", "truncated: no 'M  END' line"),
    (b"HEADER x\nEND\n", "pdb", "truncated: no ATOM or HETATM record"),
    (b"HEADER x\nATOM      1  CA  ALA A   1\n", "pdb", "truncated: no final END record"),
    (b"loop_\n_atom_site.id\n#\n", "cif", "not an mmCIF file: it does not start with 'data_'"),
    (b"data_X\n_entry.id X\n", "cif", "truncated: the last line is not '#'"),
])
def test_validate_structure_body_names_its_reason(body, fmt, reason):
    with pytest.raises(InvalidStructureBody) as excinfo:
        validate_structure_body(body, fmt)
    assert str(excinfo.value) == reason or str(excinfo.value).startswith(reason)


@pytest.mark.parametrize("body,fmt", [
    (GOOD_SDF_BODY, "sdf"),
    (GOOD_SDF_BODY, "mol"),
    (GOOD_SDF_BODY, "SDF"),
    (GOOD_PDB_BODY, "pdb"),
    (b"HEADER x\nHETATM    1  O   HOH A   1\nEND\n", "pdb"),
    (b"\n\n" + GOOD_CIF_BODY, "cif"),
])
def test_validate_structure_body_accepts_whole_files(body, fmt):
    assert validate_structure_body(body, fmt) is None


def test_validate_structure_body_refuses_an_unknown_format():
    with pytest.raises(ValueError, match="Unsupported format: xyz"):
        validate_structure_body(GOOD_SDF_BODY, "xyz")


@pytest.mark.parametrize("value,expected", [
    (None, 10), (5, 5), (5.9, 5), ("7", 7), (0, 1), (-3, 1), (1, 1), (50, 50), (51, 50), (500, 50),
])
def test_coerce_max_results(value, expected):
    assert _coerce_max_results(value) == expected


@pytest.mark.parametrize("value", [True, "five", [5], None.__class__])
def test_coerce_max_results_refuses_non_numbers(value):
    with pytest.raises(ValueError, match="max_results must be a number, got"):
        _coerce_max_results(value)


def test_written_files_have_mode_0644(tmp_path):
    import stat
    import sys

    from services.rcsb_downloader import _write_atomically

    if sys.platform == "win32":
        pytest.skip("POSIX file modes")
    _write_atomically(str(tmp_path / "x.sdf"), b"data")
    assert stat.S_IMODE(os.stat(tmp_path / "x.sdf").st_mode) == 0o644


def test_an_invalid_cached_file_is_reported_and_replaced(downloader, tmp_path, sample_sdf_content, caplog):
    cache = tmp_path / "cache" / "ATP.sdf"
    cache.write_bytes(b"<html>bad</html>")
    response = Mock(content=sample_sdf_content, raise_for_status=Mock())
    with patch.object(WIRE, "get", return_value=response), caplog.at_level("WARNING"):
        result = downloader.download_ligand("ATP", str(tmp_path / "out"), "sdf")

    assert result["cached"] is False
    assert result["source_url"].endswith("/ATP_ideal.sdf")
    assert cache.read_bytes() == sample_sdf_content
    assert any("Ignoring cached" in r.getMessage() and "html" in r.getMessage() for r in caplog.records)


def test_a_cache_hit_reports_its_path_and_source(downloader, tmp_path, sample_sdf_content):
    (tmp_path / "cache" / "ATP.sdf").write_bytes(sample_sdf_content)
    with patch.object(WIRE, "get") as get:
        result = downloader.download_ligand("ATP", str(tmp_path / "out"), "sdf")

    get.assert_not_called()
    assert result["cached"] is True
    assert result["file_path"] == str(tmp_path / "out" / "ATP.sdf")
    assert result["source_url"] == "https://files.rcsb.org/ligands/view/ATP_ideal.sdf"


def test_an_unusable_download_names_what_and_where(downloader, tmp_path):
    response = Mock(content=b"", raise_for_status=Mock())
    with patch.object(WIRE, "get", return_value=response):
        with pytest.raises(InvalidStructureBody) as excinfo:
            downloader.download_ligand("ATP", str(tmp_path), "sdf")

    assert str(excinfo.value) == (
        "Downloaded ligand ATP from https://files.rcsb.org/ligands/view/ATP_ideal.sdf "
        "is not usable: empty body"
    )


def test_a_404_without_a_response_object_is_a_plain_failure(downloader, tmp_path):
    with patch.object(WIRE, "get", side_effect=requests.ConnectionError("down")):
        with pytest.raises(RuntimeError, match="Failed to download ligand ATP: down"):
            downloader.download_ligand("ATP", str(tmp_path), "sdf")


def test_search_ligands_returns_at_most_max_results_fresh_and_cached(downloader):
    hits = {"result_set": [{"identifier": f"L{i}", "score": 1 - i / 10} for i in range(8)]}
    response = Mock(status_code=200, content=b"{}", raise_for_status=Mock(), json=Mock(return_value=hits))
    with patch.object(WIRE, "post", return_value=response):
        fresh = downloader.search_ligands("x", max_results=3)
        cached = downloader.search_ligands("x", max_results=3)

    assert [c["component_id"] for c in fresh] == ["L0", "L1", "L2"]
    assert cached == fresh


class _RecordingHttp:
    """A `requests`-shaped client answering every GET with *body* and every search with *hits*."""

    def __init__(self, body: bytes, hits: list):
        self.body, self.hits, self.calls = body, hits, []

    @staticmethod
    def _response(url: str, status: int, content: bytes) -> requests.Response:
        response = requests.Response()
        response.status_code, response._content, response.url = status, content, url
        return response

    def get(self, url, timeout=None):
        self.calls.append(("get", url))
        return self._response(url, 200, self.body)

    def post(self, url, json=None, timeout=None):
        self.calls.append(("post", url))
        return self._response(url, 200, __import__("json").dumps({"result_set": self.hits}).encode())


class TestGivenHttpClient:
    """An `http=` client carries every request; the module's `requests` is not touched."""

    def test_search_goes_through_the_given_client(self, tmp_path):
        http = _RecordingHttp(b"", [{"identifier": "mk1", "score": 0.9}])
        found = RCSBDownloader(cache_dir=str(tmp_path), http=http).search_ligands("indinavir")

        assert found == [{"component_id": "MK1", "name": "MK1", "score": 0.9}]
        assert http.calls == [("post", RcsbStructureSource().search_url)]

    def test_download_goes_through_the_given_client(self, tmp_path, sample_pdb_content):
        http = _RecordingHttp(sample_pdb_content, [])
        result = RCSBDownloader(cache_dir=str(tmp_path / "c"), http=http).download_structures(
            protein_id="1abc", save_dir=str(tmp_path / "d"))

        assert result["status"] == "ok", result
        assert http.calls == [("get", f"{RCSBDownloader.BASE_URL}/1ABC.pdb")]
        assert open(result["protein_path"], "rb").read() == sample_pdb_content


class _OnlyKnown(_RecordingHttp):
    """Serves *body* for URLs ending in one of *known*; 404 for the rest."""

    def __init__(self, body: bytes, known: tuple):
        super().__init__(body, [])
        self.known = known

    def get(self, url, timeout=None):
        self.calls.append(("get", url))
        found = url.endswith(self.known)
        return self._response(url, 200 if found else 404, self.body if found else b"Not Found")


class TestDownloadStatus:
    """`status` says whether the call delivered what it was asked for: `ok` when it did,
    `partial` when a ligand was lost but something arrived, `failed` when nothing did."""

    @pytest.mark.parametrize("protein_id, ligand_ids, known, expected", [
        ("1ABC", ["ATP"], ("1ABC.pdb", "ATP_ideal.sdf"), "ok"),
        ("1ABC", ["ATP", "ZZZ"], ("1ABC.pdb", "ATP_ideal.sdf"), "partial"),
        ("1ABC", ["ZZZ"], ("1ABC.pdb",), "partial"),
        (None, ["ATP", "ZZZ"], ("ATP_ideal.sdf",), "partial"),
        (None, ["ZZZ"], (), "failed"),
        (None, ["ZZZ", "YYY"], (), "failed"),
    ])
    def test_status_follows_what_arrived(self, tmp_path, sample_pdb_content, sample_sdf_content,
                                         protein_id, ligand_ids, known, expected):
        body = sample_sdf_content if protein_id is None else sample_pdb_content
        http = _OnlyKnown(body, known)
        downloader = RCSBDownloader(cache_dir=str(tmp_path / "c"), http=http)
        with patch("services.rcsb_downloader.validate_structure_body"):
            result = downloader.download_structures(protein_id=protein_id, ligand_ids=ligand_ids,
                                                    save_dir=str(tmp_path / "d"))

        assert result["status"] == expected, result
        meta = json.loads(next((tmp_path / "d").glob("*_download_meta.json")).read_text())
        assert meta["status"] == expected


def test_a_padded_ligand_id_reaches_the_url_without_its_spaces(downloader, tmp_path):
    save_dir = tmp_path / "ligands"
    with patch.object(WIRE, "get",
               return_value=_http_error_response(404)) as mock_get:
        with pytest.raises(RuntimeError):
            downloader.download_ligand(" atp ", str(save_dir), "sdf")

    assert mock_get.call_args.args[0].endswith("/ATP_ideal.sdf")


# ---------------------------------------------------------------------------
# Search cache, defaults and formats, over the in-memory source
# ---------------------------------------------------------------------------

def _offline(tmp_path, **maps):
    from services.rcsb_downloader.structure_source_fake import FakeStructureSource

    return RCSBDownloader(cache_dir=str(tmp_path / "cache"), source=FakeStructureSource(**maps))


def test_two_different_searches_on_one_downloader_answer_each_its_own(tmp_path):
    downloader = _offline(tmp_path, searches={"urea": [("URE", 1.0)], "heme": [("HEM", 1.0)]})

    assert [c["component_id"] for c in downloader.search_ligands("urea")] == ["URE"]
    assert [c["component_id"] for c in downloader.search_ligands("heme")] == ["HEM"]


def test_a_search_with_no_name_asks_the_source_nothing(tmp_path):
    downloader = _offline(tmp_path, searches={"XXXX": [("URE", 1.0)]})

    assert downloader.search_ligands(None) == []


def test_a_search_returns_ten_candidates_by_default(tmp_path):
    hits = [(f"C{i:02d}", 1.0 - i / 100) for i in range(12)]
    downloader = _offline(tmp_path, searches={"many": hits})

    assert len(downloader.search_ligands("many")) == 10


def test_a_cached_protein_reports_its_source_url(tmp_path, sample_pdb_content):
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "1ABC.pdb").write_bytes(sample_pdb_content)
    downloader = _offline(tmp_path)

    result = downloader.download_protein("1ABC", str(tmp_path / "out"), "pdb")

    assert result["cached"] is True
    assert result["source_url"] == "https://files.rcsb.org/download/1ABC.pdb"


@pytest.mark.parametrize("fmt", ["mol", "MOL"])
def test_a_ligand_downloads_as_mol(tmp_path, sample_sdf_content, fmt):
    downloader = _offline(tmp_path, components={"ATP.mol": sample_sdf_content})

    result = downloader.download_ligand("ATP", str(tmp_path / "out"), fmt)

    assert result["file_path"] == str(tmp_path / "out" / "ATP.mol")
    assert result["source_url"] == "https://files.rcsb.org/ligands/view/ATP_ideal.mol"


def test_a_ligand_downloads_as_sdf_by_default(tmp_path, sample_sdf_content):
    downloader = _offline(tmp_path, components={"ATP.sdf": sample_sdf_content})

    assert downloader.download_ligand("ATP", str(tmp_path / "out"))["file_path"].endswith("ATP.sdf")


class TestTheArgumentShapesAreRefusedByName:
    """`ligand_ids` is a list and `formats` a mapping. The envelope checks argument names, not
    their declared types, so a string or a list arriving here would be read element by element
    -- `"MK1"` as the three components M, K and 1 -- or crash with an opaque reference."""

    def test_ligand_ids_as_a_string_is_refused_not_read_per_character(self, downloader, tmp_path):
        with patch.object(WIRE, "get") as mock_get:
            with pytest.raises(ValueError, match="ligand_ids must be a list"):
                downloader.download_structures(ligand_ids="MK1", save_dir=str(tmp_path))
            mock_get.assert_not_called()

    def test_formats_as_a_list_is_refused_naming_the_argument(self, downloader, tmp_path):
        with patch.object(WIRE, "get") as mock_get:
            with pytest.raises(ValueError, match="formats must be an object"):
                downloader.download_structures(protein_id="1ABC", formats=["pdb"],
                                               save_dir=str(tmp_path))
            mock_get.assert_not_called()
