"""Shared pieces of Stage 22's acceptance checks (not a test module).

- The recorded RCSB replies and the recorded wire come from `tests/contract/22/rcsb_wire.py`.
- `ScriptedHttp` is a `requests`-shaped client (`get` and `post` only, the seam
  `RcsbStructureSource(http=...)` takes) that gives scripted answers in order: a
  `(status, body)` pair becomes a real `requests.Response`, an exception instance is raised. It
  logs `(method, url, json, timeout)` for every call.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from typing import Any, List, Optional

import requests

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "contract" / "22"))

from rcsb_wire import (  # noqa: E402,F401  (re-exported for the checks)
    FILES_URL,
    HTML_404,
    LIGANDS_URL,
    SEARCH_URL,
    RecordedRcsb,
    recorded_body,
    recorded_hits,
)

#: A small, complete SDF record (passes the downloader's body check).
SMALL_SDF = (
    b"URE\n  stand-in\n\n"
    b"  1  0  0  0  0  0  0  0  0  0999 V2000\n"
    b"    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
    b"M  END\n$$$$\n"
)


def md5(body: bytes) -> str:
    return hashlib.md5(body).hexdigest()


def payload(operator: str, value: str) -> dict:
    """The search payload the downloader sent RCSB before Stage 22."""
    return {"query": {"type": "terminal", "service": "text_chem",
                      "parameters": {"attribute": "chem_comp.name", "operator": operator, "value": value}},
            "return_type": "mol_definition"}


def _response(url: str, status: int, content: bytes) -> requests.Response:
    response = requests.Response()
    response.status_code, response._content, response.url = status, content, url
    response.reason = {200: "OK", 204: "No Content", 400: "Bad Request", 404: "Not Found"}.get(status, "Error")
    response.encoding = "utf-8"
    return response


class ScriptedHttp:
    """Answers `get` from *gets* and `post` from *posts*, in order; the last answer repeats."""

    def __init__(self, gets: Optional[List[Any]] = None, posts: Optional[List[Any]] = None):
        self.gets = list(gets or [(404, HTML_404)])
        self.posts = list(posts or [(204, b"")])
        self.calls: List[tuple] = []

    def _answer(self, answers: List[Any], url: str) -> requests.Response:
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, BaseException):
            raise answer
        status, body = answer
        return _response(url, status, body)

    def get(self, url: str, timeout: Optional[float] = None, **_kwargs: Any) -> requests.Response:
        self.calls.append(("GET", url, None, timeout))
        return self._answer(self.gets, url)

    def post(self, url: str, json: Optional[dict] = None, timeout: Optional[float] = None,  # noqa: A002
             **_kwargs: Any) -> requests.Response:
        self.calls.append(("POST", url, json, timeout))
        return self._answer(self.posts, url)
