"""Stage 11, what a failing provider raises: EC2 (typed errors, messages, the API key) and EC6 (Ollama).
That each row of the error table raises its type is the port contract suite, `tests/contract/11`.

    python3 -m pytest tests/acceptance/11/test_stage11_errors.py -p no:cacheprovider
"""

from __future__ import annotations

import logging

import pytest
import requests
from stage11_support import (
    ANTHROPIC,
    ERRORS,
    FIVE,
    KEY,
    MODEL,
    OLLAMA,
    OPENAI,
    OPENAI_COMPATIBLE,
    PULLED,
    SAID,
    URL,
    Answer,
    error,
    lines,
    ok,
    status,
    tags,
)

pytestmark = pytest.mark.acceptance

PREFIX = "Failed to generate response: "
every_provider = pytest.mark.parametrize("provider", FIVE, ids=lambda p: p.name)


def _failure(client):
    with pytest.raises(Exception) as raised:  # noqa: B017 (the callers check the type)
        client.generate("prompt", system="system")
    assert isinstance(raised.value, error("LLMError")), repr(raised.value)
    return raised.value


def _chain(exc):
    """*exc* and every error Python would show with it."""
    while exc is not None:
        yield exc
        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)


# ---------------------------------------------------------------------------
# EC2: the types
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", ERRORS)
def test_the_errors_are_direct_subclasses_of_llm_error_and_exported(name):
    """Public interface: "Errors, all direct subclasses of `LLMError(RuntimeError)`"; "also exports"."""
    import services.llm_orchestrator as package

    assert error(name).__bases__ == (error("LLMError"),)
    assert error("LLMError").__bases__ == (RuntimeError,)
    assert getattr(package, name) is error(name) and package.LLMError is error("LLMError")


@pytest.mark.parametrize("provider, build", [
    *((p, {"key": key}) for p in FIVE if p.sends_key for key in ("two\nlines", " leading", "dash \N{EN DASH} key")
      if p is ANTHROPIC or key != " leading"),
    *((p, {"url": url}) for p in (OLLAMA, OPENAI_COMPATIBLE) for url in ("localhost", "x:11434", "http://",
                                                                        "http://[::1")),
], ids=lambda v: getattr(v, "name", None) or ascii(v))
def test_a_key_or_url_that_cannot_be_sent_is_a_request_error(provider, build, monkeypatch):
    """EC2, the table: "or a key or URL that cannot be sent"."""
    client, _wire = provider.client(monkeypatch, provider.text("x"), **build)

    failure = _failure(client)

    assert type(failure) is error("LLMRequestError"), repr(failure)
    assert str(failure).startswith(PREFIX)


@every_provider
def test_a_null_error_field_beside_a_reply_is_no_error(provider, monkeypatch):
    """Some OpenAI-compatible servers send `"error": null` with every reply: not "an error body"."""
    client, _wire = provider.client(monkeypatch, ok({**provider.reply("hello"), "error": None}))

    assert client.generate("prompt") == "hello"


# ---------------------------------------------------------------------------
# EC2: the messages
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("provider, case", [pytest.param(p, c, id=f"{p.name}-{c.id}")
                                            for p in FIVE for c in p.failures()])
def test_every_failure_says_it_failed_to_generate_a_response(provider, case, monkeypatch):
    """Public interface: "`generate`'s messages start `Failed to generate response: `, and after a
    status error end with ` — <provider's message>`"; a 200 error body's is "included the same way"."""
    client, _wire = provider.client(monkeypatch, case.answer)

    message = str(_failure(client))

    assert message.startswith(PREFIX) and len(message) > len(PREFIX)
    assert message.endswith(f" — {SAID}") is (case.id.startswith("http-") or case.id == "error-body")


# ---------------------------------------------------------------------------
# EC2: the API key
# ---------------------------------------------------------------------------

def _answers_quoting_the_key(provider):
    said = f"the key {KEY} is no good"
    yield "401", status(401, provider.error(said))
    yield "400", status(400, provider.error(said))
    yield "500", status(500, provider.error(said))
    yield "error-body", ok(provider.error(said))
    yield "not-text", ok(provider.reply({"said": said}))
    yield "lacking", ok({"said": said})
    yield "not-json", Answer(200, f"<html>{said}</html>".encode())
    yield "unreachable", requests.ConnectionError(said)
    yield "timeout", requests.ReadTimeout(said)


@pytest.mark.parametrize("provider, answer", [pytest.param(p, a, id=f"{p.name}-{i}")
                                              for p in FIVE for i, a in _answers_quoting_the_key(p)])
def test_the_key_is_in_no_errors_text_and_no_log_line(provider, answer, monkeypatch, caplog):
    """EC2: "The API key appears in neither the error's text, nor that of any chained error, nor any
    log line of `generate`"."""
    caplog.set_level(logging.DEBUG)
    client, _wire = provider.client(monkeypatch, answer)

    assert [e for e in _chain(_failure(client)) if KEY in f"{e} {e!r}"] == []
    assert KEY not in caplog.text


def _listings_quoting_the_key(provider):
    yield from _answers_quoting_the_key(provider)
    yield "listing", ok({"models": f"not for {KEY}", "data": f"not for {KEY}"})
    yield "list", ok([KEY])


@pytest.mark.parametrize("provider, answer", [pytest.param(p, a, id=f"{p.name}-{i}")
                                              for p in FIVE for i, a in _listings_quoting_the_key(p)])
def test_the_key_is_in_no_log_line_of_health_and_listing(provider, answer, monkeypatch, caplog):
    """EC2: "nor any log line of `generate`, `check_health` or `list_models`"."""
    caplog.set_level(logging.DEBUG)
    client, wire = provider.client(monkeypatch, provider.text("x"))
    wire.on(provider.models_path, answer)

    client.check_health()
    client.list_models()

    assert len(wire.sent) == 2
    assert KEY not in caplog.text


@pytest.mark.parametrize("provider", [p for p in FIVE if p.sends_key], ids=lambda p: p.name)
@pytest.mark.parametrize("bad", ["\n", "\r\n", "\N{EN DASH}"], ids=ascii)
def test_a_key_that_cannot_be_sent_is_not_shown(provider, bad, monkeypatch, caplog):
    """EC2: "also when the key itself cannot be sent as a header". `requests` quotes the header it
    refuses, with the line break escaped, so neither part of the key may show."""
    caplog.set_level(logging.DEBUG)
    client, _wire = provider.client(monkeypatch, provider.text("x"), key=f"{KEY}{bad}rest-of-key")

    shown = [f"{e} {e!r}" for e in _chain(_failure(client))]
    client.check_health()
    client.list_models()

    for text in (*shown, caplog.text):
        assert KEY not in text and "rest-of-key" not in text


# ---------------------------------------------------------------------------
# EC2: Ollama's pull inside generate
# ---------------------------------------------------------------------------

MISSING = status(404, {"error": f"model '{MODEL}' not found"})


def _without_the_model(monkeypatch, pull, *after):
    """An Ollama that lacks the model, answers the pull with *pull* and the retry with *after*."""
    client, wire = OLLAMA.client(monkeypatch, MISSING, *after)
    wire.on("/api/tags", tags("another"))
    wire.on("/api/pull", pull)
    return client, wire


@pytest.mark.parametrize("pull, expected", [
    (lines({"status": "pulling manifest"}, {"error": SAID}), "LLMRequestError"),
    (status(400, {"error": SAID}), "LLMRequestError"),
    (status(404, {"error": SAID}), "LLMRequestError"),
    (status(401, {"error": SAID}), "LLMAuthError"),
    (status(403, {"error": SAID}), "LLMAuthError"),
    (status(500, {"error": SAID}), "LLMTransportError"),
    (status(503, {"error": SAID}), "LLMTransportError"),
    (requests.ConnectionError(SAID), "LLMTransportError"),
    (requests.ReadTimeout(SAID), "LLMTransportError"),
    (lines({"status": "pulling manifest"}, broken=True), "LLMTransportError"),
], ids=["error-line", "400", "404", "401", "403", "500", "503", "unreachable", "timeout", "cut-off"])
def test_a_failed_pull_is_typed_and_keeps_its_message(pull, expected, monkeypatch):
    """Public interface: "keeps its `Failed to pull Ollama model <name>: ` message: ..."."""
    client, wire = _without_the_model(monkeypatch, pull)

    failure = _failure(client)

    assert type(failure) is error(expected), repr(failure)
    assert str(failure).startswith(f"Failed to pull Ollama model {MODEL}: ")
    assert len(wire.to("/api/generate")) == 1


@pytest.mark.parametrize("case", OLLAMA.failures(), ids=lambda c: c.id)
def test_the_retry_after_a_pull_fails_like_any_request(case, monkeypatch):
    """EC2: "including the retry after an Ollama pull"; the model is pulled once."""
    client, wire = _without_the_model(monkeypatch, PULLED, case.answer)

    failure = _failure(client)

    assert type(failure) is error(case.error), repr(failure)
    assert str(failure).startswith(PREFIX)
    assert len(wire.to("/api/pull")) == 1 and len(wire.to("/api/generate")) == 2


@pytest.mark.parametrize("pull, expected", [
    (lines({"error": SAID}), "LLMRequestError"),
    (status(404, {"error": SAID}), "LLMRequestError"),
    (status(500, {"error": SAID}), "LLMTransportError"),
], ids=["error-line", "404", "500"])
def test_the_model_servers_pull_raises_the_same_types(pull, expected, monkeypatch):
    """Public interface: `pull_model` "raises `LLMError`"."""
    from services.llm_orchestrator.llm_factory import create_model_server

    _client, wire = OLLAMA.client(monkeypatch, OLLAMA.text("x"))
    wire.on("/api/pull", pull)

    with pytest.raises(error(expected), match=f"^Failed to pull Ollama model {MODEL}: {SAID}$"):
        create_model_server(URL).pull_model(MODEL)


# ---------------------------------------------------------------------------
# EC6: Ollama's timeout and endpoint
# ---------------------------------------------------------------------------

def _ollama(**kwargs):
    from services.llm_orchestrator.llm_adapters import OllamaAdapter

    return OllamaAdapter(model=MODEL, **kwargs)


@pytest.mark.parametrize("given, used", [({"timeout": 7.0}, 7.0), ({}, 120.0)])
def test_every_generate_request_uses_the_clients_timeout(given, used, monkeypatch):
    """EC6: "Every `generate` request, the retry included, uses the client's `timeout`"."""
    _client, wire = _without_the_model(monkeypatch, PULLED, OLLAMA.text("hello"))

    assert _ollama(endpoint=URL, **given).generate("prompt") == "hello"

    assert [s.timeout for s in wire.to("/api/generate")] == [used, used]


def test_a_trailing_slash_gives_no_double_slash(monkeypatch):
    """EC6: "an endpoint with a trailing `/` gives URLs without `//`"."""
    from services.llm_orchestrator.llm_factory import create_llm_client, create_model_server

    _client, wire = _without_the_model(monkeypatch, PULLED, OLLAMA.text("a"), MISSING, OLLAMA.text("b"))
    for client in (_ollama(endpoint=f"{URL}/"), create_llm_client("ollama", f"{URL}/", MODEL)):
        client.generate("prompt")
        client.check_health()
        client.list_models()
    server = create_model_server(f"{URL}/")
    server.installed_models()
    server.pull_model(MODEL)

    assert {s.url for s in wire.sent} == {f"{URL}/api/{p}" for p in ("generate", "tags", "pull")}


def test_the_other_adapters_still_use_their_timeout(monkeypatch):
    """EC6's counterpart, so the shared HTTP base keeps it for all."""
    from services.llm_orchestrator.llm_adapters import OpenAIAdapter

    _client, wire = OPENAI.client(monkeypatch, OPENAI.text("x"))
    OpenAIAdapter(api_key=KEY, model=MODEL, timeout=9.0).generate("prompt")

    assert wire.sent[0].timeout == 9.0
