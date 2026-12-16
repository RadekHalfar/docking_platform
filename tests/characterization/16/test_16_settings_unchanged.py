"""Characterisation for Stage 16: how the GUI's LLM settings are loaded, formed, saved and turned
into a client stays as it was, outside what the stage changes on purpose (EC1/EC2: the key never
shown, an empty field keeping the stored key, Forget; EC5: where the file lives).

Pinned from the code before Stage 16 (2026-12-16) by calling `ui.settings` and
`ui.core.llm_settings` with the settings file pointed at a temp file (the module attribute
`ui.settings.SETTINGS_FILE`, as Stage 6b's characterisation and the GUI tier's `nice_env` do).
`settings_from_form` is called without the new `current` / `forget_api_key` arguments: that call
is unchanged by the stage. Stage 6b's characterisation already pins `load_settings`' merging of
the environment and the file; these add the save side and the round trip.

    python3 -m pytest tests/characterization/16 -p no:cacheprovider
"""

from __future__ import annotations

import json
import os

import pytest

pytestmark = pytest.mark.acceptance

KEY = "sk-char16-" + "k" * 20
LLM_ENV = ("LLM_PROVIDER", "LLM_MODEL", "LLM_ENDPOINT", "LLM_API_KEY", "LLM_BASE_URL")


@pytest.fixture
def settings_file(tmp_path, monkeypatch):
    import ui.settings

    path = tmp_path / "settings.json"
    monkeypatch.setattr(ui.settings, "SETTINGS_FILE", path)
    for name in LLM_ENV:
        monkeypatch.delenv(name, raising=False)
    return path


def _saved(path):
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# save_settings
# ---------------------------------------------------------------------------

def test_save_writes_the_four_fields_and_the_remember_flag_without_the_key_unless_remembered(settings_file):
    from ui.settings import save_settings

    save_settings({"provider": "openai", "model": "gpt-x", "endpoint": "http://e:1", "base_url": "",
                   "api_key": KEY, "remember_api_key": False})

    assert _saved(settings_file) == {"provider": "openai", "model": "gpt-x", "endpoint": "http://e:1",
                                     "base_url": "", "remember_api_key": False}


def test_save_writes_a_remembered_key(settings_file):
    from ui.settings import save_settings

    save_settings({"provider": "openai", "model": "gpt-x", "endpoint": "http://e:1", "base_url": "",
                   "api_key": KEY, "remember_api_key": True})

    assert _saved(settings_file)["api_key"] == KEY and _saved(settings_file)["remember_api_key"] is True


def test_save_with_remember_but_no_key_writes_no_key(settings_file):
    from ui.settings import save_settings

    save_settings({"provider": "openai", "model": "m", "endpoint": "e", "base_url": "", "api_key": "",
                   "remember_api_key": True})

    assert "api_key" not in _saved(settings_file) and _saved(settings_file)["remember_api_key"] is True


def test_unticking_remember_removes_a_saved_key(settings_file):
    from ui.settings import save_settings

    base = {"provider": "openai", "model": "m", "endpoint": "e", "base_url": "", "api_key": KEY}
    save_settings({**base, "remember_api_key": True})
    save_settings({**base, "remember_api_key": False})

    assert KEY not in settings_file.read_text(encoding="utf-8")


def test_save_keeps_only_the_keys_it_is_given(settings_file):
    """Odd but pinned: a field missing from the settings is not written at all."""
    from ui.settings import save_settings

    save_settings({"provider": "ollama"})

    assert _saved(settings_file) == {"provider": "ollama", "remember_api_key": False}


@pytest.mark.skipif(os.name != "posix", reason="file modes are POSIX")
def test_the_file_is_written_0600(settings_file):
    from ui.settings import SETTINGS_FILE_MODE, save_settings

    save_settings({"provider": "openai", "model": "m", "endpoint": "e", "base_url": "", "api_key": KEY,
                   "remember_api_key": True})

    assert SETTINGS_FILE_MODE == 0o600
    assert settings_file.stat().st_mode & 0o777 == 0o600


# ---------------------------------------------------------------------------
# The round trip
# ---------------------------------------------------------------------------

def test_a_remembered_key_is_loaded_back_for_the_server_to_use(settings_file):
    from ui.settings import load_settings, save_settings

    save_settings({"provider": "openai", "model": "gpt-x", "endpoint": "http://e:1", "base_url": "",
                   "api_key": KEY, "remember_api_key": True})

    assert load_settings() == {"provider": "openai", "model": "gpt-x", "endpoint": "http://e:1",
                               "api_key": KEY, "base_url": "", "remember_api_key": True}


def test_a_key_not_remembered_comes_from_the_environment_after_a_reload(settings_file, monkeypatch):
    from ui.settings import load_settings, save_settings

    monkeypatch.setenv("LLM_API_KEY", "env-key-placeholder")
    save_settings({"provider": "openai", "model": "m", "endpoint": "e", "base_url": "", "api_key": KEY,
                   "remember_api_key": False})

    assert load_settings()["api_key"] == "env-key-placeholder"


def test_a_remembered_key_wins_over_the_environment(settings_file, monkeypatch):
    from ui.settings import load_settings, save_settings

    monkeypatch.setenv("LLM_API_KEY", "env-key-placeholder")
    save_settings({"provider": "openai", "model": "m", "endpoint": "e", "base_url": "", "api_key": KEY,
                   "remember_api_key": True})

    assert load_settings()["api_key"] == KEY


# ---------------------------------------------------------------------------
# settings_from_form (called as before the stage)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("provider, expected_key, expected_base, remember", [
    ("openai", KEY, "", True),
    ("anthropic", KEY, "", True),
    ("metacentrum", KEY, "", True),
    ("openai_compatible", KEY, "http://b/v1", True),
    ("ollama", "", "", False),
    ("none", "", "", False),
])
def test_the_form_keeps_only_the_fields_its_provider_shows(provider, expected_key, expected_base, remember):
    from ui.core.llm_settings import settings_from_form

    settings = settings_from_form(provider, " model ", " http://e:1 ", f" {KEY} ", " http://b/v1 ", True)

    assert settings == {"provider": provider, "model": "model", "endpoint": "http://e:1",
                        "api_key": expected_key, "base_url": expected_base, "remember_api_key": remember}


def test_the_providers_that_take_a_key():
    from ui.core.llm_settings import API_KEY_PROVIDERS

    assert set(API_KEY_PROVIDERS) == {"openai", "anthropic", "metacentrum", "openai_compatible"}


# ---------------------------------------------------------------------------
# persist_settings and build_llm_client
# ---------------------------------------------------------------------------

def test_a_provider_without_a_model_is_refused_and_nothing_is_saved(settings_file):
    from ui.core.llm_settings import MODEL_REQUIRED, persist_settings, settings_from_form

    with pytest.raises(ValueError) as caught:
        persist_settings(settings_from_form("openai", "", "http://e:1", KEY, "", True))

    assert str(caught.value) == MODEL_REQUIRED.format(provider="OpenAI")
    assert not settings_file.exists()


def test_the_none_provider_saves_and_builds_no_client(settings_file):
    from ui.core.llm_settings import persist_settings, settings_from_form

    client = persist_settings(settings_from_form("none", "", "http://e:1", "", ""))

    assert client is None
    assert _saved(settings_file)["provider"] == "none"


def test_persist_builds_the_client_with_the_settings_key_then_saves(settings_file, monkeypatch):
    from services.llm_orchestrator.llm_factory import LLM_PROVIDERS, LLMProvider
    from services.llm_orchestrator.llm_fake import FakeLLMClient
    from ui.core.llm_settings import persist_settings, settings_from_form

    built = []

    def build(*, endpoint, model, api_key, base_url):
        built.append((endpoint, model, api_key, base_url, settings_file.exists()))
        return FakeLLMClient()

    monkeypatch.setitem(LLM_PROVIDERS, "openai", LLMProvider(label="OpenAI", takes_api_key=True, build=build))

    client = persist_settings(settings_from_form("openai", "gpt-x", "http://e:1", KEY, "", False))

    assert isinstance(client, FakeLLMClient)
    assert built == [("http://e:1", "gpt-x", KEY, "", False)]
    assert _saved(settings_file) == {"provider": "openai", "model": "gpt-x", "endpoint": "http://e:1",
                                     "base_url": "", "remember_api_key": False}
