"""The tool-call port's in-memory fake (`common.tool_port`)."""

from __future__ import annotations

import copy
from typing import Any, Callable, Dict, List, Mapping, Optional

from common.tool_port import (
    SERVICE_NAMES,
    ToolCall,
    ToolRefusedError,
    ToolReplyError,
    check_service,
)

Handler = Callable[[dict], Any]


class FakeToolServices:
    """Tool services answered in memory.

    *handlers* maps a Tool name to a function of the call's arguments (a copy); it returns the
    Tool's reply object or raises any `ToolCallError`, which reaches the caller unchanged. A Tool
    with no handler is refused with -32601, and a reply that is not an object raises
    `ToolReplyError`, as the real adapter does. Every call is recorded in `calls`, in order,
    before it is answered. `healthy()` reports *healthy* for every service.
    """

    def __init__(self, handlers: Optional[Mapping[str, Handler]] = None, *, healthy: bool = True):
        self._handlers: Dict[str, Handler] = dict(handlers or {})
        self._healthy = healthy
        self.calls: List[ToolCall] = []

    def call(self, service: str, tool: str, arguments: Mapping[str, Any], *,
             timeout: float = 300) -> dict:
        check_service(service)
        call = ToolCall.of(service, tool, arguments, timeout)
        self.calls.append(call)
        handler = self._handlers.get(tool)
        if handler is None:
            raise ToolRefusedError(service=service, tool=tool, code=-32601,
                                   message=f"Tool not found: {tool}", http_status=200)
        # A deep copy: the recorded call is what the caller sent, so a handler that reaches
        # into a nested list cannot rewrite it.
        reply = handler(copy.deepcopy(dict(call.arguments)))
        if not isinstance(reply, dict):
            raise ToolReplyError(service=service, tool=tool,
                                 message=f"{tool} on {service} answered with no object "
                                         f"(a {type(reply).__name__})")
        return reply

    def healthy(self) -> Dict[str, bool]:
        return dict.fromkeys(SERVICE_NAMES, self._healthy)
