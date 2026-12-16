"""Stage 17, EC3 (R5-24) on the host: the request-body limit is a server setting, read from
`MCP_MAX_REQUEST_BODY_BYTES` (default 8 MiB), and `MCPServer.run` hands it to waitress as
`max_request_body_size`, so waitress answers 413 before buffering an oversized body. The 413
itself, from a running service, is `test_stage17_docker.py`.

Host tier; `waitress.serve` is replaced for the test, so nothing listens.

    python3 -m pytest tests/acceptance/17/test_stage17_body_limit.py -p no:cacheprovider
"""

from __future__ import annotations

import pytest
from stage17_support import DEFAULT_BODY_LIMIT

from tests import harness

pytestmark = pytest.mark.acceptance


@pytest.fixture
def served(monkeypatch):
    """Every `waitress.serve` call: its keyword arguments."""
    calls = []
    monkeypatch.setattr("waitress.serve", lambda app, **kwargs: calls.append(kwargs))
    return calls


def test_the_default_limit_is_8_mib():
    """EC3: "`ServerSettings.max_request_body_bytes` … default 8 MiB"."""
    from common.config import ServerSettings

    assert ServerSettings().max_request_body_bytes == DEFAULT_BODY_LIMIT == 8388608


def test_run_passes_the_limit_to_waitress(served):
    """EC3: "`MCPServer.run` passes the limit to waitress as `max_request_body_size`"."""
    server = harness.probe_server([], max_request_body_bytes=4096)

    server.run()

    assert len(served) == 1
    assert served[0]["max_request_body_size"] == 4096


def test_run_passes_the_default_limit_too(served):
    """Without a setting the server still bounds the body (waitress's own default is 1 GiB)."""
    harness.probe_server([]).run()

    assert served[0]["max_request_body_size"] == DEFAULT_BODY_LIMIT


def test_a_service_reads_the_limit_from_the_environment(monkeypatch):
    """EC3: "env `MCP_MAX_REQUEST_BODY_BYTES`" — what a service's `main()` reads."""
    from common.mcp_bootstrap import load_server_config

    monkeypatch.setenv("MCP_SHARED_SECRET", harness.TEST_SECRET)
    monkeypatch.setenv("MCP_MAX_REQUEST_BODY_BYTES", "1048576")

    settings, _secret = load_server_config()

    assert settings.max_request_body_bytes == 1048576


def test_without_the_variable_a_service_uses_the_default(monkeypatch):
    from common.mcp_bootstrap import load_server_config

    monkeypatch.setenv("MCP_SHARED_SECRET", harness.TEST_SECRET)
    monkeypatch.delenv("MCP_MAX_REQUEST_BODY_BYTES", raising=False)

    settings, _secret = load_server_config()

    assert settings.max_request_body_bytes == DEFAULT_BODY_LIMIT


def test_a_value_that_is_not_a_number_stops_the_service_naming_the_variable(monkeypatch):
    """`common.config`'s rule for every numeric server variable: a bad value stops the service at
    startup with the variable named (`ConfigError`)."""
    from common.config import ConfigError
    from common.mcp_bootstrap import load_server_config

    monkeypatch.setenv("MCP_SHARED_SECRET", harness.TEST_SECRET)
    monkeypatch.setenv("MCP_MAX_REQUEST_BODY_BYTES", "lots")

    with pytest.raises(ConfigError) as caught:
        load_server_config()

    assert caught.value.variable == "MCP_MAX_REQUEST_BODY_BYTES"
