"""The tool-call port: how the orchestrator calls a Tool of one of the four Tool services.

The port speaks Tools, not URLs: a caller names the service and the Tool, and gets the Tool's
reply object or one of the errors below. `common.mcp_client.HttpToolServices` is the real adapter
(JSON-RPC over HTTP with the shared secret); `common.tool_fake.FakeToolServices` is the in-memory
fake. `tests/contract/13/` is the contract both pass.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Protocol

SERVICE_NAMES = ("rcsb_downloader", "ligand_preparer", "protein_preparer", "moldina_runner")

#: The JSON-RPC code a service answers a request without the shared secret with.
UNAUTHORIZED_CODE = -32004


def check_service(service: str) -> str:
    """*service* when it is one of `SERVICE_NAMES`; otherwise `ValueError`."""
    if service not in SERVICE_NAMES:
        raise ValueError(f"unknown Tool service {service!r}; expected one of {', '.join(SERVICE_NAMES)}")
    return service


class ToolCallError(RuntimeError):
    """A Tool call failed. `service` and `tool` name the call; `str()` is `message`."""

    def __init__(self, *, service: str, tool: str, message: str):
        super().__init__(message)
        self.service = service
        self.tool = tool
        self.message = message


class ToolUnreachableError(ToolCallError):
    """No reply: the connection was refused or timed out."""


class ToolReplyError(ToolCallError):
    """The reply is not a JSON-RPC reply, has neither `result` nor `error`, or its `result` is not
    an object."""


class ToolRefusedError(ToolCallError):
    """The service answered with a JSON-RPC error: its `code` and `message`, on `http_status`."""

    def __init__(self, *, service: str, tool: str, code: int, message: str, http_status: int):
        super().__init__(service=service, tool=tool, message=message)
        self.code = code
        self.http_status = http_status


class ToolAuthError(ToolRefusedError):
    """The service refused the call's shared secret (code -32004, HTTP 401)."""


def refusal(*, service: str, tool: str, code: int, message: str, http_status: int) -> ToolRefusedError:
    """The refusal for a JSON-RPC error: `ToolAuthError` for -32004, else `ToolRefusedError`."""
    kind = ToolAuthError if code == UNAUTHORIZED_CODE else ToolRefusedError
    return kind(service=service, tool=tool, code=code, message=message, http_status=http_status)


@dataclass(frozen=True)
class ToolCall:
    """One call as a caller made it; `arguments` is a copy taken when the call was made."""

    service: str
    tool: str
    arguments: Dict[str, Any]
    timeout: float

    @classmethod
    def of(cls, service: str, tool: str, arguments: Mapping[str, Any], timeout: float) -> "ToolCall":
        return cls(service, tool, copy.deepcopy(dict(arguments)), timeout)


class ToolServices(Protocol):
    """The four Tool services, as the orchestrator calls them."""

    def call(self, service: str, tool: str, arguments: Mapping[str, Any], *,
             timeout: float = 300) -> dict:
        """The reply object of *tool* on *service*; raises a `ToolCallError` when there is none,
        and `ValueError` for a service outside `SERVICE_NAMES` (before anything is sent)."""
        ...

    def healthy(self) -> Dict[str, bool]:
        """One entry per service name: whether it answers its health check."""
        ...
