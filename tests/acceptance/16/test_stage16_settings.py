"""Stage 16, EC2 at the settings logic: `api_key_state`, and `settings_from_form`'s keep / replace /
forget of the stored key, through `save_settings` and `load_settings` to the file.

Host tier (no NiceGUI): `ui.core.llm_settings` and `ui.settings`, the settings file pointed at a
temp file (`ui.settings.SETTINGS_FILE`, as the GUI tier's `nice_env` does). The dialog's half is
`test_stage16_gui.py`.

    python3 -m pytest tests/acceptance/16/test_stage16_settings.py -p no:cacheprovider
"""

from __future__ import annotations

import json

import pytest
from stage16_support import NEW_KEY, STORED_KEY

pytestmark = pytest.mark.acceptance

LLM_ENV = ("LLM_PROVIDER", "LLM_MODEL", "LLM_ENDPOINT", "LLM_API_KEY", "LLM_BASE_URL")


@pytest.fixture
def settings_file(tmp_path, monkeypatch):
    import ui.settings

    path = tmp_path / "settings.json"
    monkeypatch.setattr(ui.settings, "SETTINGS_FILE", path)
    for name in LLM_ENV:
        monkeypatch.delenv(name, raising=False)
    return path


def _current(key=STORED_KEY, remember=True):
    return {"provider": "openai", "model": "gpt-x", "endpoint": "http://e:1", "api_key": key,
            "base_url": "", "remember_api_key": remember}


def _form(api_key, **kwargs):
    from ui.core.llm_settings import settings_from_form

    return settings_from_form("openai", "gpt-x", "http://e:1", api_key, "", **kwargs)


# ---------------------------------------------------------------------------
# api_key_state
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("settings, expected", [
    ({"api_key": STORED_KEY}, "configured"),
    ({"api_key": ""}, "not configured"),
    ({}, "not configured"),
    ({"api_key": None}, "not configured"),
], ids=["a-key", "empty", "absent", "none"])
def test_api_key_state_says_configured_or_not(settings, expected):
    """EC2: "`api_key_state(settings) -> str` returns `"configured"` or `"not configured"`"."""
    from ui.core.llm_settings import api_key_state

    assert api_key_state(settings) == expected


def test_api_key_state_never_returns_the_key():
    from ui.core.llm_settings import api_key_state

    assert STORED_KEY not in api_key_state(_current())


# ---------------------------------------------------------------------------
# settings_from_form: keep, replace, forget
# ---------------------------------------------------------------------------

def test_an_empty_key_field_keeps_the_current_key():
    """EC2: "Apply with the key field empty keeps the stored key"; public interface: "an empty
    `api_key` keeps `current`'s key"."""
    settings = _form("", remember_api_key=True, current=_current())

    assert settings["api_key"] == STORED_KEY


def test_a_blank_key_field_keeps_the_current_key_too():
    """Edge: spaces are what an empty field looks like after a stray keystroke."""
    assert _form("   ", remember_api_key=True, current=_current())["api_key"] == STORED_KEY


def test_a_typed_key_replaces_the_current_key():
    """EC2: "Apply with a value replaces it"."""
    assert _form(f"  {NEW_KEY} ", remember_api_key=True, current=_current())["api_key"] == NEW_KEY


def test_forget_drops_the_key_even_with_one_typed():
    """EC2 / public interface: "`forget_api_key` drops it"."""
    assert not _form("", remember_api_key=True, current=_current(), forget_api_key=True)["api_key"]
    assert not _form(NEW_KEY, remember_api_key=True, current=_current(), forget_api_key=True)["api_key"]


def test_without_current_an_empty_field_means_no_key():
    assert not _form("", remember_api_key=True)["api_key"]


def test_a_provider_without_a_key_field_keeps_no_key():
    """As today: a provider that takes no key does not carry one forward from `current`."""
    from ui.core.llm_settings import settings_from_form

    settings = settings_from_form("ollama", "gemma3:4b", "http://o:1", "", "", True, current=_current())

    assert not settings["api_key"] and settings["remember_api_key"] is False


# ---------------------------------------------------------------------------
# Through the file
# ---------------------------------------------------------------------------

def _saved(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_apply_with_an_empty_field_keeps_the_remembered_key_on_disk(settings_file):
    """EC2 end to end on the host: remembered key, Apply with the field empty, reload."""
    from ui.settings import load_settings, save_settings

    save_settings(_current())

    save_settings(_form("", remember_api_key=True, current=load_settings()))

    assert _saved(settings_file)["api_key"] == STORED_KEY
    assert load_settings()["api_key"] == STORED_KEY


def test_apply_with_a_value_replaces_the_remembered_key_on_disk(settings_file):
    from ui.settings import load_settings, save_settings

    save_settings(_current())

    save_settings(_form(NEW_KEY, remember_api_key=True, current=load_settings()))

    assert _saved(settings_file)["api_key"] == NEW_KEY
    assert load_settings()["api_key"] == NEW_KEY


def test_forget_clears_the_key_from_the_file(settings_file):
    """EC2: forget "clears it from memory and from the file"."""
    from ui.core.llm_settings import api_key_state
    from ui.settings import load_settings, save_settings

    save_settings(_current())

    forgotten = _form("", remember_api_key=True, current=load_settings(), forget_api_key=True)
    save_settings(forgotten)

    assert STORED_KEY not in settings_file.read_text(encoding="utf-8")
    assert api_key_state(forgotten) == "not configured"
    assert not load_settings()["api_key"]
    assert api_key_state(load_settings()) == "not configured"


ENV_KEY = "sk-stage16-env-" + "e5" * 12


def test_forget_clears_only_the_remembered_key(settings_file, monkeypatch):
    """EC2: "Forget clears only the remembered key: with `LLM_API_KEY` set in the environment the
    state reads `configured` afterwards" — the key the GUI would use is the environment's."""
    from ui.core.llm_settings import api_key_state
    from ui.settings import load_settings, save_settings

    monkeypatch.setenv("LLM_API_KEY", ENV_KEY)
    save_settings(_current())
    assert load_settings()["api_key"] == STORED_KEY

    save_settings(_form("", remember_api_key=True, current=load_settings(), forget_api_key=True))

    assert STORED_KEY not in settings_file.read_text(encoding="utf-8")
    assert ENV_KEY not in settings_file.read_text(encoding="utf-8")
    reloaded = load_settings()
    assert reloaded["api_key"] == ENV_KEY
    assert api_key_state(reloaded) == "configured"


def test_the_file_keeps_its_shape(settings_file):
    """Public interface: "`load_settings()` and `save_settings()` keep their names and file shape"."""
    from ui.settings import save_settings

    save_settings(_current())

    assert _saved(settings_file) == {"provider": "openai", "model": "gpt-x", "endpoint": "http://e:1",
                                     "base_url": "", "remember_api_key": True, "api_key": STORED_KEY}
