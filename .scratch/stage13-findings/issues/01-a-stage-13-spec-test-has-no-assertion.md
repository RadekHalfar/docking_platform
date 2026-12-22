# A Stage 13 spec test has no assertion, so Stage 1's guard fails the host suite

Status: closed (fixed by `36a11f2`, which added the assertions; found stale by R9)
Severity: medium (the host suite is red until it is fixed)

## Evidence
`tests/acceptance/13/test_stage13_injection.py::test_a_server_loads_nothing_from_the_environment`
(written at Stage 13's planning, commit `c1ed938`) builds three servers under a broken environment
and checks nothing: it passes by not raising. Stage 1's guard
`tests/acceptance/1/test_stage1_tiers_and_guards.py::test_no_test_in_the_suite_is_assertion_free`
scans every test file, gated or not, and fails on it:

    assertion-free tests:
      tests/acceptance/13/test_stage13_injection.py:246::test_a_server_loads_nothing_from_the_environment

Found in the full host run of `fix-v3-harness` (2026-12-14: 1 failed, 5867 passed, 518 skipped);
the failure predates that fix.

## Recommendation
Stage 13's checks are not frozen yet (status AWAITING APPROVAL): the acceptance-author adds an
assertion before `/approve-stage 13 14`, e.g. that each built server's `settings` equal the ones
passed (`tool_runtime_seconds == 5`) and that it holds no secret from the environment.
