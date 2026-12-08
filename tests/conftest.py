"""Shared pytest fixtures for test-suite mock setup."""

import os
from unittest.mock import Mock

import pytest

from tests.suite_plugin import (  # noqa: F401  (the suite's hooks; see tests/suite_plugin.py)
    pytest_addoption,
    pytest_collection_modifyitems,
    pytest_configure,
    pytest_unconfigure,
    throwaway_stack,
)


@pytest.fixture
def llm_client():
    """Provide a generic mock LLM client with a .generate method."""
    return Mock()


@pytest.fixture
def make_mcp_response():
    """Factory for standard JSON-RPC MCP HTTP responses."""

    def _make(*, result=None, error=None, request_id="test", status_code=200):
        response = Mock()
        response.status_code = status_code
        payload = {
            "jsonrpc": "2.0",
            "id": request_id,
        }
        if error is not None:
            payload["error"] = error
        else:
            payload["result"] = result or {}
        response.json.return_value = payload
        response.raise_for_status = Mock()
        return response

    return _make


@pytest.fixture
def umask_022():
    """Run with the usual umask, under which a plain mkdir gives 0o755.

    For the shared-directory checks: several uids
    write a session (the non-root GUI, the services, root containers), so
    shared directories must be 0o777
    whatever the umask."""
    old = os.umask(0o022)
    yield
    os.umask(old)


@pytest.fixture(autouse=True)
def _shared_http_session_unpatched():
    """Each test starts with ``common.mcp_client``'s shared session as made.

    ``monkeypatch.setattr(mcp_client._session, "post", ...)`` undoes itself by
    setting the method on the instance, where it hides every later test's
    patch of ``requests.Session.post``."""
    import sys

    mcp_client = sys.modules.get("common.mcp_client")
    if mcp_client is not None:
        vars(mcp_client._session).pop("post", None)


@pytest.fixture(autouse=True)
def _cli_logging_left_as_found():
    """A test that runs the CLI's ``main()`` in-process configures logging for
    this process: the verbosity filter lands on pytest's own capture handlers,
    which live for the whole session, and the CLI's verbosity is module state.
    Put both back, so a later test's caplog sees every record."""
    import logging
    import sys

    yield
    cli = sys.modules.get("nlp_orchestrator")
    if cli is None:
        return
    for handler in logging.getLogger().handlers:
        handler.removeFilter(cli.verbosity_filter)
    cli.current_verbosity = cli.VERBOSITY_NORMAL
