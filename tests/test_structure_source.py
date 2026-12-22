"""`services.rcsb_downloader.structure_source` and its fake: the parts the port's contract suite
(`tests/contract/22/`) leaves open (messages, a 4xx that is not a 404, the fake's lookups)."""

from __future__ import annotations

import json

import pytest
import requests

from services.rcsb_downloader.structure_source import (
    BadResponse,
    NotFound,
    RcsbStructureSource,
    SearchHit,
    SourceUnavailable,
    StructureSourceError,
    component_url,
    structure_url,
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


@pytest.mark.parametrize("value, expected", [("A", True), ("", False), ("ABCDE", True), ("ABCDEF", False)])
def test_component_ids_are_one_to_max_length_characters(value, expected):
    from services.rcsb_downloader.structure_source import is_probable_component_id

    assert is_probable_component_id(value) is expected


@pytest.mark.parametrize("status, kind", [(499, BadResponse), (500, SourceUnavailable), (403, BadResponse)])
def test_the_status_decides_the_kind_and_the_error_keeps_message_and_url(status, kind):
    url = "https://files.rcsb.org/download/6LU7.pdb"

    with pytest.raises(kind) as caught:
        RcsbStructureSource(http=_Http((status, b"x"))).fetch_structure("6LU7", "pdb")

    assert caught.value.url == url and f"{status}" in str(caught.value)


def test_a_search_404_is_not_found_and_a_non_json_body_is_a_bad_response():
    with pytest.raises(NotFound) as missing:
        RcsbStructureSource(http=_Http((404, b"gone")), search_url=SEARCH).search_components("urea")
    with pytest.raises(BadResponse) as unreadable:
        RcsbStructureSource(http=_Http((200, b"<html>maintenance</html>")), search_url=SEARCH).search_components("urea")

    assert missing.value.url == unreadable.value.url == SEARCH
    assert "Expecting value" in str(unreadable.value)


class _OddReply:
    """A reply from a client that is not `requests`: its `json()` raises a plain ValueError."""

    status_code, content = 200, b"?"

    def raise_for_status(self):
        return None

    def json(self):
        raise ValueError("no JSON here")


def test_a_reply_whose_json_fails_with_value_error_is_a_bad_response():
    class Http:
        def post(self, url, json=None, timeout=None):  # noqa: A002
            return _OddReply()

    with pytest.raises(BadResponse) as caught:
        RcsbStructureSource(http=Http(), search_url=SEARCH).search_components("urea")

    assert caught.value.url == SEARCH
    assert str(caught.value) == "search reply is not JSON: no JSON here"


def test_a_search_reply_that_is_not_an_object_names_its_start():
    document = "[" + ", ".join(["1"] * 200) + "]"

    with pytest.raises(BadResponse) as caught:
        RcsbStructureSource(http=_Http((200, document.encode())), search_url=SEARCH).search_components("urea")

    assert caught.value.url == SEARCH
    assert str(caught.value) == f"search reply is not a JSON object: {str([1] * 200)[:200]}"


def test_a_hit_without_a_score_scores_zero():
    hits = RcsbStructureSource(http=_Http((200, b'{"result_set": [{"identifier": "URE"}]}')),
                               search_url=SEARCH).search_components("urea")

    assert hits == [SearchHit("URE", 0.0)]


def test_a_204_is_no_hits_whatever_its_body():
    assert RcsbStructureSource(http=_Http((204, b"ignored")), search_url=SEARCH).search_components("urea") == []


def test_an_http_error_without_a_reply_names_an_empty_body():
    with pytest.raises(SourceUnavailable) as caught:
        RcsbStructureSource(http=_Http(requests.HTTPError("boom")), search_url=SEARCH).search_components("urea")

    assert str(caught.value) == "boom; response="


def test_a_long_reply_body_is_cut_to_400_characters():
    with pytest.raises(SourceUnavailable) as caught:
        RcsbStructureSource(http=_Http((503, b"b" * 500)), search_url=SEARCH).search_components("urea")

    assert str(caught.value).endswith("; response=" + "b" * 400)


def test_the_search_url_comes_from_the_environment_when_not_given(monkeypatch):
    monkeypatch.setenv("RCSB_SEARCH_URL", "https://mirror.test/query")

    assert RcsbStructureSource().search_url == "https://mirror.test/query"


def test_the_timeout_goes_with_every_request():
    seen = []

    class Http:
        def post(self, url, json=None, timeout=None):  # noqa: A002
            seen.append(timeout)
            return _response(url, 204)

        def get(self, url, timeout=None):
            seen.append(timeout)
            return _response(url, 200, b"body")

    source = RcsbStructureSource(http=Http(), search_url=SEARCH, timeout=7)
    source.search_components("urea")
    source.fetch_component("HEM", "sdf")

    assert seen == [7, 7]


def test_the_fakes_not_found_names_the_url():
    with pytest.raises(NotFound) as caught:
        FakeStructureSource().fetch_component("ATP", "sdf")

    assert str(caught.value) == "404 Not Found: https://files.rcsb.org/ligands/view/ATP_ideal.sdf"


def test_the_downloader_asks_the_source_it_is_given(tmp_path):
    from services.rcsb_downloader import RCSBDownloader

    fake = FakeStructureSource(searches={"urea": [("URE", 1.0)]})

    assert RCSBDownloader(cache_dir=str(tmp_path), source=fake, http=_Http(AssertionError("wire used"))).source is fake
    assert RCSBDownloader(source=fake).search_ligands("urea")[0]["component_id"] == "URE"


def test_a_protein_the_source_cannot_deliver_names_the_entry_and_the_reason(tmp_path):
    from common.tool_errors import MCPToolError
    from services.rcsb_downloader import RCSBDownloader

    fake = FakeStructureSource(fail={"6LU7": SourceUnavailable("connection refused", url="https://x.test/")})

    with pytest.raises(MCPToolError) as caught:
        RCSBDownloader(source=fake).download_protein("6LU7", str(tmp_path))

    assert str(caught.value) == "Failed to download 6LU7: connection refused"


def test_an_unusable_body_names_the_url_it_came_from(tmp_path):
    from services.rcsb_downloader import InvalidStructureBody, RCSBDownloader

    fake = FakeStructureSource(structures={"6LU7.pdb": b"HEADER only\n"})

    with pytest.raises(InvalidStructureBody) as caught:
        RCSBDownloader(source=fake).download_protein("6LU7", str(tmp_path))

    assert "from https://files.rcsb.org/download/6LU7.pdb is not usable" in str(caught.value)


def test_a_missing_protein_names_the_entry_and_the_404(tmp_path):
    from common.tool_errors import MCPToolError
    from services.rcsb_downloader import RCSBDownloader

    with pytest.raises(MCPToolError) as caught:
        RCSBDownloader(source=FakeStructureSource()).download_protein("0000", str(tmp_path))

    assert str(caught.value) == "Failed to download 0000: 404 Not Found: https://files.rcsb.org/download/0000.pdb"


@pytest.mark.parametrize("document", [
    b'{"result_set": ["URE"]}',
    b'{"result_set": {"identifier": "URE"}}',
    b'{"result_set": [{"identifier": "URE", "score": "high"}]}',
    b'{"result_set": [{"identifier": "URE", "score": [1]}]}',
    b'{"result_set": 7}',
])
def test_a_search_reply_with_an_unreadable_hit_is_a_bad_response(document):
    with pytest.raises(BadResponse) as caught:
        RcsbStructureSource(http=_Http((200, document)), search_url=SEARCH).search_components("urea")

    assert caught.value.url == SEARCH
    assert str(caught.value).startswith("search reply has an unreadable result_set: ")


def test_the_file_urls_are_rcsbs():
    assert structure_url("6LU7", "pdb") == "https://files.rcsb.org/download/6LU7.pdb"
    assert component_url("HEM", "sdf") == "https://files.rcsb.org/ligands/view/HEM_ideal.sdf"


def test_the_fakes_search_hits_are_normalised_as_the_adapters_are():
    """Stripped and upper-cased, and a hit without an id dropped, as `RcsbStructureSource` reads RCSB."""
    fake = FakeStructureSource(searches={"heme": [(" hem ", 1.0), ("", 0.9), ("hec", 0.5)]})

    assert fake.search_components("heme") == [SearchHit("HEM", 1.0), SearchHit("HEC", 0.5)]


def test_an_unreadable_result_set_is_named_by_its_first_200_characters():
    entries = ["x" * 10] * 30
    document = json.dumps({"result_set": entries}).encode()

    with pytest.raises(BadResponse) as caught:
        RcsbStructureSource(http=_Http((200, document)), search_url=SEARCH).search_components("urea")

    assert str(caught.value) == f"search reply has an unreadable result_set: {str(entries)[:200]}"
