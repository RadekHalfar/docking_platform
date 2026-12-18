"""`services.rcsb_downloader.structure_source` and its fake: the parts the Stage 22 contract
suite leaves open (messages, a 4xx that is not a 404, the fake's lookups)."""

from __future__ import annotations

import pytest
import requests

from services.rcsb_downloader.structure_source import (
    BadResponse,
    NotFound,
    RcsbStructureSource,
    SearchHit,
    SourceUnavailable,
    StructureSourceError,
)
from services.rcsb_downloader.structure_source_fake import FakeStructureSource

SEARCH = "https://search.test/query"


def _response(url, status, content=b""):
    response = requests.Response()
    response.status_code, response._content, response.url = status, content, url
    response.reason = {200: "OK", 400: "Bad Request", 403: "Forbidden", 404: "Not Found"}.get(status, "Error")
    return response


class _Http:
    """Answers every call with *answer* (a status and body, or an exception to raise)."""

    def __init__(self, answer):
        self.answer = answer

    def _reply(self, url):
        if isinstance(self.answer, Exception):
            raise self.answer
        return _response(url, *self.answer)

    def get(self, url, timeout=None):
        return self._reply(url)

    def post(self, url, json=None, timeout=None):  # noqa: A002
        return self._reply(url)


def test_an_error_keeps_the_requests_text_and_names_its_url():
    with pytest.raises(NotFound) as caught:
        RcsbStructureSource(http=_Http((404, b"<html>404</html>"))).fetch_structure("0000", "pdb")

    assert caught.value.url == "https://files.rcsb.org/download/0000.pdb"
    assert "404 Client Error" in str(caught.value)


def test_a_client_error_other_than_404_is_a_bad_response():
    with pytest.raises(BadResponse):
        RcsbStructureSource(http=_Http((403, b"no"))).fetch_component("HEM", "sdf")


def test_an_http_error_without_a_readable_status_is_source_unavailable():
    """A client whose error carries a response without an int status (a stand-in, a proxy's
    reply) still gives a typed error."""
    error = requests.HTTPError("418")
    error.response = type("Reply", (), {"status_code": "teapot", "text": "short and stout"})()

    with pytest.raises(SourceUnavailable) as caught:
        RcsbStructureSource(http=_Http(error), search_url=SEARCH).search_components("urea")

    assert "short and stout" in str(caught.value)


def test_a_failed_search_names_the_reply_body():
    with pytest.raises(SourceUnavailable) as caught:
        RcsbStructureSource(http=_Http((503, b"maintenance window")), search_url=SEARCH).search_components("urea")

    assert "maintenance window" in str(caught.value)
    assert caught.value.url == SEARCH


def test_a_search_reply_without_a_result_set_has_no_hits():
    source = RcsbStructureSource(http=_Http((200, b'{"total_count": 0}')), search_url=SEARCH)

    assert source.search_components("urea") == []


def test_a_search_hit_without_an_identifier_is_skipped_and_ids_are_upper_case():
    body = b'{"result_set": [{"identifier": " ure ", "score": 1}, {"identifier": "", "score": 0.5}, {"score": 0.4}]}'

    hits = RcsbStructureSource(http=_Http((200, body)), search_url=SEARCH).search_components("urea")

    assert hits == [SearchHit(component_id="URE", score=1.0)]


def test_the_fake_answers_from_its_maps_and_is_not_found_otherwise():
    fake = FakeStructureSource(structures={"6LU7.pdb": b"pdb"}, components={"HEM.sdf": b"sdf"},
                               searches={"urea": [("URE", 1.0), ("UR2", 0.5)]})

    assert fake.fetch_structure("6LU7", "pdb") == b"pdb"
    assert fake.fetch_component("HEM", "sdf") == b"sdf"
    assert fake.search_components("urea") == [SearchHit("URE", 1.0), SearchHit("UR2", 0.5)]
    assert fake.search_components("other") == []
    with pytest.raises(NotFound) as caught:
        fake.fetch_structure("6LU7", "cif")
    assert "6LU7" in caught.value.url
    with pytest.raises(NotFound):
        fake.fetch_component("ATP", "sdf")


def test_the_fakes_failures_are_raised_for_any_call_naming_the_key():
    down = SourceUnavailable("down", url="https://x.test/")
    fake = FakeStructureSource(structures={"6LU7.pdb": b"pdb"}, fail={"6LU7": down, "urea": down, "HEM": down})

    for call in (lambda: fake.fetch_structure("6LU7", "pdb"), lambda: fake.search_components("urea"),
                 lambda: fake.fetch_component("HEM", "sdf")):
        with pytest.raises(SourceUnavailable):
            call()


def test_every_error_kind_is_a_structure_source_error_with_a_url():
    for kind in (NotFound, SourceUnavailable, BadResponse):
        error = kind("message", url="https://x.test/")
        assert isinstance(error, StructureSourceError) and error.url == "https://x.test/"
        assert str(error) == "message"
