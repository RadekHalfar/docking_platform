"""RCSB's HTTP side as recorded on 2026-12-18 (not a test module). Used by this port contract suite
and by `tests/acceptance/22`.

`RecordedRcsb` is a `requests`-shaped client (`get` and `post` only, the seam
`RcsbStructureSource(http=...)` takes) that answers from the real replies committed under
`docs/stages/22/rcsb-fixtures/`: `6LU7.pdb`, `HEM_ideal.sdf`, and the `contains_words` searches
"urea" and "heme". Every other file is RCSB's 404 (an HTML page, status 404), and every other search is RCSB's
"no hits" (HTTP 204, empty body). Answers are real `requests.Response` objects, so
`raise_for_status()` raises the real `requests.HTTPError`, as the network would.

`Unreachable` raises `requests.ConnectionError` on every call, as `requests` does when the host
cannot be reached. Neither opens a socket.

What the recorded files are, and how to record them again: `docs/stages/22/acceptance.md`
("Recorded fixtures").
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

REPO = Path(__file__).resolve().parents[3]
RECORDED = REPO / "docs" / "stages" / "22" / "rcsb-fixtures"

#: The recorded files and their MD5 when recorded (2026-12-18); `test_22_recorded_fixtures.py`
#: fails when one changes outside `/amend-acceptance 22`.
RECORDED_MD5 = {
    "6LU7.pdb": "875bd3a3c92676dd30e700addf617789",
    "HEM_ideal.sdf": "9cd61b39ed21d532d1cee9fb89dc29fe",
    "search_urea.json": "59561845a90c2b812b65db3531192781",
    "search_heme.json": "6df42342c2d23b0b949c19f728f541c2",
}

FILES_URL = "https://files.rcsb.org/download"
LIGANDS_URL = "https://files.rcsb.org/ligands/view"
SEARCH_URL = "https://search.rcsb.org/rcsbsearch/v2/query"

#: The shape of RCSB's 404 page (an HTML document; the one recorded on 2026-12-18 is ~1.2 kB).
HTML_404 = b"<!DOCTYPE html>\n<html>\n<head>\n    <meta charset=\"UTF-8\">\n<title>404</title></head>\n<body>Not Found</body></html>\n"

#: A search text RCSB finds nothing for (recorded: HTTP 204, empty body).
NO_HITS_QUERY = "zzqxnomoleculeiscalledthis"
#: Recorded 404s: no entry 0000, and no component UREA ("urea" is not a component ID).
MISSING_PDB_ID = "0000"
MISSING_COMPONENT_ID = "UREA"


def recorded_body(name: str) -> bytes:
    """A recorded file's bytes: `6LU7.pdb`, `HEM_ideal.sdf`, `search_urea.json`, `search_heme.json`."""
    return (RECORDED / name).read_bytes()


def recorded_hits(query: str) -> List[Tuple[str, float]]:
    """The recorded search reply for *query* ("urea" or "heme") as `(identifier, score)`, in RCSB's
    order."""
    document = json.loads(recorded_body(f"search_{query}.json"))
    return [(str(entry["identifier"]), float(entry["score"])) for entry in document["result_set"]]


def _response(url: str, status: int, content: bytes, reason: str) -> requests.Response:
    response = requests.Response()
    response.status_code, response._content, response.url, response.reason = status, content, url, reason
    response.encoding = "utf-8"
    return response


class RecordedRcsb:
    """`get` and `post` as `requests` has them, answering from the recorded files. `calls` logs
    `(method, url, json, timeout)`."""

    FILES: Dict[str, str] = {
        f"{FILES_URL}/6LU7.pdb": "6LU7.pdb",
        f"{LIGANDS_URL}/HEM_ideal.sdf": "HEM_ideal.sdf",
    }
    SEARCHES: Dict[str, str] = {"urea": "search_urea.json", "heme": "search_heme.json"}

    def __init__(self) -> None:
        self.calls: List[tuple] = []

    def get(self, url: str, timeout: Optional[float] = None, **_kwargs: Any) -> requests.Response:
        self.calls.append(("GET", url, None, timeout))
        name = self.FILES.get(url)
        if name is None:
            return _response(url, 404, HTML_404, "Not Found")
        return _response(url, 200, recorded_body(name), "OK")

    def post(self, url: str, json: Optional[dict] = None, timeout: Optional[float] = None,  # noqa: A002
             **_kwargs: Any) -> requests.Response:
        self.calls.append(("POST", url, json, timeout))
        parameters = ((json or {}).get("query") or {}).get("parameters") or {}
        name = self.SEARCHES.get(str(parameters.get("value", "")))
        if url != SEARCH_URL or name is None or parameters.get("operator") != "contains_words":
            return _response(url, 204, b"", "No Content")
        return _response(url, 200, recorded_body(name), "OK")


class Unreachable:
    """Every call fails as `requests` fails when nothing listens at the host."""

    def __init__(self) -> None:
        self.calls: List[tuple] = []

    def get(self, url: str, *args: Any, **kwargs: Any) -> requests.Response:
        self.calls.append(("GET", url))
        raise requests.ConnectionError(f"HTTPSConnectionPool: Max retries exceeded with url: {url} "
                                       "(Caused by NewConnectionError: [Errno 111] Connection refused)")

    def post(self, url: str, *args: Any, **kwargs: Any) -> requests.Response:
        self.calls.append(("POST", url))
        raise requests.ConnectionError(f"HTTPSConnectionPool: Max retries exceeded with url: {url} "
                                       "(Caused by NewConnectionError: [Errno 111] Connection refused)")
