# Per-item error entries carry raw exception text

Status: open (needs triage)
Severity: low
Found in: review R11 (R11-4), 2026-12-23, by reading the code.

## Evidence
`docs/security.md:60-64` promises that a failure which is not a refusal answers "internal error
(ref ...)", so library and OS messages stay in the log. That holds for an exception that escapes a
handler, but a *successful* reply's per-item `errors` list carries `str(e)` of any exception:

- `services/ligand_preparer/__init__.py:1077` (via `_error_entry`, `:95`), `:1021`, `:613-615`
- `services/protein_preparer/__init__.py:639-641`
- `services/moldina_runner/__init__.py:743-746` (`cannot run Moldina: {e}`)
- Open Babel's stderr inside `MCPToolError` messages (`ligand_preparer/__init__.py:733-735`)

Container paths and library or OS text therefore reach the caller. Host paths do not: the services
run in containers, and the caller already holds the shared secret.

## Recommendation
Either say so in `docs/security.md` (a per-item error names the cause, a crash does not), or reduce
these entries to a reference id as well. Deciding one way for all four services is the point.
