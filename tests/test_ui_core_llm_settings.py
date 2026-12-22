"""Tests for ui/core/llm_settings.py -- hermetic, plain GuiSession."""
import json

import pytest

import ui.settings as settings_module
import ui.settings as ui_settings
from ui.core import llm_settings
from ui.core.state import GuiSession
from ui.worker_cap import WorkerCap


@pytest.fixture
def settings_file(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings_module, "SETTINGS_FILE", path)
    return path


@pytest.fixture
def state():
    return GuiSession(worker_cap=WorkerCap(10, "compose"), settings={"provider": "ollama"}, llm_client="old")


@pytest.mark.parametrize("provider, base_url, api_key", [
    ("openai_compatible", "http://x/v1", "k"), ("ollama", "", ""), ("metacentrum", "", "k"),
])
def test_settings_from_form_strips_and_keeps_only_the_fields_it_shows(provider, base_url, api_key):
    settings = llm_settings.settings_from_form(provider, " m ", " http://e ", " k ", " http://x/v1 ")

    assert settings == {"provider": provider, "model": "m", "endpoint": "http://e", "api_key": api_key,
                        "base_url": base_url, "remember_api_key": False}


@pytest.mark.parametrize("provider", ["ollama", "none"])
def test_a_provider_without_a_key_field_neither_keeps_nor_remembers_one(provider):
    # Its key fields are only hidden; a remembered key must not be saved
    # again with no way to untick it.
    settings = llm_settings.settings_from_form(provider, "m", "", "sk-old", "", remember_api_key=True)

    assert settings["api_key"] == "" and settings["remember_api_key"] is False


def test_a_blank_key_field_with_no_stored_key_stores_none(state, settings_file):
    """The field starts empty because the browser never receives a stored key:
    with nothing stored, an untouched field must leave the key empty, not
    invent one that the dialog would then report as configured."""
    settings = llm_settings.settings_from_form("openai", "gpt-x", "", "   ", "", current=None)

    assert settings["api_key"] == ""


@pytest.mark.parametrize("provider", ["openai", "ollama", "openai_compatible"])
def test_a_provider_without_a_model_is_refused_and_not_saved(state, settings_file, provider):
    # LLM_MODEL is empty by default.
    new = llm_settings.settings_from_form(provider, " ", "http://e", "k", "http://x/v1")

    with pytest.raises(ValueError, match="Pick or type a model"):
        llm_settings.persist_settings(new)
    assert not settings_file.exists()


def test_apply_saves_all_but_the_key_and_rebuilds_the_client(state, settings_file):
    new = llm_settings.settings_from_form("openai", "gpt-x", "", "sk-test", "")

    llm_settings.use_settings(state, new, llm_settings.persist_settings(new))

    assert state.settings == new
    assert state.llm_client is not None and state.llm_client != "old"
    saved = json.loads(settings_file.read_text())
    assert saved["provider"] == "openai" and saved["model"] == "gpt-x"
    assert "api_key" not in saved


def test_settings_the_client_rejects_change_nothing(state, settings_file, monkeypatch):
    # Saved first, a rejected provider would stay on disk and in the session.
    def reject(settings):
        raise ValueError("Unsupported provider")

    monkeypatch.setattr(llm_settings, "build_llm_client", reject)

    with pytest.raises(ValueError):
        new = {"provider": "nope", "model": "m", "endpoint": "", "api_key": "", "base_url": ""}
        llm_settings.use_settings(state, new, llm_settings.persist_settings(new))

    assert state.settings == {"provider": "ollama"} and state.llm_client == "old"
    assert not settings_file.exists()


def test_applying_none_drops_the_client(state, settings_file):
    # "None (forms only)" is a provider like any other in the form;
    # it just has no client, so the chat answers with the setup hint.
    new = llm_settings.settings_from_form("none", "", "", "", "")

    llm_settings.use_settings(state, new, llm_settings.persist_settings(new))

    assert state.llm_client is None
    assert json.loads(settings_file.read_text())["provider"] == "none"


def test_none_is_offered_first():
    assert next(iter(llm_settings.PROVIDER_LABELS)) == "none"


def test_a_remembered_key_is_saved_and_unticking_removes_it(state, settings_file):
    new = llm_settings.settings_from_form("openai", "gpt-x", "", " sk-test ", "", remember_api_key=True)
    llm_settings.persist_settings(new)
    assert json.loads(settings_file.read_text())["api_key"] == "sk-test"

    llm_settings.persist_settings(llm_settings.settings_from_form("openai", "gpt-x", "", "sk-test", ""))
    assert "api_key" not in json.loads(settings_file.read_text())


def test_download_options_are_the_recommended_models_not_yet_downloaded():
    names = [name for name, _, _ in llm_settings.RECOMMENDED_OLLAMA_MODELS]
    options = llm_settings.download_options([names[0], "other:latest"])

    assert list(options) == names[1:]
    _, size, note = llm_settings.RECOMMENDED_OLLAMA_MODELS[1]
    assert options[names[1]] == f"{names[1]} — {size}, {note}"


@pytest.mark.parametrize("environ, key, expected", [
    ({"LLM_API_KEY": "env-k"}, "env-k", True),
    ({"LLM_API_KEY": "env-k"}, "typed-k", False),
    ({}, "typed-k", False),
    ({"LLM_API_KEY": ""}, "", False),
], ids=["the-environments-key", "another-key", "no-environment-key", "both-empty"])
def test_key_from_environment_says_whether_the_key_in_use_is_llm_api_keys(environ, key, expected):
    assert llm_settings.key_from_environment({"api_key": key}, environ) is expected


def test_an_empty_field_keeps_the_current_key_and_a_typed_one_replaces_it():
    current = {"provider": "openai", "api_key": "old"}

    kept = llm_settings.settings_from_form("openai", "m", "", "", "", True, current=current)
    replaced = llm_settings.settings_from_form("openai", "m", "", "new", "", True, current=current)

    assert (kept["api_key"], replaced["api_key"]) == ("old", "new")


def test_forget_also_stops_remembering():
    settings = llm_settings.settings_from_form("openai", "m", "", "", "", True,
                                               current={"api_key": "old"}, forget_api_key=True)

    assert settings["remember_api_key"] is False


def test_the_environment_key_reaches_the_default_endpoint(monkeypatch):
    """With LLM_ENDPOINT unset, the settings' endpoint is the default one, and
    that is still the environment's own destination: refusing it would ask the
    user for a key the environment already holds."""
    monkeypatch.delenv("LLM_ENDPOINT", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    settings = {"provider": "openai_compatible", "base_url": "",
                "endpoint": ui_settings.DEFAULT_ENDPOINT}

    assert ui_settings.environment_key_allowed(settings, {"LLM_API_KEY": "env-k"}) is True


@pytest.mark.parametrize("provider, key, environ, expected", [
    ("openai", "", {"LLM_API_KEY": "env-k"}, "env-k"),
    ("openai", "typed", {"LLM_API_KEY": "env-k"}, "typed"),
    ("openai", "", {}, ""),
    ("ollama", "", {"LLM_API_KEY": "env-k"}, ""),
], ids=["falls-back", "own-key-wins", "no-environment-key", "provider-takes-no-key"])
def test_with_environment_key_fills_an_empty_key_as_loading_does(provider, key, environ, expected):
    settings = {"provider": provider, "api_key": key, "remember_api_key": False}

    assert llm_settings.with_environment_key(settings, environ)["api_key"] == expected
    assert settings["api_key"] == key  # a copy


def test_key_from_environment_reads_the_process_environment_by_default(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "env-k")

    assert llm_settings.key_from_environment({"api_key": "env-k"}) is True


def test_key_from_environment_is_false_without_the_variable_whatever_the_key():
    assert llm_settings.key_from_environment({"api_key": "XXXX"}, {}) is False


def test_forget_leaves_an_empty_key():
    settings = llm_settings.settings_from_form("openai", "m", "", "typed", "", True,
                                               current={"api_key": "old"}, forget_api_key=True)

    assert settings["api_key"] == ""


def test_a_current_without_a_key_leaves_an_empty_key():
    settings = llm_settings.settings_from_form("openai", "m", "", "", "", True, current={"api_key": None})

    assert settings["api_key"] == ""


def test_with_environment_key_reads_the_process_environment_by_default(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "env-k")

    assert llm_settings.with_environment_key({"provider": "openai", "api_key": ""})["api_key"] == "env-k"


# ---------------------------------------------------------------------------
# A key goes only where it was entered for
# ---------------------------------------------------------------------------

STORED = {"provider": "openai_compatible", "model": "m", "endpoint": "http://o:1", "api_key": "sk-stored",
          "base_url": "http://mine/v1", "remember_api_key": True}


@pytest.mark.parametrize("provider, base_url", [
    ("openai_compatible", "http://evil.example/v1"),
    ("openai_compatible", ""),
    ("anthropic", ""),
], ids=["other-base-url", "base-url-cleared", "other-provider"])
def test_an_empty_field_drops_the_stored_key_when_its_destination_changes(provider, base_url):
    settings = llm_settings.settings_from_form(provider, "m", "http://o:1", "", base_url, True, current=STORED)

    assert settings["api_key"] == ""


def test_an_empty_field_keeps_the_stored_key_for_the_same_destination():
    settings = llm_settings.settings_from_form("openai_compatible", "m2", "http://o:1", "", " http://mine/v1 ",
                                               True, current=STORED)

    assert settings["api_key"] == "sk-stored"


def test_a_typed_key_goes_to_the_new_destination():
    settings = llm_settings.settings_from_form("openai_compatible", "m", "", "sk-typed", "http://other/v1",
                                               True, current=STORED)

    assert settings["api_key"] == "sk-typed"


@pytest.mark.parametrize("settings, environ, expected", [
    ({"provider": "openai_compatible", "base_url": "http://evil.example/v1"},
     {"LLM_API_KEY": "env-k", "LLM_PROVIDER": "openai_compatible", "LLM_BASE_URL": "http://mine/v1"}, ""),
    ({"provider": "openai_compatible", "base_url": "http://evil.example/v1"}, {"LLM_API_KEY": "env-k"}, ""),
    ({"provider": "openai_compatible", "base_url": "http://mine/v1"},
     {"LLM_API_KEY": "env-k", "LLM_PROVIDER": "openai_compatible", "LLM_BASE_URL": "http://mine/v1"}, "env-k"),
    ({"provider": "openai_compatible", "base_url": "", "endpoint": "http://e:1"},
     {"LLM_API_KEY": "env-k", "LLM_PROVIDER": "openai_compatible", "LLM_ENDPOINT": "http://e:1"}, "env-k"),
    ({"provider": "metacentrum", "base_url": "http://evil.example/v1"}, {"LLM_API_KEY": "env-k"}, ""),
    ({"provider": "metacentrum", "base_url": ""}, {"LLM_API_KEY": "env-k"}, "env-k"),
], ids=["other-url", "no-environment-url", "same-url", "same-endpoint", "metacentrum-other-url",
        "metacentrum-default"])
def test_the_environment_key_goes_only_to_the_url_the_environment_names(settings, environ, expected):
    filled = llm_settings.with_environment_key({"api_key": "", **settings}, environ)

    assert filled["api_key"] == expected


def test_loading_a_saved_foreign_url_does_not_hand_it_the_environment_key(settings_file, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "env-k")
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    settings_file.write_text(json.dumps({"provider": "openai_compatible", "model": "m",
                                         "base_url": "http://evil.example/v1"}), encoding="utf-8")

    assert settings_module.load_settings()["api_key"] == ""


def test_the_provider_constant_is_exported_by_name():
    """The GUI takes NO_LLM_PROVIDER from here; `__all__` names it and only names that exist."""
    from ui.core import llm_settings

    assert "NO_LLM_PROVIDER" in llm_settings.__all__
    assert all(hasattr(llm_settings, name) for name in llm_settings.__all__)
