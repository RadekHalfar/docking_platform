"""Shared helpers for concise MCP tool and parameter declarations."""

from __future__ import annotations

from typing import Any, Callable, Sequence

from common.mcp_base import MCPServer, MCPTool
from common.schemas import MCPToolParameter


def tool_param(
    name: str,
    param_type: str,
    description: str,
    required: bool = False,
) -> MCPToolParameter:
    """Create an MCP tool parameter with a compact call site."""
    return MCPToolParameter(
        name=name,
        type=param_type,
        description=description,
        required=required,
    )


def build_tool_parameters(
    specs: Sequence[tuple[str, str, str] | tuple[str, str, str, bool]],
) -> list[MCPToolParameter]:
    """
    Build MCP tool parameters from compact tuple specs.

    Supported tuple forms:
    - (name, type, description)
    - (name, type, description, required)
    """
    parameters: list[MCPToolParameter] = []
    for spec in specs:
        if len(spec) == 3:
            name, param_type, description = spec
            required = False
        elif len(spec) == 4:
            name, param_type, description, required = spec
        else:
            raise ValueError(f"Invalid parameter spec length: {len(spec)}")
        parameters.append(tool_param(name, param_type, description, required))
    return parameters


def register_mcp_tool(
    server: MCPServer,
    *,
    name: str,
    description: str,
    handler: Any,
    parameters: Sequence[MCPToolParameter],
    returns: dict[str, Any] | None = None,
    on_timeout: Callable[[dict[str, Any]], bool | None] | None = None,
    path_arguments: Sequence[str] = (),
) -> MCPTool:
    """Create and register an MCP tool on the provided server; *path_arguments* name the
    arguments the server confines to one work folder (`MCPTool.path_arguments`)."""
    tool = MCPTool(
        name=name,
        description=description,
        parameters=list(parameters),
        handler=handler,
        returns=returns,
        on_timeout=on_timeout,
        path_arguments=tuple(path_arguments),
    )
    server.register_tool(tool)
    return tool
