"""Where structures come from: the `StructureSource` port and its RCSB adapter.

RCSB is a true-external dependency, so the downloader reaches it only through this port. The
port is the network side alone: the body checks, the cache and the tool replies stay in the
downloader. `RcsbStructureSource` is the one module of the package that knows `requests`; every
failure leaves it as a `StructureSourceError` carrying the URL it called.

Also here: `is_probable_component_id`, the one shape check for RCSB chemical component IDs,
which the downloader and the CLI both use.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Protocol

import requests

#: RCSB's file and search endpoints.
FILES_URL = "https://files.rcsb.org/download"
LIGANDS_URL = "https://files.rcsb.org/ligands/view"
DEFAULT_SEARCH_URL = "https://search.rcsb.org/rcsbsearch/v2/query"

_COMPONENT_ID = re.compile(r"[A-Za-z0-9]+")


def structure_url(pdb_id: str, fmt: str) -> str:
    """RCSB's URL of entry *pdb_id* as a *fmt* file (``pdb`` or ``cif``)."""
    return f"{FILES_URL}/{pdb_id}.{fmt}"


def component_url(component_id: str, fmt: str) -> str:
    """RCSB's URL of the ideal coordinates of component *component_id* as a *fmt* file."""
    return f"{LIGANDS_URL}/{component_id}_ideal.{fmt}"


def is_probable_component_id(value: Optional[str], *, max_length: int = 5) -> bool:
    """True when *value*, surrounding space aside, is 1 to *max_length* ASCII letters or digits:
    the shape of an RCSB chemical component ID (RCSB issues five-character IDs once the
    three-character ones run out; the CLI keeps its own limit of four)."""
    token = (value or "").strip()
    return 0 < len(token) <= max_length and bool(_COMPONENT_ID.fullmatch(token))


@dataclass(frozen=True)
class SearchHit:
    """One component the search found, with RCSB's relevance score (best first)."""

    component_id: str
    score: float


class StructureSourceError(RuntimeError):
    """A structure source could not answer; `url` is what it called."""

    def __init__(self, message: str, *, url: str):
        super().__init__(message)
        self.url = url


class NotFound(StructureSourceError):
    """The source has no such entry or component (RCSB: HTTP 404)."""


class SourceUnavailable(StructureSourceError):
    """The source could not be reached or failed on its side (connection, timeout, TLS, 5xx)."""


class BadResponse(StructureSourceError):
    """The source answered, but not with something the port can read (another HTTP error, a
    search reply that is not JSON)."""


class StructureSource(Protocol):
    """Search RCSB-style chemical components and fetch structure and component files."""

    def search_components(self, query: str) -> List[SearchHit]:
        """The components whose name matches *query*, best first; `[]` when none."""
        ...

    def fetch_structure(self, pdb_id: str, fmt: str) -> bytes:
        """Entry *pdb_id*'s file in *fmt* (`pdb` or `cif`)."""
        ...

    def fetch_component(self, component_id: str, fmt: str) -> bytes:
        """Component *component_id*'s ideal coordinates in *fmt* (`sdf` or `mol`)."""
        ...


def _search_payload(operator: str, query: str) -> Dict[str, Any]:
    # Only the text_chem service is valid here, and mol_definition is the documented return type
    # for chemical component searches: chem_comp makes RCSB inject a default sort its own schema
    # then rejects with 400.
    return {
        "query": {
            "type": "terminal",
            "service": "text_chem",
            "parameters": {"attribute": "chem_comp.name", "operator": operator, "value": query},
        },
        "return_type": "mol_definition",
    }


def _typed(error: requests.RequestException, url: str, message: str) -> StructureSourceError:
    """The port's error for a `requests` failure at *url*."""
    status = getattr(getattr(error, "response", None), "status_code", None)
    if isinstance(error, requests.HTTPError) and isinstance(status, int):
        if status == 404:
            return NotFound(message, url=url)
        if status < 500:
            return BadResponse(message, url=url)
    if isinstance(error, requests.exceptions.InvalidJSONError):
        return BadResponse(message, url=url)
    return SourceUnavailable(message, url=url)


def _hits(document: Any, url: str) -> List[SearchHit]:
    if not isinstance(document, dict):
        raise BadResponse(f"search reply is not a JSON object: {str(document)[:200]}", url=url)
    result_set = document.get("result_set") or []
    unreadable = f"search reply has an unreadable result_set: {str(result_set)[:200]}"
    if not isinstance(result_set, list):
        raise BadResponse(unreadable, url=url)
    hits = []
    try:
        for entry in result_set:
            identifier = str(entry.get("identifier", "")).strip().upper()
            if identifier:
                hits.append(SearchHit(component_id=identifier, score=float(entry.get("score") or 0.0)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise BadResponse(unreadable, url=url) from exc
    return hits


class RcsbStructureSource:
    """`StructureSource` over RCSB's public APIs.

    *http* is a `requests`-shaped client (`get(url, timeout=...)`, `post(url, json=...,
    timeout=...)`), by default the `requests` module. The search goes to *search_url*, else
    `RCSB_SEARCH_URL`, else RCSB's own; it asks `contains_words` first and `contains_phrase` when
    that fails for any reason.
    """

    def __init__(self, http: Any = None, *, search_url: Optional[str] = None, timeout: float = 30):
        self._http = http
        self.search_url = search_url or os.getenv("RCSB_SEARCH_URL", DEFAULT_SEARCH_URL)
        self.timeout = timeout

    @property
    def _web(self) -> Any:
        return requests if self._http is None else self._http

    def search_components(self, query: str) -> List[SearchHit]:
        try:
            return self._search("contains_words", query)
        except StructureSourceError:
            return self._search("contains_phrase", query)

    def _search(self, operator: str, query: str) -> List[SearchHit]:
        url = self.search_url
        try:
            response = self._web.post(url, json=_search_payload(operator, query), timeout=self.timeout)
            response.raise_for_status()
            # RCSB answers "no hits" with 204 and an empty body, not JSON.
            if response.status_code == 204 or not response.content.strip():
                return []
            document = response.json()
        except requests.HTTPError as exc:
            body = (exc.response.text if exc.response is not None else "")[:400]
            raise _typed(exc, url, f"{exc}; response={body}") from exc
        except requests.RequestException as exc:
            raise _typed(exc, url, str(exc)) from exc
        except ValueError as exc:
            raise BadResponse(f"search reply is not JSON: {exc}", url=url) from exc
        return _hits(document, url)

    def fetch_structure(self, pdb_id: str, fmt: str) -> bytes:
        return self._get(structure_url(pdb_id, fmt))

    def fetch_component(self, component_id: str, fmt: str) -> bytes:
        return self._get(component_url(component_id, fmt))

    def _get(self, url: str) -> bytes:
        try:
            response = self._web.get(url, timeout=self.timeout)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise _typed(exc, url, str(exc)) from exc
        return response.content
