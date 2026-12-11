"""Stage 14, EC4: `tools/list` is complete — all six Tools declare a `returns` map whose
top-level field names equal the result properties of their contract schema.

Host tier: each service's real server, built by `harness.stubbed_tool_server` (its chemistry,
binary or network replaced, so the two RDKit services build on the host), asked through Flask's
test client. Docker tier: the same question to the four services of a throwaway stack.

    python3 -m pytest tests/acceptance/14/test_stage14_tools_list.py -p no:cacheprovider
    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/14/test_stage14_tools_list.py -m docker -p no:cacheprovider
"""

from __future__ import annotations

import pytest
from stage14_support import ALL_TOOLS, SERVICE_OF_TOOL, result_properties, tools_list

from tests import harness

pytestmark = pytest.mark.acceptance


@pytest.mark.parametrize("tool", ALL_TOOLS)
def test_each_tool_declares_returns_equal_to_its_contracts_result_properties(tmp_path, tool):
    """EC4, host tier: the `returns` map served by `tools/list` names exactly the top-level
    result fields of `$defs[<tool>]` — no per-entry field listed flat beside them, none left out."""
    server = harness.stubbed_tool_server(SERVICE_OF_TOOL[tool], tmp_path)
    served = tools_list(server.app.test_client())

    assert tool in served, sorted(served)
    returns = served[tool].get("returns")
    assert isinstance(returns, dict) and returns, served[tool]
    assert set(returns) == result_properties(tool), (sorted(set(returns) ^ result_properties(tool)))


def test_every_service_lists_exactly_its_contracts_tools(tmp_path):
    """EC4 / EC1: the six Tools and no other are what the four services offer."""
    offered = {}
    for service in sorted(set(SERVICE_OF_TOOL.values())):
        offered[service] = set(tools_list(harness.stubbed_tool_server(service, tmp_path / service).app.test_client()))

    expected = {}
    for tool, service in SERVICE_OF_TOOL.items():
        expected.setdefault(service, set()).add(tool)
    assert offered == expected


@pytest.mark.docker
@pytest.mark.parametrize("service", sorted(set(SERVICE_OF_TOOL.values())))
def test_the_stacks_services_declare_the_same_returns(throwaway_stack, service):
    """EC4, docker tier: asked through `tools/list` of a real service in a throwaway stack."""
    import requests

    reply = requests.post(f"{throwaway_stack.url(service.replace('_', '-'))}/mcp",
                          json={"jsonrpc": "2.0", "id": "l", "method": "tools/list"},
                          headers=harness.auth_headers(throwaway_stack.secret), timeout=60)
    assert reply.status_code == 200, reply.text
    served = {tool["name"]: tool for tool in reply.json()["result"]["tools"]}

    for tool, owner in SERVICE_OF_TOOL.items():
        if owner == service:
            assert set(served[tool].get("returns") or {}) == result_properties(tool), tool
