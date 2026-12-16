"""Stage 16, the NiceGUI page: EC1 (no stored key in the browser), EC2 (set and forget in the
dialog), EC3 (the shared-settings notice), EC4's GUI half (a foreign `Host` refused on `/`,
`/health` and `/files/...`) and EC8 (R5-5: Run and Redock without `MCP_SHARED_SECRET`).

GUI tier only (NiceGUI lives in the UI image); skipped on the host:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-docking-ui:<tag> python -m pytest -c ui_nice/pytest.ini \
      tests/acceptance/16/test_stage16_gui.py -p no:cacheprovider --fail-on-skip

This file belongs in the CI `gui-tier` job's file list and in CLAUDE.md's GUI-tier command
(the stage adds it there).

The settings file is the harness's temp file (`nice_env` points `ui.settings.SETTINGS_FILE` at
it); a key is "stored" by `ui.settings.save_settings` before the page is opened. The LLM client
the GUI builds is observed through the provider registry (`LLM_PROVIDERS["openai"]` replaced by
an entry that records what it was built with, as Stage 11's checks do). What the server sends
the browser is the page's HTML (`GET /`) plus every Socket.IO message NiceGUI emits
(`nicegui.core.sio.emit`, wrapped for the test).
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("nicegui")

from nicegui.testing import User  # noqa: E402

from tests.nicegui_harness import (  # noqa: E402
    HISTORY_JOB_ID,
    active_session_with_two_revisions,
    click,
    element,
    eventually,
    set_value,
)
from ui.core.form import BOX_FORM_KEYS  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))

from stage16_support import NEW_KEY, SECRET_ENV, STORED_KEY  # noqa: E402

pytestmark = pytest.mark.acceptance

#: NiceGUI's simulated user reaches the app as `http://test`; `gui.example` is the extra name
#: these checks allow through `DOCKING_ALLOWED_HOSTS`.
ALLOWED_ENV = "test,gui.example"


@pytest.fixture(autouse=True)
def nice_env(nice_env, monkeypatch):
    """The harness's isolation, plus the allowed hosts these checks need, set before the
    `user` fixture runs `ui_nice/app.py`."""
    monkeypatch.setenv("DOCKING_ALLOWED_HOSTS", ALLOWED_ENV)
    return nice_env


@pytest.fixture
def built(monkeypatch) -> list:
    """`openai` builds a recording fake: each build's `api_key`, in order."""
    from services.llm_orchestrator.llm_factory import LLM_PROVIDERS, LLMProvider
    from services.llm_orchestrator.llm_fake import FakeLLMClient

    calls: list = []

    def build(*, endpoint, model, api_key, base_url):
        calls.append(api_key)
        return FakeLLMClient(models=(model,))

    monkeypatch.setitem(LLM_PROVIDERS, "openai", LLMProvider(label="OpenAI", takes_api_key=True, build=build))
    return calls


def _store(key=STORED_KEY) -> None:
    from ui.settings import save_settings

    save_settings({"provider": "openai", "model": "gpt-x", "endpoint": "http://127.0.0.1:9", "base_url": "",
                   "api_key": key, "remember_api_key": bool(key)})


def _file_text() -> str:
    import ui.settings

    path = Path(ui.settings.SETTINGS_FILE)
    return path.read_text(encoding="utf-8") if path.exists() else ""


class Outbound:
    """Every Socket.IO message the server emits while recording."""

    def __init__(self, monkeypatch) -> None:
        from nicegui import core

        self.messages: list = []
        original = core.sio.emit

        async def emit(event, data=None, *args, **kwargs):
            self.messages.append((event, json.dumps(data, default=str)))
            return await original(event, data, *args, **kwargs)

        monkeypatch.setattr(core.sio, "emit", emit)

    def containing(self, text: str) -> list:
        return [event for event, data in self.messages if text in data]


def _elements_containing(user, text: str) -> list:
    """Every element of the page whose props, text, value or content holds *text*."""
    found = []
    for el in list(user.client.elements.values()):
        blob = json.dumps({
            "props": dict(el.props),
            "text": getattr(el, "text", None),
            "value": getattr(el, "value", None),
            "content": getattr(el, "content", None),
        }, default=str)
        if text in blob:
            found.append((type(el).__name__, el.id))
    return found


async def _open_settings(user) -> None:
    click(user, "settings-button")
    await eventually(lambda: element(user, "settings-dialog").value is True)


async def _apply(user) -> None:
    from ui_nice import settings_dialog

    click(user, "settings-apply")
    await eventually(lambda: element(user, "settings-message").text == settings_dialog.APPLIED
                     or element(user, "settings-message").text.startswith("Could not apply"))
    assert element(user, "settings-message").text == settings_dialog.APPLIED, element(user, "settings-message").text


def _state_text(user) -> str:
    state = element(user, "settings-api-key-state")
    return (getattr(state, "text", "") or "").lower()


# ---------------------------------------------------------------------------
# EC1: no stored key in the browser
# ---------------------------------------------------------------------------

async def test_a_remembered_key_never_reaches_the_browser(user: User, page, built, monkeypatch):
    """EC1: the field is empty, the state reads `configured`, and no element, no page HTML and
    no Socket.IO message carries the stored key."""
    _store()
    outbound = Outbound(monkeypatch)

    await user.open("/")
    html = (await user.http_client.get("/")).text
    await _open_settings(user)
    await asyncio.sleep(0.5)  # the outbox sends its updates on its own loop

    assert element(user, "settings-api-key").value in ("", None)
    assert "configured" in _state_text(user) and "not configured" not in _state_text(user), _state_text(user)
    assert _elements_containing(user, STORED_KEY) == []
    assert STORED_KEY not in html
    assert outbound.messages, "no Socket.IO message was recorded: the check would prove nothing"
    assert outbound.containing(STORED_KEY) == []
    # The key is still the server's to use (EC2).
    assert built and built[-1] == STORED_KEY


async def test_without_a_key_the_state_reads_not_configured(user: User, page, built):
    """EC1: "… with none, `not configured`"."""
    _store(key="")

    await user.open("/")
    await _open_settings(user)

    assert "not configured" in _state_text(user), _state_text(user)
    assert element(user, "settings-api-key").value in ("", None)


async def test_the_reveal_toggle_is_gone(user: User, page, built):
    """EC1: "The reveal toggle is gone" (NiceGUI's toggle is a `visibility` icon inside the input)."""
    _store()

    await user.open("/")
    await _open_settings(user)

    api_key = element(user, "settings-api-key")
    icons = [el.props.get("name") for el in api_key.descendants()]
    assert not {"visibility", "visibility_off"} & set(icons), icons


# ---------------------------------------------------------------------------
# EC2: set and forget
# ---------------------------------------------------------------------------

async def test_apply_with_the_field_empty_keeps_the_stored_key(user: User, page, built, monkeypatch):
    """EC2: "Apply with the key field empty keeps the stored key (the GUI's LLM client still gets it)"."""
    _store()
    outbound = Outbound(monkeypatch)
    await user.open("/")
    await _open_settings(user)

    await _apply(user)
    await asyncio.sleep(0.3)

    assert built[-1] == STORED_KEY, built
    assert STORED_KEY in _file_text()
    assert element(user, "settings-api-key").value in ("", None)
    assert "configured" in _state_text(user) and "not configured" not in _state_text(user)
    assert outbound.containing(STORED_KEY) == []


async def test_apply_with_a_value_replaces_the_key(user: User, page, built, monkeypatch):
    """EC2: "Apply with a value replaces it"; reopened, the dialog shows neither key."""
    _store()
    await user.open("/")
    await _open_settings(user)

    set_value(user, "settings-api-key", NEW_KEY)
    await _apply(user)

    assert built[-1] == NEW_KEY, built
    assert NEW_KEY in _file_text() and STORED_KEY not in _file_text()

    click(user, "settings-close")
    await eventually(lambda: element(user, "settings-dialog").value is False)
    outbound = Outbound(monkeypatch)
    await _open_settings(user)
    await asyncio.sleep(0.5)

    assert element(user, "settings-api-key").value in ("", None)
    assert "configured" in _state_text(user) and "not configured" not in _state_text(user)
    assert outbound.containing(NEW_KEY) == [] and outbound.containing(STORED_KEY) == []


async def test_forget_clears_the_key_from_memory_and_the_file(user: User, page, built):
    """EC2: "`settings-api-key-forget` clears it from memory and from the file"; the dialog then
    reads `not configured` and the LLM client is rebuilt without it."""
    _store()
    await user.open("/")
    await _open_settings(user)

    click(user, "settings-api-key-forget")
    await _apply(user)

    assert STORED_KEY not in _file_text()
    assert not page.state.settings.get("api_key")
    assert "not configured" in _state_text(user), _state_text(user)
    assert not built[-1], built


ENV_KEY = "sk-stage16-env-" + "e5" * 12


async def test_forget_with_a_key_in_the_environment_says_where_the_key_comes_from(user: User, page, built,
                                                                                    monkeypatch):
    """EC2: "Forget clears only the remembered key: with `LLM_API_KEY` set in the environment the
    state reads `configured` afterwards, and the dialog says the key comes from the environment".
    The environment's key reaches the browser no more than a stored one (Q5)."""
    monkeypatch.setenv("LLM_API_KEY", ENV_KEY)
    _store()
    outbound = Outbound(monkeypatch)
    await user.open("/")
    await _open_settings(user)

    click(user, "settings-api-key-forget")
    await _apply(user)
    await asyncio.sleep(0.5)

    assert STORED_KEY not in _file_text() and ENV_KEY not in _file_text()
    assert "configured" in _state_text(user) and "not configured" not in _state_text(user), _state_text(user)
    dialog_texts = [str(getattr(el, "text", "") or "") for el in element(user, "settings-dialog").descendants()
                    if el.visible]
    assert any("environment" in text.lower() or "LLM_API_KEY" in text for text in dialog_texts), dialog_texts
    assert built[-1] == ENV_KEY, built
    assert _elements_containing(user, ENV_KEY) == [] and _elements_containing(user, STORED_KEY) == []
    assert outbound.containing(ENV_KEY) == [] and outbound.containing(STORED_KEY) == []


# ---------------------------------------------------------------------------
# EC3: the shared-settings notice
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("stored", [True, False], ids=["openai-with-key", "default-provider"])
async def test_the_dialog_says_the_settings_apply_to_every_browser(user: User, page, built, stored):
    """EC3: "a notice (`settings-shared-notice`) that the provider, model and remembered key apply
    to every browser that opens the GUI"."""
    if stored:
        _store()

    await user.open("/")
    await _open_settings(user)

    notice = element(user, "settings-shared-notice")
    text = " ".join(str(getattr(notice, attr, "") or "") for attr in ("text", "content")).lower()
    assert notice.visible
    assert "browser" in text and "provider" in text and "model" in text and "key" in text, text


# ---------------------------------------------------------------------------
# EC4: the GUI's Host check
# ---------------------------------------------------------------------------

PATHS = ["/", "/health", "/files/job_20261001_000000_abcdef/workflow_results.json"]


@pytest.mark.parametrize("host", ["evil.test", "evil.test:3000", "localhost.evil.test", "127.0.0.1.nip.io"])
@pytest.mark.parametrize("path", PATHS, ids=["page", "health", "files"])
async def test_a_foreign_host_is_refused_with_400(user: User, host, path):
    """EC4: "NiceGUI refuses a foreign `Host` with HTTP 400 on `/`, `/health` and `/files/...`"."""
    reply = await user.http_client.get(path, headers={"Host": host})

    assert reply.status_code == 400, (host, path, reply.status_code, reply.text[:200])


@pytest.mark.parametrize("host", ["localhost", "localhost:3000", "LOCALHOST:3000", "127.0.0.1:3000",
                                  "[::1]:3000", "gui.example", "gui.example:3000"])
async def test_an_allowed_host_is_served(user: User, host):
    """EC4: "… with `localhost`, `127.0.0.1`, `::1` and `DOCKING_ALLOWED_HOSTS` allowed" (port and
    case ignored; IPv6 loopback arrives bracketed)."""
    health = await user.http_client.get("/health", headers={"Host": host})
    files = await user.http_client.get(PATHS[2], headers={"Host": host})

    assert health.status_code == 200 and health.json() == {"status": "healthy"}, (host, health.text[:200])
    assert files.status_code == 404, (host, files.status_code)


# ---------------------------------------------------------------------------
# EC8: the GUI without the secret (R5-5)
# ---------------------------------------------------------------------------

def _job_folders(output_base: Path) -> list:
    return sorted(p.name for p in Path(output_base).iterdir() if p.is_dir())


def _with_valid_form(page) -> None:
    def seed(state):
        state.form.update(input_mode="rcsb", param_protein_id="6lu7", param_ligand_ids_text="ATP")
        state.form.update(zip(BOX_FORM_KEYS, ("1", "2", "3", "20", "20", "20"), strict=True))

    page.seed(seed)


def _no_errors_logged(caplog) -> None:
    errors = [r.getMessage() for r in caplog.records if r.levelname in ("ERROR", "CRITICAL")]
    assert errors == [], errors


async def test_run_without_the_secret_makes_no_job_and_names_the_variable(user: User, page, output_base,
                                                                         monkeypatch, caplog):
    """EC8: "With `MCP_SHARED_SECRET` unset, a Run click … creates no Job folder and shows an
    inline error naming `MCP_SHARED_SECRET`; no exception escapes the handler"."""
    monkeypatch.delenv(SECRET_ENV, raising=False)
    page.use_app_tools()
    _with_valid_form(page)
    await user.open("/")

    click(user, "run-docking")
    await eventually(lambda: SECRET_ENV in (element(user, "action-error").text or ""))

    assert element(user, "action-error").visible
    assert _job_folders(output_base) == []
    assert page.state.bridge is None
    _no_errors_logged(caplog)


async def test_redock_without_the_secret_names_the_variable(user: User, page, output_base, monkeypatch, caplog):
    """EC8: "(and a Redock)": the confirmed Redock is refused inline; no new Job folder appears."""
    monkeypatch.delenv(SECRET_ENV, raising=False)
    page.use_app_tools()

    def seed(state):
        active_session_with_two_revisions(state, output_base)
        state.form["param_center_x"] = "8.0"

    page.seed(seed)
    await user.open("/")
    before = _job_folders(output_base)

    click(user, "run-docking")
    await eventually(lambda: element(user, "redock-dialog").value is True)
    click(user, "confirm-redock")
    await eventually(lambda: SECRET_ENV in (element(user, "action-error").text or ""))

    assert before == [HISTORY_JOB_ID]
    assert _job_folders(output_base) == before
    assert page.state.bridge is None
    _no_errors_logged(caplog)


async def test_run_with_the_secret_still_starts(user: User, page, output_base, monkeypatch):
    """Negative: with the secret set, the same click starts a Job (the check refuses only a
    missing secret)."""
    from tests import harness

    monkeypatch.setenv(SECRET_ENV, harness.TEST_SECRET)
    page.use_app_tools()
    _with_valid_form(page)
    await user.open("/")

    click(user, "run-docking")
    await eventually(lambda: len(_job_folders(output_base)) == 1)

    assert page.state.job_id == _job_folders(output_base)[0]
    assert SECRET_ENV not in (element(user, "action-error").text or "")
