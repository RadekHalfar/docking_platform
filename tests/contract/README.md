# Port contract suites

One folder per port, `tests/contract/<id>/`, holding the suite that the fake and every real
adapter of that port must pass, written against the port only.

The `acceptance-author` subagent is the only writer of this folder: it writes these tests during
`/plan-stage` from the stage's promise, they are frozen when the owner approves the stage, and they
change only after the owner types `/amend-acceptance`. The builder makes them pass by changing
product code, never by editing them.

Run a stage's set: `python3 -m pytest tests/contract/<id>`.
