"""The LLM port's contract against a real provider (opt-in).

    python3 -m pytest tests/contract/11 -m integration -p no:cacheprovider

`LLM_PROVIDER`, `LLM_ENDPOINT`, `LLM_MODEL`, `LLM_API_KEY` and `LLM_BASE_URL` choose it; without
`LLM_PROVIDER` it is the local Ollama, through `ollama` and through `openai_compatible`. Anything but
a local server needs `ALLOW_PAID_LLM=1` and never runs in CI. At most two `generate` calls reach a
provider, and no model is pulled.
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit

import pytest
from llm_wire import error

from services.llm_orchestrator.llm_factory import create_llm_client, is_llm_configured

pytestmark = pytest.mark.integration

OLLAMA = "http://localhost:11434"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "host.docker.internal", "ollama"}


def _targets() -> dict:
    provider = (os.getenv("LLM_PROVIDER") or "").strip().lower()
    if is_llm_configured(provider):
        return {provider: dict(provider=provider, endpoint=os.getenv("LLM_ENDPOINT") or OLLAMA,
                               model=os.getenv("LLM_MODEL") or "", api_key=os.getenv("LLM_API_KEY"),
                               base_url=os.getenv("LLM_BASE_URL"))}
    return {"ollama": dict(provider="ollama", endpoint=OLLAMA, model="gemma3:4b"),
            "openai_compatible": dict(provider="openai_compatible", endpoint=OLLAMA, model="gemma3:4b",
                                      base_url=f"{OLLAMA}/v1")}


TARGETS = _targets()


@pytest.fixture(params=sorted(TARGETS))
def target(request):
    chosen = TARGETS[request.param]
    url = (chosen.get("base_url") if request.param == "openai_compatible" else None) or chosen["endpoint"]
    local = request.param in ("ollama", "openai_compatible") and urlsplit(url).hostname in LOCAL_HOSTS
    if not local and (os.getenv("ALLOW_PAID_LLM") != "1" or os.getenv("CI")):
        pytest.skip(f"{request.param} may be paid: set ALLOW_PAID_LLM=1 (never in CI)")
    return chosen


def test_a_live_provider_is_healthy_lists_its_models_and_returns_text(target):
    client = create_llm_client(**target)
    assert client.check_health() is True, f"{target['provider']} does not answer at {client.endpoint}"
    models = client.list_models()
    assert models
    if target["provider"] == "ollama":  # generate would pull it
        assert target["model"] in models, f"install {target['model']} first: this suite never pulls"

    text = client.generate("Reply with the single word: ready", system="You answer with one word.", temperature=0.1)

    assert isinstance(text, str) and text.strip()


def test_a_live_provider_refuses_a_model_it_does_not_have(target):
    if target["provider"] == "ollama":
        pytest.skip("the ollama adapter would pull the model")
    client = create_llm_client(**{**target, "model": "no-such-model-stage-11"})

    with pytest.raises((error("LLMRequestError"), error("LLMAuthError"))):  # some gateways answer 401 or 403
        client.generate("Reply with the single word: ready")


@pytest.mark.parametrize("provider", ["ollama", "openai_compatible"])
def test_a_closed_port_is_a_transport_error(provider):
    closed = "http://127.0.0.1:9"
    client = create_llm_client(provider, closed, "m", base_url=closed)

    assert client.check_health() is False
    with pytest.raises(error("LLMTransportError"), match="^Failed to generate response: "):
        client.generate("prompt")


def test_a_live_ollama_lists_its_installed_models(target):
    if target["provider"] != "ollama":
        pytest.skip("not a model server")
    from services.llm_orchestrator.llm_factory import create_model_server

    assert target["model"] in create_model_server(target["endpoint"]).installed_models()
