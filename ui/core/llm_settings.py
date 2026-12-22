"""The LLM settings form's logic.

Loading and saving the settings file is ``ui.settings``' job.
"""
from __future__ import annotations

import os
from typing import Any, Mapping, Optional

from services.llm_orchestrator import NO_LLM_PROVIDER, is_llm_configured
from services.llm_orchestrator.llm_factory import LLM_PROVIDERS
from ui.settings import DEFAULT_ENDPOINT, build_llm_client, chosen_url, environment_key_allowed, save_settings

__all__ = [
    "NO_LLM_PROVIDER",
    "PROVIDER_LABELS",
    "API_KEY_PROVIDERS",
    "MODEL_REQUIRED",
    "RECOMMENDED_OLLAMA_MODELS",
    "download_options",
    "api_key_state",
    "key_from_environment",
    "settings_from_form",
    "with_environment_key",
    "persist_settings",
    "use_settings",
]

PROVIDER_LABELS = {
    NO_LLM_PROVIDER: "None (forms only)",
    **{name: provider.label for name, provider in LLM_PROVIDERS.items()},
}
# The providers that take an API key field.
API_KEY_PROVIDERS = tuple(name for name, provider in LLM_PROVIDERS.items() if provider.takes_api_key)
# Apply's refusal of a provider without a model: LLM_MODEL defaults to
# empty, so nothing else supplies one.
MODEL_REQUIRED = "Pick or type a model for {provider}."

# The Ollama models the settings dialog offers to download, as
# (name, download size, note). The same two README's "Choose an LLM" table
# recommends: gemma3:4b is the light choice, and the model the platform's
# live checks parse workflows with; the Qwen 2.5 Coder 7B Q4
# build has stronger instruction following but wants 16 GB RAM. Any other
# Ollama library name can be typed in the dialog.
RECOMMENDED_OLLAMA_MODELS = (
    ("gemma3:4b", "3.3 GB", "lighter; fine for 8–16 GB RAM"),
    ("qwen2.5-coder:7b-instruct-q4_K_M", "4.7 GB", "strong instruction following; 16 GB RAM"),
)


def download_options(downloaded) -> dict:
    """The recommended Ollama models not in *downloaded*, as {name: label}."""
    return {
        name: f"{name} — {size}, {note}"
        for name, size, note in RECOMMENDED_OLLAMA_MODELS
        if name not in downloaded
    }


def api_key_state(settings: Mapping[str, Any]) -> str:
    """``"configured"`` when *settings* hold the API key the GUI would use, else ``"not configured"``.

    The dialog shows this instead of the key, which never leaves the server."""
    return "configured" if settings.get("api_key") else "not configured"


def key_from_environment(settings: Mapping[str, Any], environ: Optional[Mapping[str, str]] = None) -> bool:
    """Whether the key in *settings* is the one ``LLM_API_KEY`` supplies (so forgetting the
    remembered key leaves it configured)."""
    env_key = (os.environ if environ is None else environ).get("LLM_API_KEY", "")
    return bool(env_key) and settings.get("api_key") == env_key


def settings_from_form(
    provider: str, model: str, endpoint: str, api_key: str, base_url: str, remember_api_key: bool = False,
    *, current: Optional[Mapping[str, Any]] = None, forget_api_key: bool = False,
) -> dict:
    """The settings the form's fields describe, stripped.

    The API key field starts empty, because the browser never receives a stored key: an empty
    (or blank) field keeps *current*'s key while the key's destination stays the same (the
    provider, and the URL it is sent to, :func:`ui.settings.chosen_url`), a typed one replaces it,
    and *forget_api_key* drops it either way and stops remembering one. So the form cannot send a
    stored key to a URL it names.

    A hidden field's value is dropped instead of silently carried into the
    new client (or the settings file):
    - only ``openai_compatible`` has a Base URL field. For every other
      provider (including metacentrum, which has no override field yet) a
      stale value left over from an earlier openai_compatible session goes;
    - only :data:`API_KEY_PROVIDERS` have the API key and "Remember" fields,
      so for the others no key is kept or remembered.
    """
    takes_key = provider in API_KEY_PROVIDERS
    settings = {
        "provider": provider,
        "model": model.strip(),
        "endpoint": endpoint.strip(),
        "api_key": "",
        "base_url": base_url.strip() if provider == "openai_compatible" else "",
        "remember_api_key": bool(remember_api_key) and takes_key and not forget_api_key,
    }
    key = api_key.strip()
    if forget_api_key:
        key = ""
    elif not key and current is not None and _same_destination(settings, current):
        key = current.get("api_key") or ""
    settings["api_key"] = key if takes_key else ""
    return settings


def _same_destination(settings: Mapping[str, Any], current: Mapping[str, Any]) -> bool:
    """Whether a key for *current* would go to the same place under *settings*."""
    return settings.get("provider") == current.get("provider") and chosen_url(settings) == chosen_url(current)


def with_environment_key(settings: Mapping[str, Any], environ: Optional[Mapping[str, str]] = None) -> dict:
    """A copy of *settings* whose empty key is ``LLM_API_KEY``'s, for a provider that takes a key:
    what loading the settings file gives (``ui.settings.load_settings``), so a forgotten key falls
    back to the environment's. Not for a URL the settings chose that the environment does not
    name (:func:`ui.settings.environment_key_allowed`)."""
    env = os.environ if environ is None else environ
    filled = dict(settings)
    if (settings.get("provider") in API_KEY_PROVIDERS and not settings.get("api_key")
            and environment_key_allowed(settings, env)):
        filled["api_key"] = env.get("LLM_API_KEY", "")
    return filled


def persist_settings(new_settings: dict):
    """Build the LLM client for *new_settings*, then save them; returns the
    client. Built first, so settings it rejects are not saved -- as is a
    provider without a model (:data:`MODEL_REQUIRED`, ValueError). The API
    key is written to disk only when ``remember_api_key`` is set
    (``ui.settings.save_settings``)."""
    provider = new_settings["provider"]
    if is_llm_configured(provider) and not new_settings["model"]:
        raise ValueError(MODEL_REQUIRED.format(provider=PROVIDER_LABELS.get(provider, provider)))
    client = build_llm_client(new_settings)
    save_settings(new_settings)
    return client


def use_settings(state, new_settings: dict, client) -> None:
    """Make *new_settings* and their client this session's. The API key
    stays in the session state for immediate use."""
    state.settings = new_settings
    state.llm_client = client


