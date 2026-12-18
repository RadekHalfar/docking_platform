"""Characterisation for Stage 22: the `rcsb-downloader` service's Tool replies, and the requests it
sends RCSB, stay as they were before the `StructureSource` port (exit criterion 4).

Pinned from the code before Stage 22 (`0be30e4`, 2026-12-18) by running the real server and its real
handlers through Flask's test client, with RCSB's HTTP side replaced at the downloader's `http=`
seam by `char22_support.RcsbWorld` (real `requests.Response` objects, no socket). One reply per
Stage 14 contract example in `contracts/rcsb-downloader/examples/`, compared with the example
itself (paths moved to this run's folder; checksums are the MD5 of the bodies served), plus the
search fallback and the 404-by-name fallback.

    python3 -m pytest tests/characterization/22 -p no:cacheprovider
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest
from char22_support import FILES, REPO, RcsbWorld

from tests import harness

pytestmark = pytest.mark.acceptance

EXAMPLES = REPO / "contracts" / "rcsb-downloader" / "examples"
#: The save_dir every path-bearing example names.
EXAMPLE_SAVE_DIR = "/app/orchestrator_output/job_20261214_120000_s14ex1/downloads"
SEARCH_URL = "https://search.rcsb.org/rcsbsearch/v2/query"
LIGANDS_URL = "https://files.rcsb.org/ligands/view"
FILES_URL = "https://files.rcsb.org/download"


def _example(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def _payload(operator: str, value: str) -> dict:
    return {"query": {"type": "terminal", "service": "text_chem",
                      "parameters": {"attribute": "chem_comp.name", "operator": operator, "value": value}},
            "return_type": "mol_definition"}


def _md5(body: bytes) -> str:
    return hashlib.md5(body).hexdigest()


class Service:
    """The real `rcsb-downloader` server on a downloader whose HTTP is *world*; its work folder is
    `root`, so `root / "downloads"` is a valid `save_dir`."""

    def __init__(self, tmp_path: Path):
        from services.rcsb_downloader import RCSBDownloader

        self.root = tmp_path / "work"
        self.root.mkdir()
        self.world = RcsbWorld()
        downloader = RCSBDownloader(cache_dir=str(self.root / "cache"), http=self.world)
        self.client = harness.rcsb_downloader_server(self.root, downloader).app.test_client()

    @property
    def save_dir(self) -> str:
        return str(self.root / "downloads")

    def call(self, tool: str, arguments: dict) -> dict:
        reply = self.client.post("/mcp", json={"jsonrpc": "2.0", "id": "c22", "method": "tool_call",
                                               "params": {"name": tool, "arguments": arguments}},
                                 headers=harness.auth_headers())
        body = reply.get_json(silent=True)
        assert reply.status_code == 200 and isinstance(body, dict) and "result" in body, (reply.status_code, body)
        return body["result"]

    def path(self, name: str) -> str:
        return os.path.join(self.save_dir, name)

    def meta(self, name: str) -> dict:
        return json.loads((self.root / "downloads" / name).read_text(encoding="utf-8"))


@pytest.fixture
def service(tmp_path):
    return Service(tmp_path)


def _moved(example: dict, service: Service) -> dict:
    """*example* with its save_dir replaced by this run's and its checksums by the served bodies'."""
    text = json.dumps(example)
    for name in ("1HSG.pdb", "MK1.sdf"):
        text = text.replace(json.dumps(f"{EXAMPLE_SAVE_DIR}/{name}"), json.dumps(service.path(name)))
    moved = json.loads(text)
    if moved["checksums"]["protein"] is not None:
        moved["checksums"]["protein"] = _md5(FILES["1HSG.pdb"])
    moved["checksums"]["ligands"] = [_md5(FILES["MK1_ideal.sdf"]) for _ in moved["checksums"]["ligands"]]
    return moved


# ---------------------------------------------------------------------------
# search_ligands: search_ligands.ok.json, search_ligands.none.json
# ---------------------------------------------------------------------------

def test_search_ligands_ok_example_is_the_reply_to_its_request_example(service):
    request = _example("search_ligands_request.ok.json")

    reply = service.call("search_ligands", request)

    assert reply == _example("search_ligands.ok.json")
    assert service.world.calls == [("POST", SEARCH_URL, _payload("contains_words", "adenosine triphosphate"))]


def test_search_ligands_none_example_is_the_reply_to_a_search_rcsb_answers_204(service):
    reply = service.call("search_ligands", {"name": "indinavir"})

    assert reply == _example("search_ligands.none.json")
    assert service.world.calls == [("POST", SEARCH_URL, _payload("contains_words", "indinavir"))]


def test_a_refused_contains_words_search_falls_back_to_contains_phrase(service):
    reply = service.call("search_ligands", {"name": "refused words"})

    assert reply == {"query": "refused words", "candidates": [{"component_id": "HEM", "name": "HEM", "score": 1.0}]}
    assert service.world.calls == [("POST", SEARCH_URL, _payload("contains_words", "refused words")),
                                   ("POST", SEARCH_URL, _payload("contains_phrase", "refused words"))]


# ---------------------------------------------------------------------------
# download_structures: .ok, .partial, .failed
# ---------------------------------------------------------------------------

def test_download_structures_ok_example_is_the_reply_to_its_request_example(service):
    request = json.loads(json.dumps(_example("download_structures_request.ok.json")).replace(
        json.dumps(EXAMPLE_SAVE_DIR), json.dumps(service.save_dir)))

    reply = service.call("download_structures", request)

    assert reply == _moved(_example("download_structures.ok.json"), service)
    assert Path(reply["protein_path"]).read_bytes() == FILES["1HSG.pdb"]
    assert Path(reply["ligand_paths"][0]).read_bytes() == FILES["MK1_ideal.sdf"]
    assert service.meta("1HSG_download_meta.json") == reply
    assert service.world.calls == [("GET", f"{FILES_URL}/1HSG.pdb", None),
                                   ("GET", f"{LIGANDS_URL}/MK1_ideal.sdf", None)]


def test_download_structures_partial_example_is_the_reply_when_one_ligand_404s(service):
    reply = service.call("download_structures", {"protein_id": "1HSG", "ligand_ids": ["MK1", "00Z"],
                                                 "save_dir": service.save_dir})

    assert reply == _moved(_example("download_structures.partial.json"), service)
    assert service.meta("1HSG_download_meta.json") == reply
    assert service.world.calls == [("GET", f"{FILES_URL}/1HSG.pdb", None),
                                   ("GET", f"{LIGANDS_URL}/MK1_ideal.sdf", None),
                                   ("GET", f"{LIGANDS_URL}/00Z_ideal.sdf", None)]


def test_download_structures_failed_example_is_the_reply_when_the_only_ligand_404s(service):
    reply = service.call("download_structures", {"ligand_ids": ["00Z"], "save_dir": service.save_dir})

    assert reply == _example("download_structures.failed.json")
    assert service.meta("ligands_download_meta.json") == reply
    assert service.world.calls == [("GET", f"{LIGANDS_URL}/00Z_ideal.sdf", None)]


def test_an_id_shaped_name_that_404s_is_resolved_through_the_search(service):
    reply = service.call("download_structures", {"ligand_ids": ["urea"], "enable_name_resolution": True,
                                                 "save_dir": service.save_dir})

    assert reply == {
        "protein_path": None,
        "ligand_paths": [service.path("URE.sdf")],
        "sources": {"protein": None, "ligands": [f"{LIGANDS_URL}/URE_ideal.sdf"]},
        "checksums": {"protein": None, "ligands": [_md5(FILES["URE_ideal.sdf"])]},
        "failed_ligands": [],
        "name_resolutions": [{"query": "urea", "component_id": "URE", "via": "search_after_not_found"}],
        "status": "ok",
    }
    assert service.world.calls == [("GET", f"{LIGANDS_URL}/UREA_ideal.sdf", None),
                                   ("POST", SEARCH_URL, _payload("contains_words", "urea")),
                                   ("GET", f"{LIGANDS_URL}/URE_ideal.sdf", None)]
