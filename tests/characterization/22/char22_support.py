"""The RCSB world Stage 22's characterisation runs in (not a test module).

A `requests`-shaped HTTP client handed to `RCSBDownloader(http=...)`, the seam the downloader had
before Stage 22 and keeps for one release. It answers with real `requests.Response` objects, so
`raise_for_status()` raises the real `requests.HTTPError`, exactly as the network would. Every
call is logged, so a test can pin the URLs and payloads the service sends.

The world reproduces Stage 14's contract examples (`contracts/rcsb-downloader/examples/`):

- `1HSG.pdb` is `tests/fixtures/mini_protein.pdb`, `MK1_ideal.sdf` is `tests/fixtures/benzene.sdf`,
  `URE_ideal.sdf` is a small complete SDF record; every other file is a 404 with an HTML page;
- the search finds ATP, BA3, A1II9 (`search_ligands.ok.json`) and two more for "adenosine
  triphosphate", URE for "urea", and nothing (HTTP 204) for anything else, "indinavir" included
  (`search_ligands.none.json`);
- a search whose text is "refused words" answers HTTP 400 to the `contains_words` payload and
  finds HEM with the `contains_phrase` one.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "tests" / "fixtures"

SMALL_SDF = (
    b"URE\n  stand-in\n\n"
    b"  1  0  0  0  0  0  0  0  0  0999 V2000\n"
    b"    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
    b"M  END\n$$$$\n"
)
HTML_404 = b"<!DOCTYPE html>\n<html><head><title>404 Not Found</title></head><body>Not Found</body></html>\n"

FILES: Dict[str, bytes] = {
    "1HSG.pdb": (FIXTURES / "mini_protein.pdb").read_bytes(),
    "MK1_ideal.sdf": (FIXTURES / "benzene.sdf").read_bytes(),
    "URE_ideal.sdf": SMALL_SDF,
    "HEM_ideal.sdf": SMALL_SDF.replace(b"URE", b"HEM"),
}
SEARCHES: Dict[str, List[Dict[str, Any]]] = {
    "adenosine triphosphate": [
        {"identifier": "ATP", "score": 1.0},
        {"identifier": "BA3", "score": 0.9602035909111835},
        {"identifier": "A1II9", "score": 0.9379753486873079},
        {"identifier": "ADP", "score": 0.9},
        {"identifier": "AGS", "score": 0.8},
    ],
    "urea": [{"identifier": "URE", "score": 1.0}, {"identifier": "9U1", "score": 0.9171390262272224}],
}
REFUSED_WORDS = "refused words"


def _response(url: str, status: int, content: bytes, reason: str) -> requests.Response:
    response = requests.Response()
    response.status_code, response._content, response.url, response.reason = status, content, url, reason
    response.encoding = "utf-8"
    return response


class RcsbWorld:
    """`get` and `post` as `requests` has them; `calls` logs `(method, url, json)` in order."""

    def __init__(self) -> None:
        self.calls: List[tuple] = []

    def get(self, url: str, timeout: Optional[float] = None, **_kwargs: Any) -> requests.Response:
        self.calls.append(("GET", url, None))
        body = FILES.get(url.rsplit("/", 1)[-1])
        if body is None:
            return _response(url, 404, HTML_404, "Not Found")
        return _response(url, 200, body, "OK")

    def post(self, url: str, json: Optional[dict] = None, timeout: Optional[float] = None,  # noqa: A002
             **_kwargs: Any) -> requests.Response:
        self.calls.append(("POST", url, json))
        parameters = ((json or {}).get("query") or {}).get("parameters") or {}
        text = str(parameters.get("value", "")).lower()
        if text == REFUSED_WORDS:
            if parameters.get("operator") == "contains_words":
                return _response(url, 400, b'{"message": "refused"}', "Bad Request")
            return _response(url, 200, _dumps({"result_set": [{"identifier": "HEM", "score": 1.0}]}), "OK")
        hits = SEARCHES.get(text)
        if not hits:
            return _response(url, 204, b"", "No Content")
        return _response(url, 200, _dumps({"result_set": hits}), "OK")


def _dumps(document: Any) -> bytes:
    return json.dumps(document).encode()
