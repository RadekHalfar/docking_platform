"""Stage 17, EC5 (names): `sanitize_filename` is injective over an allow-list,
`validate_pdb_id` is ASCII-only, and rcsb-downloader takes component ids of 1-5 ASCII
alphanumerics (stage4-findings 02) while a five-letter word that is not a component still
reaches name search through Stage 4's 404 fallback.

Host tier: `common.utils` directly; rcsb-downloader through its real server with RCSB stood in
(`harness.stubbed_tool_server`; the stand-in world gains component `A1I98` and a search for
`taxol`, see `docs/stages/17/acceptance.md`, "Harness needed").

    python3 -m pytest tests/acceptance/17/test_stage17_names.py -p no:cacheprovider
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote

import pytest
from stage17_support import make_layout, post, tool_call

from tests import harness

pytestmark = pytest.mark.acceptance

ALLOWED = re.compile(r"[A-Za-z0-9._%-]+")


def _sanitize(name):
    from common.utils import sanitize_filename

    return sanitize_filename(name)


def _valid_pdb_id(value):
    from common.utils import validate_pdb_id

    return validate_pdb_id(value)


# ---------------------------------------------------------------------------
# sanitize_filename
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["ATP", "MK1", "lig_a-1.2.sdf", "complex_2xATP", "A1I98", "x.y.z", "..."])
def test_a_name_of_allowed_characters_is_unchanged(name):
    """EC5: "keeps `[A-Za-z0-9._-]`" (and R5-8's note: no alphanumeric id changes name)."""
    assert _sanitize(name) == name


@pytest.mark.parametrize("name, encoded", [
    ("a/b", "a%2Fb"), ("a b", "a%20b"), ("a:b", "a%3Ab"), ("a\\b", "a%5Cb"), ("100%", "100%25"),
    ("é", "%C3%A9"), ("ATP$1", "ATP%241"), ("<x>", "%3Cx%3E"),
])
def test_every_other_character_is_percent_encoded_as_utf8_bytes(name, encoded):
    """EC5: "percent-encodes every other character (as UTF-8 bytes)"; `%` itself is encoded, or
    `a%2Fb` and `a/b` would meet. Hex digits compare case-insensitively."""
    assert _sanitize(name).upper() == encoded.upper()


TRICKY = ["a/b", "a_b", "a%2Fb", "a%2fb", "a b", "a+b", "a:b", "a\\b", "é", "é", "a..b", "a.b",
          "a\tb", "a~b", "a$b", "a;b", "a|b", "a`b", "../x", "..x", "x..", "ａ", "a‮b", "😀"]


def test_the_mapping_is_injective():
    """EC5: "the mapping is injective: `a/b` and `a_b` no longer collide"."""
    results = [_sanitize(name) for name in TRICKY]

    assert len(set(results)) == len(TRICKY), list(zip(TRICKY, results, strict=True))
    assert _sanitize("a/b") != _sanitize("a_b")


@pytest.mark.parametrize("name", TRICKY)
def test_a_result_decodes_back_to_its_name(name):
    """Injective because reversible: percent-decoding a result gives the name back."""
    assert unquote(_sanitize(name), encoding="utf-8", errors="strict") == name


@pytest.mark.parametrize("name", TRICKY + ["C:evil", "a\x7fb", " "])
def test_no_result_contains_a_separator_a_colon_or_nul(name):
    """EC5: "no result contains a path separator, `:` or NUL"; only the allow-list and `%`."""
    result = _sanitize(name)

    assert not set(result) & {"/", "\\", ":", "\x00"}, result
    assert ALLOWED.fullmatch(result), result


@pytest.mark.parametrize("name", ["", ".", "..", "\x00", "a\x00b", "a.sdf\x00.pdbqt"], ids=repr)
def test_nul_empty_dot_and_dotdot_raise_value_error(name):
    """EC5: "It raises `ValueError` for NUL, the empty string, `.` and `..`"."""
    with pytest.raises(ValueError):
        _sanitize(name)


# ---------------------------------------------------------------------------
# validate_pdb_id
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("value", ["1HSG", "1hsg", "6LU7", "9ZZZ", "ABCD", "0000"])
def test_four_ascii_alphanumerics_are_a_pdb_id(value):
    assert _valid_pdb_id(value) is True


@pytest.mark.parametrize("value", [
    "١٢٣٤",   # Arabic-Indic digits: str.isalnum() says yes
    "ＡＢＣＤ",   # full-width ABCD
    "1HSĞ", "1hsé", "①HSG",
    "1HSG\n", "1HS", "1HSGX", "", " 1HS", "1H-G", "1H_G",
], ids=repr)
def test_anything_else_is_not(value):
    """EC5: "`validate_pdb_id` accepts exactly `^[0-9A-Za-z]{4}$` (a non-ASCII "PDB ID" is
    rejected)" — and a trailing newline, which `$` alone would let through."""
    assert _valid_pdb_id(value) is False


# ---------------------------------------------------------------------------
# rcsb-downloader: component ids of 1-5 ASCII alphanumerics (stage4-findings 02)
# ---------------------------------------------------------------------------

@pytest.fixture
def rcsb(tmp_path):
    layout = make_layout(tmp_path)
    client = harness.stubbed_tool_server("rcsb_downloader", layout.job).app.test_client()

    def download(ligand_ids, **extra):
        status, body = post(client, tool_call("download_structures", {
            "ligand_ids": ligand_ids, "save_dir": str(layout.job / "downloads"), **extra}))
        assert status == 200 and "result" in body, body
        return body["result"]

    return download


def test_a_five_character_component_id_is_downloaded(rcsb):
    """EC5: "`rcsb-downloader` accepts component ids of 1-5 ASCII alphanumerics" — `A1I98` is
    one of the five-character ids RCSB now issues (the stand-in serves it)."""
    result = rcsb(["A1I98"])

    assert result["failed_ligands"] == [], result
    assert [Path(p).name for p in result["ligand_paths"]] == ["A1I98.sdf"], result


@pytest.mark.parametrize("ligand_id", ["A1I98X", "ÄTP", "A1/98", "AT P", "ATP?x"])
def test_anything_else_is_still_refused_before_rcsb_is_asked(rcsb, ligand_id):
    """The guard the check exists for (no odd character reaches the RCSB URL) stays: six
    characters, non-ASCII, a slash, a space or a query mark is an invalid id."""
    result = rcsb([ligand_id])

    assert result["ligand_paths"] == [], result
    [failed] = result["failed_ligands"]
    assert "Invalid ligand ID" in failed["error"], failed


def test_a_five_letter_word_that_is_no_component_reaches_name_search_after_its_404(rcsb):
    """EC5: "a five-letter word that is not a component still reaches name search through
    Stage 4's 404 fallback" — `taxol` is id-shaped now, RCSB has no component TAXOL, the search
    finds one (MK1 in the stand-in world)."""
    result = rcsb(["taxol"], enable_name_resolution=True)

    assert [Path(p).stem.upper() for p in result["ligand_paths"]] == ["MK1"], result
    assert result["name_resolutions"] == [
        {"query": "taxol", "component_id": "MK1", "via": "search_after_not_found"}], result
