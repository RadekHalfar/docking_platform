"""The Tool services' HTTP side, scripted (not a test module). Used by this port contract suite
and by `tests/acceptance/13` and `tests/characterization/13`.

`Wire(monkeypatch)` replaces `requests.adapters.HTTPAdapter.send` for one test, so no socket is
opened. Every prepared request is recorded in `wire.sent`, and each base URL answers either

- from a Flask app (`wire.app(base, server.app)`): the request goes through that `MCPServer`'s
  real envelope, through Flask's test client; or
- from scripted answers (`wire.script(base, answer(...), requests.ConnectionError(...), ...)`):
  consumed in order, the last one repeating; an exception instance is raised instead of answered.

A URL no route covers raises `requests.ConnectionError`, as a service that is not running does.
"""

from __future__ import annotations

import http.client
import json
from dataclasses import dataclass
from typing import Any, Callable, Optional, Union
from urllib.parse import urlsplit

import requests
from requests.structures import CaseInsensitiveDict


@dataclass
class Sent:
    """One request as it left the client."""

    method: str
    url: str
    headers: CaseInsensitiveDict
    body: Optional[bytes]
    timeout: Any

    @property
    def path(self) -> str:
        return urlsplit(self.url).path

    def json(self) -> Any:
        return json.loads(self.body) if self.body else None


@dataclass(frozen=True)
class Answer:
    status: int
    raw: bytes
    content_type: str = "application/json"


def answer(status: int, body: Any = None, *, raw: Optional[bytes] = None,
           content_type: str = "application/json") -> Answer:
    """A scripted reply: *body* as JSON, or *raw* bytes as they are."""
    if raw is None:
        raw = json.dumps(body).encode()
    return Answer(status, raw, content_type)


def rpc_result(result: Any, request_id: Any = "1") -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def rpc_error(code: int, message: str, request_id: Any = "1") -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


Scripted = Union[Answer, BaseException]


def _response(request: requests.PreparedRequest, status: int, raw: bytes, content_type: str) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = raw
    response.headers = CaseInsensitiveDict({"Content-Type": content_type})
    response.url = request.url
    response.request = request
    response.encoding = "utf-8"
    response.reason = http.client.responses.get(status, "")
    return response


class Wire:
    def __init__(self, monkeypatch) -> None:
        self.sent: list[Sent] = []
        self._routes: list[tuple[str, Callable[[requests.PreparedRequest], requests.Response]]] = []
        wire = self

        def send(_adapter, request, **kwargs):
            return wire._send(request, kwargs)

        monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)

    # -- routes -----------------------------------------------------------------
    def app(self, base: str, flask_app) -> "Wire":
        """Requests under *base* go to *flask_app* (an `MCPServer`'s `app`)."""
        client = flask_app.test_client()

        def route(request: requests.PreparedRequest) -> requests.Response:
            parts = urlsplit(request.url)
            path = parts.path + (f"?{parts.query}" if parts.query else "")
            body = request.body.encode() if isinstance(request.body, str) else request.body
            headers = {k: v for k, v in request.headers.items() if k.lower() not in ("content-length", "host")}
            reply = client.open(path, method=request.method, data=body, headers=headers)
            return _response(request, reply.status_code, reply.get_data(),
                             reply.headers.get("Content-Type", ""))

        self._routes.append((base.rstrip("/"), route))
        return self

    def script(self, base: str, *answers: Scripted) -> "Wire":
        """Requests under *base* get *answers* in order; the last one repeats."""
        queue = list(answers)

        def route(request: requests.PreparedRequest) -> requests.Response:
            item = queue.pop(0) if len(queue) > 1 else queue[0]
            if isinstance(item, BaseException):
                raise item
            return _response(request, item.status, item.raw, item.content_type)

        self._routes.append((base.rstrip("/"), route))
        return self

    # -- reading ----------------------------------------------------------------
    def posts(self) -> list[Sent]:
        return [s for s in self.sent if s.method == "POST"]

    # -- the transport ----------------------------------------------------------
    def _send(self, request: requests.PreparedRequest, kwargs: dict) -> requests.Response:
        body = request.body.encode() if isinstance(request.body, str) else request.body
        self.sent.append(Sent(request.method, request.url, CaseInsensitiveDict(request.headers), body,
                              kwargs.get("timeout")))
        for base, route in reversed(self._routes):
            if request.url == base or request.url.startswith(base + "/"):
                return route(request)
        raise requests.ConnectionError(f"no service at {request.url} (scripted: connection refused)")


def read_timeout(timeout: Any) -> Any:
    """The read part of a `requests` timeout (a number, or the second of a (connect, read) pair)."""
    return timeout[1] if isinstance(timeout, tuple) else timeout
