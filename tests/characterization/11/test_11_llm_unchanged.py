"""Characterisation: what the LLM clients, the factory and the Ollama helpers send and return, pinned at
the wire before the LLM port is restructured. No socket is opened.

    python3 -m pytest tests/characterization/11 -p no:cacheprovider
"""

from __future__ import annotations

import socket
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "contract" / "11"))

from llm_wire import (  # noqa: E402
    ANTHROPIC,
    FIVE,
    KEY,
    METACENTRUM,
    MODEL,
    OLLAMA,
    OPENAI,
    OPENAI_COMPATIBLE,
    PULLED,
    SAID,
    URL,
    Wire,
    lines,
    ok,
    status,
    tags,
)

from services.llm_orchestrator import create_llm_client, is_llm_configured  # noqa: E402
from services.llm_orchestrator.llm_factory import KNOWN_PROVIDERS  # noqa: E402
from tests import harness  # noqa: E402
from ui import ollama_models  # noqa: E402
from ui.core import llm_settings  # noqa: E402

BEARER = {"Authorization": f"Bearer {KEY}"}
CLAUDE = {"x-api-key": KEY, "anthropic-version": "2023-06-01"}
GATEWAY = "https://llm.ai.e-infra.cz/v1"

# provider: (generate URL, models URL, the headers that carry the key, generate timeout)
WIRING = {
    OLLAMA: (f"{URL}/api/generate", f"{URL}/api/tags", {}, 120),
    OPENAI: ("https://api.openai.com/v1/chat/completions", "https://api.openai.com/v1/models", BEARER, 120),
    ANTHROPIC: ("https://api.anthropic.com/v1/messages", "https://api.anthropic.com/v1/models", CLAUDE, 120),
    METACENTRUM: (f"{GATEWAY}/chat/completions", f"{GATEWAY}/models", BEARER, 300),
    OPENAI_COMPATIBLE: (f"{URL}/chat/completions", f"{URL}/models", BEARER, 120),
}
every_provider = pytest.mark.parametrize("provider", FIVE, ids=lambda p: p.name)


def _payload(provider, system):
    if provider is OLLAMA:
        base = {"model": MODEL, "prompt": "the prompt", "stream": False, "options": {"temperature": 0.3}}
        return {**base, "system": system} if system else base
    user = {"role": "user", "content": "the prompt"}
    if provider is ANTHROPIC:
        base = {"model": MODEL, "max_tokens": 4096, "messages": [user], "temperature": 0.3}
        return {**base, "system": system} if system else base
    messages = [{"role": "system", "content": system}, user] if system else [user]
    return {"model": MODEL, "messages": messages, "temperature": 0.3}


def _key_headers(sent):
    return {name: sent.headers[name] for name in ("Authorization", "x-api-key", "anthropic-version")
            if name in sent.headers}


# ---------------------------------------------------------------------------
# generate, health, listing
# ---------------------------------------------------------------------------

@every_provider
@pytest.mark.parametrize("system", [None, "", "the system prompt"])
def test_generate_sends_one_request_and_returns_the_reply(provider, system, monkeypatch):
    client, wire = provider.client(monkeypatch, provider.text(" hello\n"))

    assert client.generate("the prompt", system=system, temperature=0.3) == " hello\n"

    [sent] = wire.sent
    url, _models, headers, timeout = WIRING[provider]
    assert (sent.method, sent.url, sent.json, sent.timeout) == ("POST", url, _payload(provider, system), timeout)
    assert _key_headers(sent) == headers
    assert sent.headers["Content-Type"] == "application/json"


@every_provider
def test_the_default_temperature_is_0_1(provider, monkeypatch):
    client, wire = provider.client(monkeypatch, provider.text("x"))
    client.generate("the prompt")

    body = wire.sent[0].json
    assert body.get("options", body)["temperature"] == 0.1


@every_provider
def test_the_llm_requests_are_retried_three_times(provider, monkeypatch):
    client, wire = provider.client(monkeypatch, provider.text("x"))
    client.generate("the prompt")
    client.check_health()
    client.list_models()

    assert [s.retries for s in wire.sent] == [3, 3, 3]


def test_an_openai_compatible_server_without_a_key_gets_no_authorization(monkeypatch):
    client, wire = OPENAI_COMPATIBLE.client(monkeypatch, OPENAI_COMPATIBLE.text("x"), key="")
    client.generate("the prompt")

    assert _key_headers(wire.sent[0]) == {}


@every_provider
def test_health_is_whether_the_listing_answers_200(provider, monkeypatch):
    client, wire = provider.client(monkeypatch, provider.text("x"))
    wire.on(provider.models_path, ok({}), status(401, {}), status(500, {}), requests.ConnectionError("refused"))

    assert [client.check_health() for _ in range(4)] == [True, False, False, False]

    sent = wire.sent[0]
    assert (sent.method, sent.url, sent.timeout) == ("GET", WIRING[provider][1], 5 if provider is OLLAMA else 10)
    assert _key_headers(sent) == WIRING[provider][2]


@every_provider
def test_listing_returns_the_model_names(provider, monkeypatch):
    client, wire = provider.client(monkeypatch, provider.text("x"))
    wire.on(provider.models_path, ok(provider.listing(["b", "a"])))

    # Ollama's are sorted; the others' keep the provider's order.
    assert client.list_models() == (["a", "b"] if provider is OLLAMA else ["b", "a"])
    sent = wire.sent[0]
    assert (sent.method, sent.url, sent.timeout) == ("GET", WIRING[provider][1], 10)
    assert _key_headers(sent) == WIRING[provider][2]


@every_provider
def test_a_failed_listing_is_empty(provider, monkeypatch):
    client, wire = provider.client(monkeypatch, provider.text("x"))
    wire.on(provider.models_path, status(500, {}), requests.ConnectionError("refused"), ok([1]))

    assert [client.list_models() for _ in range(3)] == [[], [], []]


# ---------------------------------------------------------------------------
# The message of a failure
# ---------------------------------------------------------------------------

@every_provider
def test_a_status_error_is_a_runtime_error_that_ends_with_the_providers_message(provider, monkeypatch):
    client, _wire = provider.client(monkeypatch, status(400, provider.error(SAID)))

    with pytest.raises(RuntimeError) as raised:
        client.generate("the prompt")

    assert str(raised.value).startswith("Failed to generate response: ")
    assert str(raised.value).endswith(f" — {SAID}")


@pytest.mark.parametrize("body", [{"message": SAID}, {"detail": SAID}, {"error": SAID},
                                  {"error": {"message": f" {SAID.replace(' ', chr(10))}  "}}])
def test_the_providers_message_is_found_in_other_shapes_and_put_on_one_line(body, monkeypatch):
    client, _wire = OPENAI_COMPATIBLE.client(monkeypatch, status(400, body))

    with pytest.raises(RuntimeError) as raised:
        client.generate("the prompt")

    assert str(raised.value).endswith(f" — {SAID}")


def test_a_long_message_is_cut_at_300_characters_and_a_quoted_key_is_blanked(monkeypatch):
    client, _wire = OPENAI.client(monkeypatch, status(400, OPENAI.error("x" * 301)),
                                  status(401, OPENAI.error(f"bad key {KEY}!")))

    with pytest.raises(RuntimeError) as cut:
        client.generate("the prompt")
    with pytest.raises(RuntimeError) as blanked:
        client.generate("the prompt")

    assert str(cut.value).endswith(" — " + "x" * 299 + "…")
    assert str(blanked.value).endswith(" — bad key [API key]!")


@every_provider
@pytest.mark.parametrize("failure", [requests.ConnectionError("refused"), requests.ReadTimeout("timed out")])
def test_an_unreachable_provider_is_a_runtime_error(provider, failure, monkeypatch):
    client, _wire = provider.client(monkeypatch, failure)

    with pytest.raises(RuntimeError, match="^Failed to generate response: "):
        client.generate("the prompt")


# ---------------------------------------------------------------------------
# Ollama's pull and retry
# ---------------------------------------------------------------------------

MISSING = status(404, {"error": f"model '{MODEL}' not found"})


def test_ollama_pulls_a_missing_model_and_asks_again(monkeypatch):
    client, wire = OLLAMA.client(monkeypatch, MISSING, OLLAMA.text("hello"))
    wire.on("/api/tags", tags("another"))
    wire.on("/api/pull", PULLED)

    assert client.generate("the prompt", system="s") == "hello"

    assert [(s.method, s.path) for s in wire.sent] == [
        ("POST", "/api/generate"), ("GET", "/api/tags"), ("POST", "/api/pull"), ("POST", "/api/generate")]
    first, _listing, pull, again = wire.sent
    assert again.json == first.json and (first.timeout, again.timeout) == (120, 120)
    assert pull.json == {"name": MODEL, "stream": True} and pull.stream is True and pull.timeout == 600


@pytest.mark.parametrize("answer", [MISSING, status(400, {"error": "bad"}), status(500, {"error": "broken"})],
                         ids=["404-but-installed", "400", "500"])
def test_ollama_pulls_nothing_else(answer, monkeypatch):
    client, wire = OLLAMA.client(monkeypatch, answer)  # its listing has the model

    with pytest.raises(RuntimeError):
        client.generate("the prompt")

    assert wire.to("/api/pull") == [] and len(wire.to("/api/generate")) == 1


def test_a_failed_pull_says_which_model_and_why(monkeypatch):
    client, wire = OLLAMA.client(monkeypatch, MISSING)
    wire.on("/api/tags", tags())
    wire.on("/api/pull", lines({"status": "pulling manifest"}, {"error": "disk full"}))

    with pytest.raises(RuntimeError) as raised:
        client.generate("the prompt")

    assert str(raised.value) == f"Failed to pull Ollama model {MODEL}: disk full"


# ---------------------------------------------------------------------------
# ui.ollama_models
# ---------------------------------------------------------------------------

@pytest.fixture
def every_host_resolves(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_a, **_k: [("addr",)])


@pytest.fixture
def wire(monkeypatch, every_host_resolves):
    return Wire(monkeypatch)


def test_the_guis_listing_is_one_unretried_request(wire):
    wire.on("/api/tags", ok({"models": [{"name": "b"}, {"name": "a"}, {"name": "b"}, {"digest": "x"}, "text"]}))

    assert ollama_models.list_ollama_models(f"{URL}/") == ["a", "b"]
    assert ollama_models.list_ollama_models(URL, timeout=1.0) == ["a", "b"]

    assert [(s.method, s.url, s.timeout, s.retries) for s in wire.sent] == [
        ("GET", f"{URL}/api/tags", 3.0, 0), ("GET", f"{URL}/api/tags", 1.0, 0)]


def test_the_guis_listing_tells_no_models_from_no_ollama(wire):
    wire.on("/api/tags", ok({}), ok({"models": None}), status(500, {}), requests.ConnectionError("refused"),
            ok({"models": "x"}), ok([]))

    assert [ollama_models.list_ollama_models(URL) for _ in range(6)] == [[], [], None, None, None, None]


@pytest.mark.parametrize("endpoint", ["", "localhost:11434", "http://[::1:11434", "http://"])
def test_a_malformed_endpoint_is_no_ollama_and_is_not_asked(wire, endpoint):
    assert ollama_models.list_ollama_models(endpoint) is None
    assert wire.sent == []


def test_a_host_that_does_not_resolve_is_not_asked(wire, monkeypatch):
    def unknown(*_a, **_k):
        raise socket.gaierror("Name or service not known")

    monkeypatch.setattr(socket, "getaddrinfo", unknown)

    assert ollama_models.list_ollama_models(URL) is None
    assert wire.sent == []


DEFAULTS = ["http://ollama:11434", "http://host.docker.internal:11434", "http://localhost:11434"]


def test_a_default_endpoint_that_does_not_answer_is_followed_by_the_others(wire):
    wire.on("/api/tags", lambda s: tags("m") if "localhost" in s.url else requests.ConnectionError("refused"))

    assert list(ollama_models.OLLAMA_CANDIDATES) == DEFAULTS
    assert ollama_models.find_ollama(f"{DEFAULTS[1]}/") == (DEFAULTS[2], ["m"])
    assert [s.url for s in wire.sent] == [f"{DEFAULTS[i]}/api/tags" for i in (1, 0, 2)]
    assert {s.timeout for s in wire.sent} == {ollama_models.PROBE_TIMEOUT_S} == {1.5}


def test_the_users_own_endpoint_is_never_swapped(wire):
    wire.on("/api/tags", requests.ConnectionError("refused"))

    assert ollama_models.find_ollama(URL) is None
    assert len(wire.sent) == 1


def test_the_guis_download_reports_each_line_and_finishes(wire):
    wire.on("/api/pull", PULLED)
    progress = []

    assert ollama_models.pull_model(f"{URL}/", "gemma3:4b", lambda *p: progress.append(p), lambda: False) is True

    assert progress == [("pulling manifest", 0, 0), ("pulling abc", 40, 100), ("success", 0, 0)]
    [sent] = wire.sent
    assert (sent.method, sent.url, sent.timeout, sent.retries) == ("POST", f"{URL}/api/pull", 600, 0)
    assert sent.json == {"name": "gemma3:4b", "stream": True} and sent.stream is True


def test_the_guis_download_can_be_cancelled(wire):
    wire.on("/api/pull", PULLED)
    progress = []

    assert ollama_models.pull_model(URL, "m", lambda *p: progress.append(p), lambda: True) is False
    assert progress == [("pulling manifest", 0, 0)]


@pytest.mark.parametrize("answer, message", [
    (lines({"error": "disk full"}), "Failed to pull Ollama model m: disk full"),
    (status(404, {"error": "no such model"}), "Failed to pull Ollama model m: no such model"),
    (status(500, {}), "Failed to pull Ollama model m: 500"),
    (requests.ConnectionError("refused"), "Failed to pull Ollama model m: refused"),
], ids=["error-line", "404", "500", "unreachable"])
def test_a_failed_download_is_a_runtime_error_and_the_next_one_may_start(wire, answer, message):
    wire.on("/api/pull", answer, PULLED)

    with pytest.raises(RuntimeError) as raised:
        ollama_models.pull_model(URL, "m", lambda *_p: None, lambda: False)

    assert str(raised.value) == message
    assert ollama_models.pull_model(URL, "m", lambda *_p: None, lambda: False) is True


def test_one_download_at_a_time(wire):
    wire.on("/api/pull", PULLED)
    refused = []

    def second(*_progress):
        try:
            ollama_models.pull_model(URL, "other", lambda *_p: None, lambda: False)
        except RuntimeError as error:
            refused.append(str(error))

    assert ollama_models.pull_model(URL, "m", second, lambda: False) is True
    assert refused and set(refused) == {ollama_models.PULL_BUSY}
    assert [s.json["name"] for s in wire.sent] == ["m"]


# ---------------------------------------------------------------------------
# The factory and the GUI's provider lists
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("provider, args, endpoint", [
    ("ollama", dict(endpoint="http://o:1", base_url="http://b/v1"), "http://o:1"),
    ("openai", dict(endpoint="http://o:1", base_url="http://b/v1"), "https://api.openai.com/v1"),
    ("anthropic", dict(endpoint="http://o:1", base_url="http://b/v1"), "https://api.anthropic.com"),
    ("openai_compatible", dict(endpoint="http://o:1", base_url="http://b/v1/"), "http://b/v1"),
    ("openai_compatible", dict(endpoint="http://o:1/", base_url=""), "http://o:1"),
    ("metacentrum", dict(endpoint="http://o:1", base_url=""), GATEWAY),
    ("metacentrum", dict(endpoint="http://o:1", base_url="https://m.test/v1"), "https://m.test/v1"),
    ("  OpenAI ", dict(endpoint="http://o:1"), "https://api.openai.com/v1"),
])
def test_the_factory_picks_the_endpoint(provider, args, endpoint):
    client = create_llm_client(provider=provider, model="m", api_key=KEY, **args)

    assert (client.endpoint, client.model) == (endpoint, "m")


@pytest.mark.parametrize("provider", ["none", "", "gemini"])
def test_the_factory_refuses_an_unknown_provider_by_name(provider):
    with pytest.raises(ValueError) as raised:
        create_llm_client(provider=provider, endpoint="http://o:1", model="m")

    message = str(raised.value)
    assert message.startswith(f"Unsupported LLM provider: {provider!r}. Choose from: ")
    assert set(message.partition("Choose from: ")[2].split(", ")) == {p.name for p in FIVE}


def test_the_known_providers():
    assert set(KNOWN_PROVIDERS) == {p.name for p in FIVE}


@pytest.mark.parametrize("provider, configured", [(None, False), ("", False), (" None ", False), ("none", False),
                                                  ("ollama", True), ("gemini", True)])
def test_only_none_and_empty_are_no_llm(provider, configured):
    assert is_llm_configured(provider) is configured


def test_the_guis_provider_lists():
    assert list(dict(llm_settings.PROVIDER_LABELS).items()) == [
        ("none", "None (forms only)"), ("ollama", "Ollama (local)"), ("openai", "OpenAI"),
        ("anthropic", "Anthropic"), ("metacentrum", "MetaCentrum (e-INFRA CZ)"),
        ("openai_compatible", "Other local server")]
    assert list(llm_settings.API_KEY_PROVIDERS) == ["openai", "anthropic", "metacentrum", "openai_compatible"]


# ---------------------------------------------------------------------------
# The Tool services' health check
# ---------------------------------------------------------------------------

def test_the_tool_services_health_check(wire, tmp_path):
    """`check_services_health()` on the orchestrator built over the HTTP Tool services
    (`harness.http_tools`) at the default service URLs (`harness.service_urls()`)."""
    urls = harness.service_urls()
    orchestrator = harness.orchestrator(tmp_path, harness.http_tools(urls))
    names = list(urls)
    answers = {urls[names[0]]: status(500, {}),
               urls[names[1]]: requests.ConnectionError("refused"),
               urls[names[2]]: requests.ReadTimeout("slow")}
    wire.on("/health", lambda s: answers.get(s.url.removesuffix("/health"), ok({})))

    assert orchestrator.check_services_health() == {name: i > 2 for i, name in enumerate(names)}
    assert [(s.method, s.url, s.timeout) for s in wire.sent] == [
        ("GET", f"{url}/health", 5) for url in urls.values()]
