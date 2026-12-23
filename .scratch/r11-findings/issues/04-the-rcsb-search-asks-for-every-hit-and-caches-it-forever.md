# The RCSB search asks for every hit and caches it forever

Status: open (needs triage)
Severity: low
Found in: review R11 (R11-6), 2026-12-23, by reading the code.

## Evidence
`services/rcsb_downloader/__init__.py:130` keeps `_ligand_name_cache` for the life of the process
and never evicts, and `search_components` sets no row limit in its request payload
(`:144-159`): `max_results` only slices what came back. A broad query ("acid") therefore pulls and
keeps RCSB's whole hit list, and a service left up accumulates one list per distinct query text.

No wrong result; a long-lived `rcsb-downloader` simply grows. The service has no
`deploy.resources` limit of its own either (`.scratch/r6-findings/issues/08`).

## Recommendation
Ask RCSB for a bounded row count (`request_options.paginate`) and cap the cache (size-bounded LRU).
Cheapest together with issue 08's other bounds.
