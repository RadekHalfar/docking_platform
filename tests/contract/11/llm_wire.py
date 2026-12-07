"""The LLM providers' HTTP side, scripted (not a test module). Used by this port contract suite and by
`tests/characterization/11` and `tests/acceptance/11`.

`Wire` replaces `requests.adapters.HTTPAdapter.send`: it records every prepared request and gives a
scripted answer, so no socket is opened. `WireProvider` says how one provider answers.

A provider beyond the five below is added in `tests/contract/implementations.py` (the builder's file,
not frozen) as `LLM_WIRE_PROVIDERS = [WireProvider(...)]`; a registered provider that is in neither
place fails the suite.
"""

from __future__ import annotations

import http.client
import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, NamedTuple, Optional
from urllib.parse import urlsplit

import requests
from urllib3.exceptions import ProtocolError

KEY = "fake-key-fake-key-fake-key"
MODEL = "model-a:4b"
URL = "http://llm.test:11434"
SAID = "the provider's own reason"


# ---------------------------------------------------------------------------
# Answers
# ---------------------------------------------------------------------------

class Answer(NamedTuple):
    status: int
    body: bytes
    broken: bool = False  # the connection drops after the body

    def response(self, request: requests.PreparedRequest) -> requests.Response:
        response = requests.Response()
        response.status_code = self.status
        response.reason = http.client.responses.get(self.status, "")
        response.url, response.request = request.url, request
        response.headers["Content-Type"] = "application/json"
        response.encoding = "utf-8"
        response.raw = _BrokenBody(self.body) if self.broken else io.BytesIO(self.body)
        return response


class _BrokenBody:
    def __init__(self, body: bytes):
        self._body = body

    def stream(self, _size, decode_content=False):
        yield self._body
        raise ProtocolError("Connection broken")

    def close(self):
        pass

    def release_conn(self):
        pass


def ok(body: Any) -> Answer:
    return Answer(200, json.dumps(body).encode())


def status(code: int, body: Any) -> Answer:
    return Answer(code, json.dumps(body).encode())


def lines(*entries: dict, broken: bool = False) -> Answer:
    """A stream of JSON lines, as Ollama answers a pull."""
    return Answer(200, b"".join(json.dumps(e).encode() + b"\n" for e in entries), broken)


PULLED = lines({"status": "pulling manifest"}, {"status": "pulling abc", "total": 100, "completed": 40},
               {"status": "success"})


def tags(*names: str) -> Answer:
    """Ollama's model listing."""
    return ok({"models": [{"name": n} for n in names]})


# ---------------------------------------------------------------------------
# The wire
# ---------------------------------------------------------------------------

class Sent(NamedTuple):
    method: str
    url: str
    headers: Any
    json: Any
    timeout: Any
    stream: bool
    retries: int

    @property
    def path(self) -> str:
        return urlsplit(self.url).path


class Wire:
    def __init__(self, monkeypatch):
        self.sent: list[Sent] = []
        self._routes: dict[str, list] = {}
        wire = self

        def send(adapter, request, stream=False, timeout=None, verify=True, cert=None, proxies=None):
            return wire._send(adapter, request, stream, timeout)

        monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)

    def on(self, path: str, *answers: Any) -> None:
        """Requests whose URL path ends with *path* get *answers* in turn, the last one for good. An
        answer is an `Answer`, an exception to raise, or a function of the `Sent` giving either."""
        self._routes[path] = list(answers)

    def to(self, path: str) -> list[Sent]:
        return [s for s in self.sent if s.path.endswith(path)]

    def _send(self, adapter, request, stream, timeout):
        body = json.loads(request.body) if request.body else None
        sent = Sent(request.method, request.url, request.headers, body, timeout, stream, adapter.max_retries.total)
        self.sent.append(sent)
        for value in request.headers.values():  # as http.client does when it sends them
            if isinstance(value, str):
                value.encode("latin-1")
        for path, answers in self._routes.items():
            if sent.path.endswith(path):
                answer = answers.pop(0) if len(answers) > 1 else answers[0]
                if callable(answer):
                    answer = answer(sent)
                if isinstance(answer, BaseException):
                    raise answer
                return answer.response(request)
        raise AssertionError(f"unexpected request: {sent.method} {sent.url}")


# ---------------------------------------------------------------------------
# The providers
# ---------------------------------------------------------------------------

class Case(NamedTuple):
    """One way to fail: the error it must raise, by name, and the answer that provokes it."""

    id: str
    error: str
    answer: Any


NOT_TEXT = (42, 0, True, False, [], ["text"], {"text": "x"})
BLANK = ("", "  \n\t ")


def _nested_error(message: str) -> dict:
    return {"error": {"message": message, "type": "t"}}


@dataclass(frozen=True, eq=False)
class WireProvider:
    """How one provider speaks.

    ``reply(value)`` is a successful body with *value* in the reply field; ``lacking`` are bodies
    without that field; ``empty`` are further bodies that count as an empty reply; ``error(message)``
    is the provider's error body; ``listing(names)`` its model listing. ``sends_key`` and
    ``takes_url``: whether the API key is sent, and whether the URL is the user's."""

    name: str
    generate_path: str
    models_path: str
    reply: Callable[[Any], Any]
    listing: Callable[[list], Any]
    lacking: tuple = ()
    empty: tuple = ()
    error: Callable[[str], Any] = _nested_error
    sends_key: bool = True
    takes_url: bool = False

    def build(self, *, key: str = KEY, url: Optional[str] = None):
        from services.llm_orchestrator.llm_factory import create_llm_client

        mine = url if url is not None else (URL if self.takes_url else None)
        return create_llm_client(self.name, mine or "", MODEL, api_key=key, base_url=mine)

    def client(self, monkeypatch, *answers: Any, **build: Any):
        """``(client, wire)``; `generate` requests get *answers*."""
        wire = Wire(monkeypatch)
        wire.on(self.generate_path, *answers)
        wire.on(self.models_path, ok(self.listing([MODEL])))
        return self.build(**build), wire

    def text(self, value: Any) -> Answer:
        return ok(self.reply(value))

    def failures(self) -> list[Case]:
        """The rows of the port's error table."""
        said = self.error(SAID)
        cases = [
            Case("unreachable", "LLMTransportError", requests.ConnectionError("refused")),
            Case("no-connection-in-time", "LLMTransportError", requests.ConnectTimeout("timed out")),
            Case("no-answer-in-time", "LLMTransportError", requests.ReadTimeout("timed out")),
            Case("cut-off", "LLMTransportError", requests.exceptions.ChunkedEncodingError("cut off")),
            *(Case(f"http-{c}", "LLMTransportError", status(c, said)) for c in (500, 503, 529)),
            *(Case(f"http-{c}", "LLMAuthError", status(c, said)) for c in (401, 403)),
            *(Case(f"http-{c}", "LLMRequestError", status(c, said)) for c in (400, 404, 422, 429)),
            Case("html", "LLMResponseError", Answer(200, b"<html>login</html>")),
            Case("no-body", "LLMResponseError", Answer(200, b"")),
            Case("not-utf8", "LLMResponseError", Answer(200, b"\xff\xfe\xfa{")),
            Case("error-body", "LLMResponseError", ok(said)),
        ]
        for body in (None, [], [1], "text", 42, {}, *self.lacking):
            cases.append(Case(f"lacks-{_id(body)}", "LLMResponseError", ok(body)))
        for value in NOT_TEXT:
            cases.append(Case(f"not-text-{_id(value)}", "LLMResponseError", self.text(value)))
        for value in (None, *BLANK):
            cases.append(Case(f"empty-{_id(value)}", "LLMEmptyResponseError", self.text(value)))
        for body in self.empty:
            cases.append(Case(f"empty-{_id(body)}", "LLMEmptyResponseError", ok(body)))
        return cases


def _id(value: Any) -> str:
    return json.dumps(value).replace(" ", "")


def _openai_listing(names: list) -> dict:
    return {"object": "list", "data": [{"id": n} for n in names]}


def _chat(name: str, *, takes_url: bool) -> WireProvider:
    return WireProvider(
        name, "/chat/completions", "/models",
        reply=lambda value: {"choices": [{"index": 0, "message": {"role": "assistant", "content": value}}]},
        listing=_openai_listing,
        lacking=({"choices": []}, {"choices": None}, {"choices": {"a": 1}}, {"choices": [None]}, {"choices": [{}]},
                 {"choices": [{"message": None}]}, {"choices": [{"message": {"role": "assistant"}}]}),
        takes_url=takes_url,
    )


OLLAMA = WireProvider(
    "ollama", "/api/generate", "/api/tags",
    reply=lambda value: {"model": MODEL, "response": value, "done": True},
    listing=lambda names: {"models": [{"name": n} for n in names]},
    lacking=({"model": MODEL, "done": True},),
    error=lambda message: {"error": message},
    sends_key=False, takes_url=True,
)
OPENAI = _chat("openai", takes_url=False)
ANTHROPIC = WireProvider(
    "anthropic", "/v1/messages", "/v1/models",
    reply=lambda value: {"type": "message", "content": [{"type": "text", "text": value}]},
    listing=_openai_listing,
    lacking=({"type": "message"}, {"content": "text"}, {"content": [None]},
             {"content": [{"type": "tool_use", "id": "x"}]}),
    empty=({"type": "message", "content": []}, {"type": "message", "content": None}),
    error=lambda message: {"type": "error", "error": {"type": "t", "message": message}},
)
METACENTRUM = _chat("metacentrum", takes_url=False)
OPENAI_COMPATIBLE = _chat("openai_compatible", takes_url=True)

FIVE = [OLLAMA, OPENAI, ANTHROPIC, METACENTRUM, OPENAI_COMPATIBLE]


def _added() -> list[WireProvider]:
    if not (Path(__file__).resolve().parents[1] / "implementations.py").exists():
        return []
    from tests.contract import implementations

    return list(getattr(implementations, "LLM_WIRE_PROVIDERS", ()))


ALL_WIRE_PROVIDERS = [*FIVE, *_added()]


def error(name: str) -> type:
    """The port's error class *name*; looked up when used, so a missing one fails its test only."""
    from services.llm_orchestrator import llm_base

    return getattr(llm_base, name)
