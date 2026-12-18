"""Stage 22 acceptance: `RcsbStructureSource`, the real adapter, keeps today's requests and turns
every failure into a typed error (exit criterion 3: "errors are typed, not raw `requests`
exceptions"; the design: "today's URLs, payloads and search fallback order, unchanged").

Host tier: the adapter's `http=` client is `stage22_support.ScriptedHttp` or the recorded wire,
both `requests`-shaped stand-ins answering with real `requests.Response` objects (no socket).

    python3 -m pytest tests/acceptance/22 -p no:cacheprovider
"""

from __future__ import annotations

import json
import os

import pytest
import requests
from stage22_support import (
    FILES_URL,
    HTML_404,
    LIGANDS_URL,
    SEARCH_URL,
    RecordedRcsb,
    ScriptedHttp,
    payload,
    recorded_body,
    recorded_hits,
)

pytestmark = pytest.mark.acceptance

DEFAULT_SEARCH_URL = "https://search.rcsb.org/rcsbsearch/v2/query"


def _port():
    from services.rcsb_downloader import structure_source

    return structure_source


def _source(http, **kwargs):
    return _port().RcsbStructureSource(http=http, **{"search_url": SEARCH_URL, **kwargs})


def _hits(*pairs) -> bytes:
    return json.dumps({"result_set": [{"identifier": i, "score": s} for i, s in pairs]}).encode()


# ---------------------------------------------------------------------------
# Today's requests
# ---------------------------------------------------------------------------

def test_the_adapter_fetches_todays_urls_with_a_30_second_timeout():
    http = RecordedRcsb()
    source = _source(http)

    assert source.fetch_structure("6LU7", "pdb") == recorded_body("6LU7.pdb")
    assert source.fetch_component("HEM", "sdf") == recorded_body("HEM_ideal.sdf")
    assert http.calls == [("GET", f"{FILES_URL}/6LU7.pdb", None, 30),
                          ("GET", f"{LIGANDS_URL}/HEM_ideal.sdf", None, 30)]


def test_the_other_two_formats_use_todays_urls():
    http = ScriptedHttp(gets=[(200, b"data_6LU7\n#\n")])
    source = _source(http)

    source.fetch_structure("6LU7", "cif")
    source.fetch_component("HEM", "mol")

    assert [call[1] for call in http.calls] == [f"{FILES_URL}/6LU7.cif", f"{LIGANDS_URL}/HEM_ideal.mol"]


def test_the_search_sends_todays_contains_words_payload_first():
    http = RecordedRcsb()

    hits = _source(http).search_components("urea")

    assert [(h.component_id, h.score) for h in hits] == recorded_hits("urea")
    assert http.calls == [("POST", SEARCH_URL, payload("contains_words", "urea"), 30)]


@pytest.mark.parametrize("first", [(400, b'{"message": "bad"}'), (503, b"busy"),
                                   requests.ConnectionError("reset")],
                         ids=["400", "503", "connection-error"])
def test_a_failed_contains_words_search_falls_back_to_contains_phrase(first):
    http = ScriptedHttp(posts=[first, (200, _hits(("HEM", 1.0), ("HEC", 0.5)))])

    hits = _source(http).search_components("refused words")

    assert [(h.component_id, h.score) for h in hits] == [("HEM", 1.0), ("HEC", 0.5)]
    assert [call[2] for call in http.calls] == [payload("contains_words", "refused words"),
                                                payload("contains_phrase", "refused words")]


@pytest.mark.parametrize("answer", [(204, b""), (200, b""), (200, b"  \n")], ids=["204", "empty", "blank"])
def test_no_hits_is_an_empty_list(answer):
    http = ScriptedHttp(posts=[answer])

    assert _source(http).search_components("nothing like this") == []
    assert len(http.calls) == 1


def test_the_timeout_given_is_the_timeout_sent():
    http = RecordedRcsb()
    source = _source(http, timeout=7)

    source.search_components("urea")
    source.fetch_structure("6LU7", "pdb")

    assert [call[3] for call in http.calls] == [7, 7]


def test_without_a_search_url_the_search_goes_to_rcsb_or_the_environments_search_url():
    """`RCSB_SEARCH_URL` over RCSB's own search URL, as before Stage 22."""
    http = ScriptedHttp()

    _port().RcsbStructureSource(http=http).search_components("urea")

    assert http.calls[0][1] == os.environ.get("RCSB_SEARCH_URL", DEFAULT_SEARCH_URL)


# ---------------------------------------------------------------------------
# Typed errors
# ---------------------------------------------------------------------------

GET_FAILURES = {
    "404": ((404, HTML_404), "NotFound"),
    "500": ((500, b"oops"), "SourceUnavailable"),
    "503": ((503, b"busy"), "SourceUnavailable"),
    "connection-refused": (requests.ConnectionError("refused"), "SourceUnavailable"),
    "timeout": (requests.Timeout("read timed out"), "SourceUnavailable"),
    "tls": (requests.exceptions.SSLError("certificate verify failed"), "SourceUnavailable"),
}
FETCHES = {
    "structure": (lambda s: s.fetch_structure("6LU7", "pdb"), f"{FILES_URL}/6LU7.pdb"),
    "component": (lambda s: s.fetch_component("HEM", "sdf"), f"{LIGANDS_URL}/HEM_ideal.sdf"),
}


@pytest.mark.parametrize("fetch", list(FETCHES))
@pytest.mark.parametrize("case", list(GET_FAILURES))
def test_a_failed_fetch_is_a_typed_error_carrying_its_url(case, fetch):
    port = _port()
    answer, kind = GET_FAILURES[case]
    call, url = FETCHES[fetch]

    with pytest.raises(port.StructureSourceError) as caught:
        call(_source(ScriptedHttp(gets=[answer])))

    error = caught.value
    assert isinstance(error, getattr(port, kind)), (case, type(error).__mro__)
    assert error.url == url
    assert not isinstance(error, requests.RequestException), type(error).__mro__


SEARCH_FAILURES = {
    "503-twice": ([(503, b"busy")], "SourceUnavailable"),
    "connection-refused": ([requests.ConnectionError("refused")], "SourceUnavailable"),
    "timeout": ([requests.Timeout("read timed out")], "SourceUnavailable"),
    "tls": ([requests.exceptions.SSLError("certificate verify failed")], "SourceUnavailable"),
    "not-json-twice": ([(200, b"<html>maintenance</html>")], "BadResponse"),
}


@pytest.mark.parametrize("case", list(SEARCH_FAILURES))
def test_a_failed_search_is_a_typed_error_carrying_its_url(case):
    port = _port()
    answers, kind = SEARCH_FAILURES[case]
    http = ScriptedHttp(posts=answers)

    with pytest.raises(port.StructureSourceError) as caught:
        _source(http).search_components("urea")

    error = caught.value
    assert isinstance(error, getattr(port, kind)), (case, type(error).__mro__)
    assert error.url == SEARCH_URL
    assert not isinstance(error, requests.RequestException), type(error).__mro__
    assert [call[2]["query"]["parameters"]["operator"] for call in http.calls] == ["contains_words", "contains_phrase"]
