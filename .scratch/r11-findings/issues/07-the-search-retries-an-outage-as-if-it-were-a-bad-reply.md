# The search retries an outage as if it were a bad reply

Status: open (needs triage)
Severity: low
Found in: review R11 (R11-12), 2026-12-23, by reading the code.

## Evidence
`RcsbStructureSource.search_components` (`services/rcsb_downloader/structure_source.py:155-159`)
retries its `contains_phrase` query after any `StructureSourceError`, `SourceUnavailable` included.
When RCSB is down, the caller therefore waits twice the 30 s timeout and is told about the second
failure, with the first cause gone.

## Recommendation
Retry only on `BadResponse` (a reply the adapter could not read), and let `SourceUnavailable`
through on the first attempt.
