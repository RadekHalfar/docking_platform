"""The `ModelServer` port's contract, checked on `FakeModelServer` and on the Ollama server over
scripted HTTP.

    python3 -m pytest tests/contract/11 -p no:cacheprovider
"""

from __future__ import annotations

import pytest
import requests
from llm_wire import PULLED, URL, Wire, error, tags


class _Fake:
    def up(self, _monkeypatch, *models):
        from services.llm_orchestrator.llm_fake import FakeModelServer

        return FakeModelServer(models)

    def down(self, _monkeypatch):
        from services.llm_orchestrator.llm_fake import FakeModelServer

        return FakeModelServer(reachable=False)


class _Ollama:
    def up(self, monkeypatch, *models):
        from services.llm_orchestrator.llm_factory import create_model_server

        installed = list(models)

        def pull(sent):
            installed.append(sent.json["name"])
            return PULLED

        wire = Wire(monkeypatch)
        wire.on("/api/tags", lambda _sent: tags(*installed))
        wire.on("/api/pull", pull)
        return create_model_server(URL)

    def down(self, monkeypatch):
        from services.llm_orchestrator.llm_factory import create_model_server

        wire = Wire(monkeypatch)
        wire.on("/api/tags", requests.ConnectionError("refused"))
        wire.on("/api/pull", requests.ConnectionError("refused"))
        return create_model_server(URL)


every_server = pytest.mark.parametrize("kind", [_Fake(), _Ollama()], ids=["fake", "ollama"])


@every_server
def test_it_is_the_port(kind, monkeypatch):
    from services.llm_orchestrator.llm_base import ModelServer

    assert isinstance(kind.up(monkeypatch), ModelServer)


@every_server
def test_installed_models_are_sorted(kind, monkeypatch):
    server = kind.up(monkeypatch, "mistral", "gemma3:4b")

    assert server.installed_models() == ["gemma3:4b", "mistral"]
    assert server.installed_models(timeout=1.5) == ["gemma3:4b", "mistral"]


@every_server
def test_a_server_without_models_is_not_an_unreachable_one(kind, monkeypatch):
    assert kind.up(monkeypatch).installed_models() == []
    assert kind.down(monkeypatch).installed_models() is None


@every_server
def test_a_finished_pull_installs_the_model(kind, monkeypatch):
    server, progress = kind.up(monkeypatch, "mistral"), []

    assert server.pull_model("gemma3:4b", on_progress=lambda *p: progress.append(p)) is True

    assert server.installed_models() == ["gemma3:4b", "mistral"]
    assert progress
    for text, completed, total in progress:
        assert isinstance(text, str) and isinstance(completed, int) and isinstance(total, int)


@every_server
def test_a_pull_needs_neither_callback(kind, monkeypatch):
    assert kind.up(monkeypatch).pull_model("gemma3:4b") is True


@every_server
def test_a_cancelled_pull_returns_false_after_reporting_progress(kind, monkeypatch):
    progress = []

    pulled = kind.up(monkeypatch).pull_model(
        "gemma3:4b", on_progress=lambda *p: progress.append(p), should_cancel=lambda: bool(progress))

    assert pulled is False and len(progress) == 1


@every_server
def test_a_pull_from_an_unreachable_server_is_a_transport_error(kind, monkeypatch):
    server = kind.down(monkeypatch)

    with pytest.raises(error("LLMTransportError")):
        server.pull_model("gemma3:4b")
