"""The Tool services' JSON-RPC client: the tool-call port's real adapter (`HttpToolServices`) and
the lower-level `call_mcp_tool` the scripts use.

Every `/mcp` request carries `Authorization: Bearer <shared secret>`. A reply's body is read before
its HTTP status, because a service answers a refused request with a JSON-RPC error on a non-2xx
status (401, 400, 404) and that error is the answer the caller needs.
"""
import uuid
from typing import Any, Callable, Dict, Mapping, Optional

import requests

from common.http_retry import build_mcp_retry_session
from common.tool_port import (
    SERVICE_NAMES,
    ToolReplyError,
    ToolUnreachableError,
    check_service,
    refusal,
)

# Retries only connection-establishment failures, never read timeouts/5xx --
# see common/http_retry.py for why that distinction matters for a call that
# can trigger a real side-effecting action (e.g. run_docking).
_session = build_mcp_retry_session()

Hook = Callable[[Dict[str, Any]], None]


def _is_healthy(session: requests.Session, service_url: str) -> bool:
    try:
        return session.get(f"{service_url}/health", timeout=5).status_code == 200
    except requests.RequestException:
        return False


def service_is_healthy(service_url: str) -> bool:
    """Whether the Tool service at *service_url* answers its health check."""
    return _is_healthy(_session, service_url)


def _endpoint(service_url: str) -> str:
    return service_url if service_url.endswith("/mcp") else f"{service_url}/mcp"


def _post(session: requests.Session, service_url: str, tool_name: str, arguments: Mapping[str, Any],
          secret: str, request_id: str, timeout: float, on_request: Optional[Hook]) -> requests.Response:
    payload = {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "tool_call",
        "params": {"name": tool_name, "arguments": dict(arguments)},
    }
    if on_request:
        on_request(payload)
    return session.post(_endpoint(service_url), json=payload, timeout=timeout,
                        headers={"Authorization": f"Bearer {secret}"})


def _reply_body(response: requests.Response, service: str, tool: str) -> Dict[str, Any]:
    """The reply's JSON object, whatever its HTTP status; `ToolReplyError` when it has none."""
    try:
        data = response.json()
    except ValueError:
        raise ToolReplyError(service=service, tool=tool,
                             message=f"{tool} on {service}: the reply is not JSON "
                                     f"(HTTP {response.status_code})") from None
    if not isinstance(data, dict):
        raise ToolReplyError(service=service, tool=tool,
                             message=f"{tool} on {service}: the reply is not a JSON-RPC object "
                                     f"(HTTP {response.status_code})")
    return data


def _error_of(data: Dict[str, Any], service: str, tool: str) -> Optional[Dict[str, Any]]:
    """The reply's JSON-RPC `error` object, or None when it has none."""
    error = data.get("error")
    if error is None:
        return None
    if not isinstance(error, dict) or not isinstance(error.get("code"), int):
        raise ToolReplyError(service=service, tool=tool,
                             message=f"{tool} on {service}: the reply's error is not a JSON-RPC error")
    return error


def _result_of(data: Dict[str, Any], service: str, tool: str) -> Dict[str, Any]:
    """The reply's `result` object; `ToolReplyError` when it is absent or not an object."""
    if "result" not in data:
        raise ToolReplyError(service=service, tool=tool,
                             message=f"{tool} on {service}: the reply has neither result nor error")
    result = data["result"]
    if not isinstance(result, dict):
        raise ToolReplyError(service=service, tool=tool,
                             message=f"{tool} on {service}: the reply's result is not an object "
                                     f"(a {type(result).__name__})")
    return result


def _refused(error: Dict[str, Any], status: int, service: str, tool: str):
    return refusal(service=service, tool=tool, code=error["code"],
                   message=str(error.get("message", "")), http_status=status)


def call_mcp_tool(
    service_url: str,
    tool_name: str,
    arguments: Dict[str, Any],
    *,
    secret: str,
    request_id: str = "1",
    raise_on_error: bool = True,
    timeout: int = 300,
    wrap_connection_errors: bool = False,
    on_request: Optional[Hook] = None,
    on_response: Optional[Hook] = None,
) -> Dict[str, Any]:
    """Call *tool_name* at *service_url* with the shared *secret*; return its result object.

    A JSON-RPC error on any HTTP status raises the port's `ToolRefusedError` (`ToolAuthError` for
    -32004) with the service's code and message, or with ``raise_on_error=False`` is returned as
    the reply's `error` object. A reply that is not JSON, has neither `result` nor `error`, or whose
    `result` is not an object raises `ToolReplyError` either way.

    No connection: the `requests` exception propagates as it is by default (some scripts catch
    ``requests.exceptions.ConnectionError`` for their message); ``wrap_connection_errors=True``
    raises `ToolUnreachableError` naming the Tool instead.

    *on_request* / *on_response* see the JSON-RPC request before it is sent and the whole reply.
    """
    service = service_url
    try:
        response = _post(_session, service_url, tool_name, arguments, secret, request_id, timeout,
                         on_request)
    except requests.RequestException as exc:
        if not wrap_connection_errors:
            raise
        raise ToolUnreachableError(service=service, tool=tool_name,
                                   message=f"Failed to call {tool_name}: {exc}") from exc
    data = _reply_body(response, service, tool_name)
    if on_response:
        on_response(data)
    error = _error_of(data, service, tool_name)
    if error is not None:
        if raise_on_error:
            raise _refused(error, response.status_code, service, tool_name)
        return error
    return _result_of(data, service, tool_name)


class HttpToolServices:
    """The tool-call port over HTTP: each service at its URL in *urls*, every request carrying
    *secret*. Built once by a composition root (`common.config.load_tool_service_settings`)."""

    def __init__(self, urls: Mapping[str, str], secret: str, *, session: Optional[requests.Session] = None):
        self._urls = {name: urls[name] for name in SERVICE_NAMES}
        self._secret = secret
        self._session = session or _session

    def __repr__(self) -> str:
        return f"HttpToolServices(urls={self._urls!r})"

    def call(self, service: str, tool: str, arguments: Mapping[str, Any], *,
             timeout: float = 300) -> dict:
        check_service(service)
        request_id = f"{tool}-{uuid.uuid4().hex[:8]}"
        try:
            response = _post(self._session, self._urls[service], tool, arguments, self._secret,
                             request_id, timeout, None)
        except requests.RequestException as exc:
            raise ToolUnreachableError(service=service, tool=tool,
                                       message=f"{tool} on {service}: no reply ({exc})") from exc
        data = _reply_body(response, service, tool)
        error = _error_of(data, service, tool)
        if error is not None:
            raise _refused(error, response.status_code, service, tool)
        return _result_of(data, service, tool)

    def healthy(self) -> Dict[str, bool]:
        return {name: _is_healthy(self._session, self._urls[name]) for name in SERVICE_NAMES}
