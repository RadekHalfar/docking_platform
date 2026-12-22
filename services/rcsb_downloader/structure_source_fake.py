"""An in-memory `StructureSource`, for tests and offline runs: it answers from the files and
search results it is given and never touches the network."""

from __future__ import annotations

from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from .structure_source import NotFound, SearchHit, StructureSourceError, component_url, structure_url


class FakeStructureSource:
    """A `StructureSource` over plain maps.

    - *structures*: `"<PDB_ID>.<fmt>"` → file bytes; *components*: `"<COMPONENT_ID>.<fmt>"` → file
      bytes (IDs as the source is asked for them);
    - *searches*: query text → `(component_id, score)` pairs, best first (ids stripped and
      upper-cased, an empty one dropped, as the RCSB adapter reads a reply);
    - *fail*: a PDB ID, component ID or query text → the error any call naming it raises.

    A fetch of anything absent is `NotFound` with RCSB's URL for it; a search for anything absent
    has no hits.
    """

    def __init__(self, structures: Optional[Mapping[str, bytes]] = None,
                 components: Optional[Mapping[str, bytes]] = None,
                 searches: Optional[Mapping[str, Sequence[Tuple[str, float]]]] = None, *,
                 fail: Optional[Mapping[str, StructureSourceError]] = None):
        self.structures: Dict[str, bytes] = dict(structures or {})
        self.components: Dict[str, bytes] = dict(components or {})
        self.searches: Dict[str, List[SearchHit]] = {
            query: [SearchHit(component_id=cid.strip().upper(), score=float(score)) for cid, score in hits
                    if cid.strip()]
            for query, hits in (searches or {}).items()
        }
        self.fail: Dict[str, StructureSourceError] = dict(fail or {})

    def _raise_if_failing(self, key: str) -> None:
        if key in self.fail:
            raise self.fail[key]

    def search_components(self, query: str) -> List[SearchHit]:
        self._raise_if_failing(query)
        return list(self.searches.get(query, []))

    def fetch_structure(self, pdb_id: str, fmt: str) -> bytes:
        return self._fetch(self.structures, pdb_id, fmt, structure_url(pdb_id, fmt))

    def fetch_component(self, component_id: str, fmt: str) -> bytes:
        return self._fetch(self.components, component_id, fmt, component_url(component_id, fmt))

    def _fetch(self, files: Mapping[str, bytes], identifier: str, fmt: str, url: str) -> bytes:
        self._raise_if_failing(identifier)
        body = files.get(f"{identifier}.{fmt}")
        if body is None:
            raise NotFound(f"404 Not Found: {url}", url=url)
        return body
