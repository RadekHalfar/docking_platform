"""What `services/rcsb_downloader` does today, pinned at its public interface (exit criterion 9).

Everything the stage changes is left out: the body-validation rule, the cache's handling of a
bad entry, `max_results` coercion and the name fallback after a 404 (R0-28 to R0-30). What is
pinned here is the rest — identifier and format validation, the URLs and local file names, the
cache hit for a sound file, the search payloads and candidate shape, and
`download_structures`' result keys and metadata file.

    python3 -m pytest tests/characterization/4 -p no:cacheprovider -q
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from char4_support import GOOD_SDF, FakeRCSB, downloader, fake_rcsb, good_files

# ---------------------------------------------------------------------------
# Identifier and format validation
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad_id", ["XX", "12345", "", "1HS!"])
def test_a_protein_id_that_is_not_four_characters_is_refused(tmp_path, bad_id):
    """`download_protein` validates the PDB ID before any request: `ValueError("Invalid PDB
    ID: ...")`."""
    with fake_rcsb(FakeRCSB(files=good_files())) as fake:
        with pytest.raises(ValueError, match="Invalid PDB ID"):
            downloader(tmp_path).download_protein(bad_id, str(tmp_path / "data"))

    assert fake.gets == []


@pytest.mark.parametrize("bad_format", ["sdf", "xyz", "pdbqt"])
def test_an_unsupported_protein_format_is_refused(tmp_path, bad_format):
    """Only `pdb` and `cif` (with `mmcif` normalised to `cif`) are accepted."""
    with fake_rcsb(FakeRCSB(files=good_files())):
        with pytest.raises(ValueError, match="Unsupported format"):
            downloader(tmp_path).download_protein("1HSG", str(tmp_path / "data"), bad_format)


@pytest.mark.parametrize("bad_id", ["", "TOOLONGID", "AT P", "ATP!"])
def test_a_ligand_id_that_is_not_chem_comp_shaped_is_refused(tmp_path, bad_id):
    """`download_ligand` refuses anything that is not a 1–4 character alphanumeric component
    id — the value spliced into the outbound URL: `ValueError("Invalid ligand ID: ...")`."""
    with fake_rcsb(FakeRCSB(files=good_files())) as fake:
        with pytest.raises(ValueError, match="Invalid ligand ID"):
            downloader(tmp_path).download_ligand(bad_id, str(tmp_path / "data"))

    assert fake.gets == []


def test_an_unsupported_ligand_format_is_refused(tmp_path):
    """Only `sdf` and `mol` are accepted for a ligand."""
    with fake_rcsb(FakeRCSB(files=good_files())):
        with pytest.raises(ValueError, match="Unsupported ligand format"):
            downloader(tmp_path).download_ligand("HEM", str(tmp_path / "data"), "pdb")


# ---------------------------------------------------------------------------
# URLs, file names and the cache
# ---------------------------------------------------------------------------

def test_a_protein_download_uses_the_uppercase_id_in_the_url_and_the_file_name(tmp_path):
    """The request goes to `files.rcsb.org/download/<ID>.<format>` and the local file is
    `<ID>.<format>`; `mmcif` is normalised to `cif`. The result carries `file_path`,
    `checksum`, `source_url` and `cached`."""
    save_dir = tmp_path / "data"

    with fake_rcsb(FakeRCSB(files=good_files())) as fake:
        result = downloader(tmp_path).download_protein("1hsg", str(save_dir), "mmcif")

    assert fake.gets == ["https://files.rcsb.org/download/1HSG.cif"], fake.gets
    assert Path(result["file_path"]).name == "1HSG.cif"
    assert set(result) == {"file_path", "checksum", "source_url", "cached"}
    assert result["cached"] is False
    assert result["source_url"].endswith("1HSG.cif")
    assert len(result["checksum"]) == 32


def test_a_ligand_download_uses_the_ideal_file_url_and_the_callers_case_locally(tmp_path):
    """The request goes to `files.rcsb.org/ligands/view/<ID>_ideal.<format>` with the id
    uppercased — but the *local* file keeps the caller's own case (`hem` gives `hem.sdf`),
    because the file name comes from the raw token. Pinned as it stands: the cache is keyed by
    that same name, so `hem` and `HEM` are two cache entries."""
    save_dir = tmp_path / "data"

    with fake_rcsb(FakeRCSB(files=good_files())) as fake:
        result = downloader(tmp_path).download_ligand("hem", str(save_dir), "sdf")

    assert fake.gets == ["https://files.rcsb.org/ligands/view/HEM_ideal.sdf"], fake.gets
    assert Path(result["file_path"]).name == "hem.sdf"
    assert Path(result["file_path"]).read_bytes() == GOOD_SDF
    assert result["cached"] is False


def test_a_sound_cached_file_is_served_without_a_second_request(tmp_path):
    """The second call for the same file copies the cached bytes into `save_dir` and reports
    `cached: True`, with no request made."""
    down = downloader(tmp_path)
    save_dir = tmp_path / "data"

    with fake_rcsb(FakeRCSB(files=good_files())) as fake:
        first = down.download_ligand("HEM", str(save_dir), "sdf")
        second = down.download_ligand("HEM", str(save_dir), "sdf")

    assert len(fake.gets) == 1, fake.gets
    assert first["cached"] is False and second["cached"] is True
    assert first["checksum"] == second["checksum"]
    assert (tmp_path / "cache" / "HEM.sdf").read_bytes() == GOOD_SDF


def test_a_transport_failure_is_a_runtime_error_naming_the_identifier(tmp_path):
    """A failed protein request becomes `RuntimeError("Failed to download <id>: ...")`."""
    with fake_rcsb(FakeRCSB(files={"1HSG.pdb": (500, b"server error")})):
        with pytest.raises(RuntimeError, match="Failed to download 1HSG"):
            downloader(tmp_path).download_protein("1HSG", str(tmp_path / "data"), "pdb")


# ---------------------------------------------------------------------------
# The search
# ---------------------------------------------------------------------------

def test_the_search_posts_a_text_chem_query_and_returns_ranked_candidates(tmp_path):
    """The payload is a `text_chem` terminal query over `chem_comp.name` with
    `return_type: "mol_definition"`, and each candidate is
    `{component_id, name, score}` in rank order."""
    with fake_rcsb(FakeRCSB(hits=["URE", "URX"])) as fake:
        candidates = downloader(tmp_path).search_ligands("urea")

    payload = fake.posts[0]
    assert payload["query"]["service"] == "text_chem"
    assert payload["query"]["parameters"]["attribute"] == "chem_comp.name"
    assert payload["query"]["parameters"]["value"] == "urea"
    assert payload["return_type"] == "mol_definition"
    assert [c["component_id"] for c in candidates] == ["URE", "URX"]
    assert set(candidates[0]) == {"component_id", "name", "score"}
    assert candidates[0]["score"] == 1.0


def test_an_empty_query_searches_nothing(tmp_path):
    """A blank name returns `[]` without a request."""
    with fake_rcsb(FakeRCSB(hits=["URE"])) as fake:
        assert downloader(tmp_path).search_ligands("   ") == []

    assert fake.posts == []


def test_no_hits_is_an_empty_list_not_an_error(tmp_path):
    """RCSB answers "no hits" with 204 and an empty body; the downloader turns that into
    `[]`."""
    with fake_rcsb(FakeRCSB(hits=[])):
        assert downloader(tmp_path).search_ligands("nothinglikethis") == []


def test_a_rejected_query_is_a_runtime_error_naming_the_query(tmp_path):
    """Every payload candidate failing gives `RuntimeError("Failed to search ligands for
    '<query>': ...")`."""
    with fake_rcsb(FakeRCSB(hits=["URE"], search_status=400)):
        with pytest.raises(RuntimeError, match="Failed to search ligands for 'urea'"):
            downloader(tmp_path).search_ligands("urea")


def test_resolve_ligand_name_passes_an_id_through_and_searches_a_name(tmp_path):
    """An id-shaped token is uppercased without a search; a longer name is resolved to the
    search's top hit; an unresolvable name is `None`."""
    with fake_rcsb(FakeRCSB(hits=["HEM", "HEC"])) as fake:
        down = downloader(tmp_path)
        assert down.resolve_ligand_name("hem") == "HEM"
        assert fake.posts == []
        assert down.resolve_ligand_name("protoporphyrin") == "HEM"
        assert down.resolve_ligand_name("") is None


# ---------------------------------------------------------------------------
# download_structures
# ---------------------------------------------------------------------------

RESULT_KEYS = {"protein_path", "ligand_paths", "sources", "checksums", "failed_ligands", "status"}


def test_download_structures_keeps_its_result_keys_and_writes_its_metadata_file(tmp_path):
    """The result's keys, the per-ligand lists in `sources`/`checksums`, and the metadata JSON
    written beside the files as `<protein_id>_download_meta.json`."""
    save_dir = tmp_path / "data"

    with fake_rcsb(FakeRCSB(files=good_files())):
        result = downloader(tmp_path).download_structures(
            protein_id="1HSG", ligand_ids=["HEM"], save_dir=str(save_dir),
        )

    assert RESULT_KEYS <= set(result), RESULT_KEYS - set(result)
    assert result["status"] == "ok"
    assert Path(result["protein_path"]).name == "1HSG.pdb"
    assert [Path(path).name for path in result["ligand_paths"]] == ["HEM.sdf"]
    assert result["sources"]["protein"].endswith("1HSG.pdb")
    assert len(result["sources"]["ligands"]) == 1
    assert len(result["checksums"]["ligands"]) == 1
    assert result["failed_ligands"] == []

    meta = json.loads((save_dir / "1HSG_download_meta.json").read_text(encoding="utf-8"))
    assert meta["protein_path"] == result["protein_path"]


def test_a_ligands_only_call_skips_the_protein_and_names_its_metadata_file(tmp_path):
    """With no `protein_id` nothing is downloaded for the protein, `protein_path` is `None`,
    and the metadata file is `ligands_download_meta.json`."""
    save_dir = tmp_path / "data"

    with fake_rcsb(FakeRCSB(files=good_files())) as fake:
        result = downloader(tmp_path).download_structures(
            ligand_ids=["HEM", "  "], save_dir=str(save_dir),
        )

    assert result["protein_path"] is None
    assert result["sources"]["protein"] is None
    assert [Path(path).name for path in result["ligand_paths"]] == ["HEM.sdf"]
    assert len(fake.gets) == 1, "a blank ligand token was requested"
    assert (save_dir / "ligands_download_meta.json").exists()


def test_one_failing_ligand_is_reported_and_the_others_are_kept(tmp_path):
    """A ligand that cannot be downloaded goes into `failed_ligands` as
    `{"ligand_id", "error"}` and is left out of `ligand_paths`; the rest of the batch stands."""
    save_dir = tmp_path / "data"

    with fake_rcsb(FakeRCSB(files=good_files())):
        result = downloader(tmp_path).download_structures(
            ligand_ids=["HEM", "ZZZZ"], save_dir=str(save_dir),
        )

    assert [Path(path).name for path in result["ligand_paths"]] == ["HEM.sdf"]
    assert [failure["ligand_id"] for failure in result["failed_ligands"]] == ["ZZZZ"]
    assert set(result["failed_ligands"][0]) == {"ligand_id", "error"}
