# A Stage 12 spec test leaves the shared HTTP session patched

Status: resolved
Severity: low (tests only)

## Evidence
`tests/acceptance/12/test_stage12_parsing_rules.py` patches `mcp_client._session.post`. The undo leaves
`post` on the instance, which hides later patches of `requests.Session.post`: four tests of
`tests/test_llm_orchestrator.py` failed in the full suite. The autouse fixture
`_shared_http_session_unpatched` in `tests/conftest.py` works around it.

## Recommendation
Patch `requests.Session.post` in the spec test, then remove the fixture.

## Answer
The Stage 12 amendment moved the spec test's stub to `requests.Session.post`. The last test that patched the
shared session's instance, `tests/test_mcp_contract.py`, now patches the class too, so the autouse
fixture `_shared_http_session_unpatched` is gone from `tests/conftest.py`. The whole host suite passes without it.
