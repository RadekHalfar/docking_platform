"""The LLM port's contract: what every `BaseLLMClient` promises, checked on `FakeLLMClient` and on each
adapter over scripted HTTP.

    python3 -m pytest tests/contract/11 -p no:cacheprovider
"""

from __future__ import annotations

import pytest
import requests
from llm_wire import ALL_WIRE_PROVIDERS, BLANK, NOT_TEXT, Case, Wire, error, ok, status

ERRORS = ["LLMTransportError", "LLMAuthError", "LLMRequestError", "LLMResponseError", "LLMEmptyResponseError"]


class _Raise(str):
    """The name of an error the fake is told to raise."""


class _Fake:
    id = "fake"

    def client(self, _monkeypatch, *answers):
        from services.llm_orchestrator.llm_fake import FakeLLMClient

        return FakeLLMClient([error(a)("scripted") if isinstance(a, _Raise) else a for a in answers])

    def text(self, value):
        return value

    def failures(self):
        return [*(Case(name, name, _Raise(name)) for name in ERRORS),
                *(Case(f"empty-{v!r}", "LLMEmptyResponseError", v) for v in (None, *BLANK)),
                *(Case(f"not-text-{v!r}", "LLMResponseError", v) for v in (*NOT_TEXT, b"bytes"))]

    def up(self, _monkeypatch, models):
        from services.llm_orchestrator.llm_fake import FakeLLMClient

        return FakeLLMClient(models=models)

    def down(self, _monkeypatch):
        from services.llm_orchestrator.llm_fake import FakeLLMClient

        yield FakeLLMClient(healthy=False)


class _Adapter:
    def __init__(self, provider):
        self.id = provider.name
        self.provider = provider
        self.text = provider.text
        self.failures = provider.failures

    def client(self, monkeypatch, *answers):
        return self.provider.client(monkeypatch, *answers)[0]

    def up(self, monkeypatch, models):
        Wire(monkeypatch).on(self.provider.models_path, ok(self.provider.listing(list(models))))
        return self.provider.build()

    def down(self, monkeypatch):
        """Clients whose provider is unreachable or broken, or cannot be sent to."""
        for answer in (requests.ConnectionError("refused"), requests.ReadTimeout("timed out"),
                       status(500, {}), status(401, {})):
            Wire(monkeypatch).on(self.provider.models_path, answer)
            yield self.provider.build()
        if self.provider.sends_key:
            for key in ("two\nlines", "dash \N{EN DASH} key"):
                yield self.provider.build(key=key)
        if self.provider.takes_url:
            for url in ("localhost", "http://", "http://[::1"):
                yield self.provider.build(url=url)


ADAPTERS = [_Adapter(p) for p in ALL_WIRE_PROVIDERS]
IMPLEMENTATIONS = [_Fake(), *ADAPTERS]
every_implementation = pytest.mark.parametrize("implementation", IMPLEMENTATIONS, ids=lambda i: i.id)
every_failure = pytest.mark.parametrize(
    "implementation, case",
    [pytest.param(i, c, id=f"{i.id}-{c.id}") for i in IMPLEMENTATIONS for c in i.failures()])


def test_every_registered_provider_is_under_contract():
    from services.llm_orchestrator.llm_factory import LLM_PROVIDERS

    assert set(LLM_PROVIDERS) <= {i.id for i in ADAPTERS}


@every_implementation
def test_it_is_the_port(implementation, monkeypatch):
    from services.llm_orchestrator.llm_base import BaseLLMClient

    client = implementation.client(monkeypatch, implementation.text("x"))

    assert isinstance(client, BaseLLMClient)
    assert isinstance(client.endpoint, str) and isinstance(client.model, str)


@every_implementation
@pytest.mark.parametrize("text", ["plain", "  padded \n", "two\nlines", "česky \N{TEST TUBE}", '{"a": 1}', "0"],
                         ids=["plain", "padded", "two-lines", "unicode", "json", "zero"])
def test_generate_returns_the_text_exactly_as_sent(implementation, monkeypatch, text):
    assert implementation.client(monkeypatch, implementation.text(text)).generate("prompt") == text


@every_implementation
def test_generate_takes_a_system_prompt_and_a_temperature(implementation, monkeypatch):
    client = implementation.client(monkeypatch, *map(implementation.text, ("a", "b", "c")))

    assert client.generate("prompt", "system", 0.7) == "a"
    assert client.generate("prompt", system="system", temperature=0.0) == "b"
    assert client.generate("prompt", system=None) == "c"


@every_failure
def test_generate_raises_the_error_tables_type(implementation, case, monkeypatch):
    client = implementation.client(monkeypatch, case.answer)

    with pytest.raises(Exception) as raised:  # noqa: B017 (the type is checked below)
        client.generate("prompt", system="system")

    assert raised.type.__name__ == case.error, repr(raised.value)
    assert raised.type is error(case.error)


@every_implementation
def test_a_client_works_again_after_a_failure(implementation, monkeypatch):
    case = next(c for c in implementation.failures() if c.error == "LLMTransportError")
    client = implementation.client(monkeypatch, case.answer, implementation.text("back"))

    with pytest.raises(error("LLMTransportError")):
        client.generate("prompt")
    assert client.generate("prompt") == "back"


@every_implementation
def test_a_provider_that_answers_is_healthy_and_lists_its_models(implementation, monkeypatch):
    client = implementation.up(monkeypatch, ("model-a", "model-b"))

    assert client.check_health() is True
    assert client.list_models() == ["model-a", "model-b"]


@every_implementation
def test_health_and_listing_never_raise(implementation, monkeypatch):
    for client in implementation.down(monkeypatch):
        assert client.check_health() is False
        assert client.list_models() == []


@pytest.mark.parametrize("adapter", ADAPTERS, ids=lambda a: a.id)
@pytest.mark.parametrize("body", [None, [], "text", {"models": "x", "data": "x"}, {"models": 5, "data": [5]}])
def test_a_listing_of_another_shape_is_an_empty_list(adapter, monkeypatch, body):
    client, wire = adapter.provider.client(monkeypatch, adapter.text("x"))
    wire.on(adapter.provider.models_path, ok(body))

    assert client.list_models() == []
