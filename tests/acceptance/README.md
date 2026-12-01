# Acceptance tests

One folder per work item, `tests/acceptance/<id>/`, holding the checks that define "done" for
that item; the checklist that maps each exit criterion to its check is in
`docs/stages/<id>/acceptance.md`. Every test carries the `acceptance` marker, and those that drive
Docker also carry `docker`.

The `acceptance-author` subagent is the only writer of this folder: it writes these tests during
`/plan-stage` from the stage's promise, they are frozen when the owner approves the stage, and they
change only after the owner types `/amend-acceptance`. The builder makes them pass by changing
product code, never by editing them.

Run a stage's set: `python3 -m pytest tests/acceptance/<id>`.
