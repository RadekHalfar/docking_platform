"""
LLM factory.

The one place that builds provider-specific adapters. A provider is an entry
of :data:`LLM_PROVIDERS`.

Revisit (R4-17, docs/reviews/R4-2026-12-08.md): the settings dialog shows its
base-URL field by provider name, so a new provider that needs one gets no
field. Fix: ``takes_base_url`` on LLMProvider. Trigger: a sixth provider.
"""
from dataclasses import dataclass
from typing import Callable, Optional

from .llm_adapters import (
    AnthropicAdapter,
    MetaCentrumAdapter,
    OllamaAdapter,
    OllamaModelServer,
    OpenAIAdapter,
    OpenAICompatibleAdapter,
)
from .llm_base import BaseLLMClient, ModelServer


@dataclass(frozen=True)
class LLMProvider:
    """One LLM provider: its name in the GUI, whether the GUI asks for an API
    key, and ``build(*, endpoint, model, api_key, base_url)``."""

    label: str
    takes_api_key: bool
    build: Callable[..., BaseLLMClient]


# In the order the GUI lists them.
LLM_PROVIDERS: dict[str, LLMProvider] = {
    "ollama": LLMProvider(
        "Ollama (local)", False,
        lambda *, endpoint, model, api_key, base_url: OllamaAdapter(endpoint=endpoint, model=model, api_key=api_key),
    ),
    "openai": LLMProvider(
        "OpenAI", True,
        lambda *, endpoint, model, api_key, base_url: OpenAIAdapter(api_key=api_key or "", model=model),
    ),
    "anthropic": LLMProvider(
        "Anthropic", True,
        lambda *, endpoint, model, api_key, base_url: AnthropicAdapter(api_key=api_key or "", model=model),
    ),
    "metacentrum": LLMProvider(
        "MetaCentrum (e-INFRA CZ)", True,
        lambda *, endpoint, model, api_key, base_url: MetaCentrumAdapter(
            api_key=api_key or "", model=model, base_url=base_url or None),
    ),
    "openai_compatible": LLMProvider(
        "Other local server", True,
        lambda *, endpoint, model, api_key, base_url: OpenAICompatibleAdapter(
            base_url=base_url or endpoint, model=model, api_key=api_key or ""),
    ),
}
KNOWN_PROVIDERS = LLM_PROVIDERS.keys()

# The default provider: no LLM until the user picks one. The
# forms, the run and the deterministic chat commands work without it; only
# natural-language parsing needs an LLM, so a default install doesn't have
# to download a local model or ask for an API key first.
NO_LLM_PROVIDER = "none"


def is_llm_configured(provider: Optional[str]) -> bool:
    """False for the ``none`` provider (or an empty one); callers then skip
    building a client instead of asking :func:`create_llm_client` for one."""
    return (provider or "").strip().lower() not in ("", NO_LLM_PROVIDER)


def create_llm_client(
    provider: str,
    endpoint: str,
    model: str,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
) -> BaseLLMClient:
    """Create an LLM client for the selected provider.

    Args:
        provider: A key of LLM_PROVIDERS.
        endpoint: Ollama endpoint URL (used only for the 'ollama' provider).
        model: Model name to use.
        api_key: API key for cloud providers (OpenAI, Anthropic, MetaCentrum)
                 or optional auth for openai_compatible servers.
        base_url: Base URL for 'openai_compatible' servers (e.g.
                  http://localhost:1234/v1 for LM Studio). Falls back to
                  endpoint when not set. For 'metacentrum', overrides the
                  default https://llm.ai.e-infra.cz/v1 gateway URL.
    """
    entry = LLM_PROVIDERS.get(provider.strip().lower())
    if entry is None:
        raise ValueError(
            f"Unsupported LLM provider: {provider!r}. Choose from: {', '.join(KNOWN_PROVIDERS)}"
        )
    return entry.build(endpoint=endpoint, model=model, api_key=api_key, base_url=base_url)


def create_model_server(endpoint: str) -> ModelServer:
    """The Ollama at *endpoint*, to list and download its models."""
    return OllamaModelServer(endpoint)
