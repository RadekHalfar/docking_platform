"""The `StructureSource` port's contract: what every structure source promises
(`services/rcsb_downloader/structure_source.py`), checked on `FakeStructureSource` fed from the
recorded fixtures, on `RcsbStructureSource` over the recorded wire (`rcsb_wire.RecordedRcsb`, host
tier, no socket), and on `RcsbStructureSource` against RCSB itself (`-m integration`).

    python3 -m pytest tests/contract/22 -p no:cacheprovider
    python3 -m pytest tests/contract/22 -m integration -p no:cacheprovider

Stage 22 exit criterion 1 ("The contract suite `tests/contract/22/` passes for
`FakeStructureSource` and for `RcsbStructureSource` over recorded replies on the host tier, and
with `-m integration` for `RcsbStructureSource` against RCSB. Each of the three methods is covered,
along with a 404 and an unreachable host (in the live part, the search URL on a closed local
port …)"). The `mol` component format is not pinned; its live answer goes in the close report.

Expected values come from RCSB's own replies, recorded on 2026-12-18
(`docs/stages/22/rcsb-fixtures/`, read here by `rcsb_wire`, not through the code under test).

A further implementation joins by being listed in `tests/contract/implementations.py` (the
builder's file, not frozen) as `STRUCTURE_SOURCE_IMPLEMENTATIONS = [obj, ...]`, each object having
`id: str`, `scripted: bool` (True when it answers exactly the recorded replies and can be cut off
on every method), `build() -> StructureSource` (a source that knows the recorded world: 6LU7 as
PDB, HEM as SDF, the "urea" and "heme" searches, nothing else) and `unreachable() ->
StructureSource` (a source whose host cannot be reached: every method when `scripted`, at least
`search_components` otherwise), with the meaning `_Fake` below gives them.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rcsb_wire import (  # noqa: E402
    MISSING_COMPONENT_ID,
    MISSING_PDB_ID,
    NO_HITS_QUERY,
    SEARCH_URL,
    RecordedRcsb,
    Unreachable,
    recorded_body,
    recorded_hits,
)

from tests import harness  # noqa: E402

pytestmark = pytest.mark.acceptance

#: A closed local port: nothing listens there, so a connection is refused at once.
CLOSED_SEARCH_URL = "http://127.0.0.1:9/rcsbsearch/v2/query"


def _port():
    from services.rcsb_downloader import structure_source

    return structure_source


# ---------------------------------------------------------------------------
# implementations
# ---------------------------------------------------------------------------

class _Fake:
    id = "fake"
    scripted = True

    def build(self):
        return harness.fake_structure_source(**harness.structure_source_fixtures())

    def unreachable(self):
        cut = {key: harness.structure_source_error("SourceUnavailable", f"https://unreachable.test/{key}")
               for key in ("6LU7", "HEM", "urea", "heme", MISSING_PDB_ID, MISSING_COMPONENT_ID, NO_HITS_QUERY)}
        return harness.fake_structure_source(**harness.structure_source_fixtures(), fail=cut)


class _AdapterOverRecordedWire:
    """The real adapter; its `requests`-shaped client answers from the recorded replies."""

    id = "rcsb-recorded-wire"
    scripted = True

    def build(self):
        return _port().RcsbStructureSource(http=RecordedRcsb(), search_url=SEARCH_URL)

    def unreachable(self):
        return _port().RcsbStructureSource(http=Unreachable(), search_url=SEARCH_URL)


class _AdapterLive:
    """The real adapter against RCSB (integration tier: about ten requests in all)."""

    id = "rcsb-live"
    scripted = False

    def build(self):
        return _port().RcsbStructureSource()

    def unreachable(self):
        return _port().RcsbStructureSource(search_url=CLOSED_SEARCH_URL)


def _registered() -> list:
    if not (Path(__file__).resolve().parents[1] / "implementations.py").exists():
        return []
    from tests.contract import implementations

    return list(getattr(implementations, "STRUCTURE_SOURCE_IMPLEMENTATIONS", ()))


SCRIPTED = [_Fake(), _AdapterOverRecordedWire(), *[i for i in _registered() if i.scripted]]
EVERY = [*(pytest.param(i, id=i.id) for i in SCRIPTED),
         *(pytest.param(i, id=i.id, marks=pytest.mark.integration) for i in _registered() if not i.scripted),
         pytest.param(_AdapterLive(), id="rcsb-live", marks=pytest.mark.integration)]

every_source = pytest.mark.parametrize("impl", EVERY)
every_scripted_source = pytest.mark.parametrize("impl", SCRIPTED, ids=lambda i: i.id)


def _assert_typed(error, kind: str) -> None:
    """*error* is the port's *kind*, inside the family, carrying its URL, and no `requests` type."""
    port = _port()
    assert isinstance(error, getattr(port, kind)), type(error).__mro__
    assert isinstance(error, port.StructureSourceError) and isinstance(error, RuntimeError)
    assert not isinstance(error, requests.RequestException), type(error).__mro__
    assert isinstance(error.url, str) and error.url, f"{kind} carries no URL"


# ---------------------------------------------------------------------------
# search_components
# ---------------------------------------------------------------------------

@every_source
def test_a_search_finds_the_components_rcsb_found_in_its_order(impl):
    """The real-data example's search: "urea" gives today's candidates, in RCSB's order."""
    hits = impl.build().search_components("urea")

    assert isinstance(hits, list)
    assert [hit.component_id for hit in hits] == [identifier for identifier, _ in recorded_hits("urea")], (
        "the live search no longer matches docs/stages/22/rcsb-fixtures/search_urea.json; RCSB "
        "changed or the adapter did (re-record it if RCSB did)")
    assert hits[0].component_id == "URE" and hits[0].score == 1.0


@every_source
def test_each_hit_is_a_component_id_and_a_float_score(impl):
    hits = impl.build().search_components("heme")

    assert hits, "no hits for heme"
    for hit in hits:
        assert isinstance(hit.component_id, str) and hit.component_id, hit
        assert isinstance(hit.score, float) and 0.0 < hit.score <= 1.0, hit
    best = {hit.component_id for hit in hits if hit.score == 1.0}
    assert best == {identifier for identifier, score in recorded_hits("heme") if score == 1.0}


@every_scripted_source
@pytest.mark.parametrize("query", ["urea", "heme"])
def test_a_scripted_source_gives_the_recorded_hits_exactly(impl, query):
    hits = impl.build().search_components(query)

    assert [(hit.component_id, hit.score) for hit in hits] == recorded_hits(query)


@every_source
def test_a_search_with_no_hits_is_an_empty_list_not_an_error(impl):
    assert impl.build().search_components(NO_HITS_QUERY) == []


@every_source
def test_a_source_holds_the_three_methods_of_the_port(impl):
    source = impl.build()

    for method in ("search_components", "fetch_structure", "fetch_component"):
        assert callable(getattr(source, method, None)), method


# ---------------------------------------------------------------------------
# fetch_structure and fetch_component
# ---------------------------------------------------------------------------

@every_source
def test_fetch_structure_returns_the_entrys_file_byte_for_byte(impl):
    """The real-data example's download: 6LU7 as PDB has today's checksum."""
    body = impl.build().fetch_structure("6LU7", "pdb")

    assert isinstance(body, bytes)
    assert body == recorded_body("6LU7.pdb"), (
        "6LU7.pdb differs from docs/stages/22/rcsb-fixtures/6LU7.pdb; RCSB remediated the entry or "
        "the adapter changed the body (re-record it if RCSB did)")


@every_source
def test_fetch_component_returns_the_ideal_coordinates_byte_for_byte(impl):
    body = impl.build().fetch_component("HEM", "sdf")

    assert isinstance(body, bytes)
    assert body == recorded_body("HEM_ideal.sdf")
    assert b"M  END" in body


@every_source
def test_a_missing_entry_is_not_found_naming_its_url(impl):
    port = _port()

    with pytest.raises(port.NotFound) as caught:
        impl.build().fetch_structure(MISSING_PDB_ID, "pdb")

    _assert_typed(caught.value, "NotFound")
    assert MISSING_PDB_ID in caught.value.url, caught.value.url
    assert not isinstance(caught.value, (port.SourceUnavailable, port.BadResponse))


@every_source
def test_a_missing_component_is_not_found_naming_its_url(impl):
    """RCSB has no component UREA ("urea" is id-shaped but not an ID): a 404."""
    port = _port()

    with pytest.raises(port.NotFound) as caught:
        impl.build().fetch_component(MISSING_COMPONENT_ID, "sdf")

    _assert_typed(caught.value, "NotFound")
    assert MISSING_COMPONENT_ID in caught.value.url, caught.value.url


# ---------------------------------------------------------------------------
# an unreachable host
# ---------------------------------------------------------------------------

@every_source
def test_an_unreachable_search_is_source_unavailable(impl):
    """In the live part, the search URL is a closed local port."""
    port = _port()

    with pytest.raises(port.SourceUnavailable) as caught:
        impl.unreachable().search_components("urea")

    _assert_typed(caught.value, "SourceUnavailable")
    assert not isinstance(caught.value, port.NotFound)


@every_scripted_source
@pytest.mark.parametrize("call", ["structure", "component"])
def test_an_unreachable_fetch_is_source_unavailable(impl, call):
    port = _port()
    source = impl.unreachable()

    with pytest.raises(port.SourceUnavailable) as caught:
        if call == "structure":
            source.fetch_structure("6LU7", "pdb")
        else:
            source.fetch_component("HEM", "sdf")

    _assert_typed(caught.value, "SourceUnavailable")


# ---------------------------------------------------------------------------
# the port's names
# ---------------------------------------------------------------------------

def test_the_error_types_form_one_family_under_runtime_error():
    port = _port()

    assert issubclass(port.StructureSourceError, RuntimeError)
    kinds = ("NotFound", "SourceUnavailable", "BadResponse")
    for name in kinds:
        assert issubclass(getattr(port, name), port.StructureSourceError), name
        assert not issubclass(getattr(port, name), requests.RequestException), name
    for a in kinds:
        for b in kinds:
            if a != b:
                assert not issubclass(getattr(port, a), getattr(port, b)), (a, b)


def test_a_search_hit_carries_a_component_id_and_a_score():
    hit = _port().SearchHit(component_id="URE", score=1.0)

    assert (hit.component_id, hit.score) == ("URE", 1.0)
