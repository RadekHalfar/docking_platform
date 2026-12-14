"""Tool-call port doubles for builder tests (`common.tool_port.ToolServices`)."""

from __future__ import annotations

from unittest.mock import Mock

from common.tool_port import SERVICE_NAMES


def mock_tools(*args, healthy: bool = True, **call_kwargs) -> Mock:
    """A `ToolServices` whose `call(service, tool, arguments, timeout=...)` is a `Mock` built from
    *args* / *call_kwargs* (`return_value`, `side_effect`), so a test reads `tools.call.call_args`;
    `healthy()` reports *healthy* for the four services."""
    tools = Mock(spec=["call", "healthy"])
    tools.call = Mock(*args, **call_kwargs)
    tools.healthy = Mock(return_value=dict.fromkeys(SERVICE_NAMES, healthy))
    return tools
