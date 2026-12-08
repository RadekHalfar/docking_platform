# A Stage 12 spec test leaves the shared HTTP session patched

Status: open, needs `/amend-acceptance 12` (fits Stage 12b, which amends the same checks)
Severity: low (tests only)

## Evidence
`tests/acceptance/12/test_stage12_parsing_rules.py` patches `mcp_client._session.post`. The undo leaves
`post` on the instance, which hides later patches of `requests.Session.post`: four tests of
`tests/test_llm_orchestrator.py` failed in the full suite. The autouse fixture
`_shared_http_session_unpatched` in `tests/conftest.py` works around it.

## Recommendation
Patch `requests.Session.post` in the spec test, then remove the fixture.
