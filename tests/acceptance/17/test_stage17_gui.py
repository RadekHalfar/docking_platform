"""Stage 17, EC7 (markdown): hostile markdown and HTML in an LLM-extracted protein or ligand ID, a
`ligand_folder` (a backtick inside the chat summary's code span included), an upload name, a
`job_id`, a Session's `first_error` (and its protein) and an exception text reaches the page as
text in every markdown element (the chat, `ui/core/form.py`'s parameter summary, the Sessions
tab, the Results tab's "Session … failed." line); NiceGUI's client-side sanitising stays on.

GUI tier only (NiceGUI lives in the UI image); skipped on the host:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-docking-ui:<tag> python -m pytest -c ui_nice/pytest.ini \
      tests/acceptance/17/test_stage17_gui.py -p no:cacheprovider --fail-on-skip

This file belongs in the CI `gui-tier` job's file list and in CLAUDE.md's GUI-tier command (the
stage adds it there).

"Reaches the page as text" is read off what the server renders: NiceGUI 3.17.1's `ui.markdown`
renders to HTML on the server (its `innerHTML` prop), and the browser shows that after DOMPurify.
Each check finds every markdown element on the page whose rendering carries the payload's marker
word, and asserts that none of them holds a link, an image or a script element, and that its text
shows the payload's characters as typed. The LLM is the provider registry's `ollama` entry
replaced by a scripted `FakeLLMClient` (the harness's settings pick `ollama`).
"""

from __future__ import annotations

import html
import json
import re

import pytest

pytest.importorskip("nicegui")

from nicegui import ElementFilter, ui  # noqa: E402
from nicegui.elements.upload_files import SmallFileUpload  # noqa: E402
from nicegui.testing import User  # noqa: E402

from tests.nicegui_harness import (  # noqa: E402
    element,
    eventually,
    open_results,
    open_sessions,
    results_loaded,
    send_chat,
    sessions_listed,
)

pytestmark = pytest.mark.acceptance

MARK = "zq17"
#: A link, an image, a script, bold and a code span, each carrying the marker word.
PAYLOAD = f"[{MARK}](http://e.t) ![{MARK}](i.png) <script>{MARK}</script> **{MARK}** `{MARK}`"
#: The same, without `/`, for what is a file or folder name.
NAME_PAYLOAD = f"[{MARK}](e.t) ![{MARK}](i.png) <script>{MARK} **{MARK}** `{MARK}`"
ACTIVE = re.compile(r"<\s*(a|img|script)\b", re.IGNORECASE)


@pytest.fixture(autouse=True)
def nice_env(nice_env, monkeypatch):
    """The harness's isolation, plus the simulated user's host allowed (`http://test`)."""
    monkeypatch.setenv("DOCKING_ALLOWED_HOSTS", "test")
    return nice_env


def _llm_replies(monkeypatch, *replies) -> None:
    """The page's LLM answers *replies* in turn (a fresh client per page)."""
    from services.llm_orchestrator.llm_factory import LLM_PROVIDERS, LLMProvider
    from services.llm_orchestrator.llm_fake import FakeLLMClient

    monkeypatch.setitem(LLM_PROVIDERS, "ollama", LLMProvider(
        label="Ollama", takes_api_key=False, build=lambda **_settings: FakeLLMClient(list(replies))))


def _rendered(user) -> list:
    """The server-rendered HTML of every markdown element on the page carrying the marker."""
    with user.client:
        found = list(ElementFilter(kind=ui.markdown, local_scope=False))
    return [str(e.props.get("innerHTML", "")) for e in found if MARK in str(e.props.get("innerHTML", ""))]


def _text(rendered: str) -> str:
    return html.unescape(re.sub(r"<[^>]*>", "", rendered))


def _assert_shown_as_text(user, payload: str) -> None:
    rendered = _rendered(user)
    assert rendered, "the payload reached no markdown element"
    shown = [r for r in rendered if payload in _text(r)]
    assert shown, f"the payload is not shown as typed: {rendered}"
    for one in rendered:
        assert not ACTIVE.search(one), one


async def _shown_eventually(user, payload: str) -> None:
    """Wait for the page to render the payload (as text, or as markup), then judge what is there."""
    try:
        await eventually(lambda: any(payload in _text(r) for r in _rendered(user))
                         or any(ACTIVE.search(r) for r in _rendered(user)))
    except AssertionError:
        pass  # judged below, with what was rendered in the message
    _assert_shown_as_text(user, payload)


async def test_an_llm_extracted_protein_id_is_shown_as_text(user: User, page, monkeypatch):
    _llm_replies(monkeypatch, json.dumps({"services": ["dock"], "parameters": {"protein_id": PAYLOAD}}))
    await user.open("/")

    await send_chat(user, page, "dock the protein I named")

    await _shown_eventually(user, PAYLOAD)


async def test_llm_extracted_ligand_ids_are_shown_as_text(user: User, page, monkeypatch):
    _llm_replies(monkeypatch, json.dumps({"services": ["dock"], "parameters": {"protein_id": "1hsg",
                                                                               "ligand_ids": [PAYLOAD]}}))
    await user.open("/")

    await send_chat(user, page, "dock the ligand I named")

    await _shown_eventually(user, PAYLOAD)


#: A ligand folder holding a backtick (it closes the chat summary's code span) and the rest.
FOLDER_PAYLOAD = f"/data/x`{MARK}` ![{MARK}](i.png) [{MARK}](e.t) <script>{MARK} **{MARK}**"


async def test_an_llm_extracted_ligand_folder_is_shown_as_text(user: User, page, monkeypatch):
    """EC7: "a `ligand_folder` (including a backtick inside the chat summary's code span)" — in
    the chat summary and in the parameter summary of `ui/core/form.py`."""
    _llm_replies(monkeypatch, json.dumps({"services": ["dock"], "parameters": {"protein_id": "1hsg",
                                                                               "ligand_folder": FOLDER_PAYLOAD}}))
    await user.open("/")

    await send_chat(user, page, "dock the folder I named")

    await _shown_eventually(user, FOLDER_PAYLOAD)


async def test_an_exception_text_is_shown_as_text(user: User, page, monkeypatch):
    from services.llm_orchestrator.llm_base import LLMTransportError

    _llm_replies(monkeypatch, LLMTransportError(PAYLOAD))
    await user.open("/")

    await send_chat(user, page, "dock something")

    await _shown_eventually(user, PAYLOAD)


async def test_a_protein_upload_name_is_shown_as_text(user: User, page):
    await user.open("/")

    await element(user, "upload-protein").handle_uploads(
        [SmallFileUpload(f"{NAME_PAYLOAD}.pdb", "chemical/x-pdb", b"ATOM\n")])

    await _shown_eventually(user, f"{NAME_PAYLOAD}.pdb")


async def test_ligand_upload_names_are_shown_as_text(user: User, page):
    await user.open("/")

    await element(user, "upload-ligands").handle_uploads(
        [SmallFileUpload(f"{NAME_PAYLOAD}.sdf", "chemical/x-mdl-sdfile", b"x\n")])

    await _shown_eventually(user, f"{NAME_PAYLOAD}.sdf")


def _failed_session(output_base, folder: str, *, error: str, protein_stem: str) -> None:
    job_dir = output_base / folder
    job_dir.mkdir()
    (job_dir / "workflow_results.json").write_text(json.dumps({
        "status": "failed", "errors": [error],
        "results": {"get_input_files": {"protein_path": f"/app/orchestrator_output/{folder}/{protein_stem}.pdb"}},
    }), encoding="utf-8")


async def test_a_failed_sessions_first_error_is_shown_as_text(user: User, page, output_base):
    _failed_session(output_base, "job_20261216_000001_s17aaa", error=PAYLOAD, protein_stem="1HSG")
    await user.open("/")

    open_sessions(user, page)
    await sessions_listed(page)

    await _shown_eventually(user, PAYLOAD)


async def test_a_sessions_folder_name_and_protein_are_shown_as_text(user: User, page, output_base):
    """A Session's `job_id` line (its folder name) and the protein named from its result."""
    _failed_session(output_base, f"job_{NAME_PAYLOAD}", error="it failed", protein_stem=NAME_PAYLOAD)
    await user.open("/")

    open_sessions(user, page)
    await sessions_listed(page)

    await _shown_eventually(user, f"job_{NAME_PAYLOAD}")
    _assert_shown_as_text(user, f"{NAME_PAYLOAD} — it failed")


async def test_the_results_tabs_failed_session_line_shows_the_job_id_as_text(user: User, page, output_base):
    """EC7: "the Results tab's "Session … failed." line" with a hostile `job_id` (folder name)."""
    folder = f"job_{NAME_PAYLOAD}"
    _failed_session(output_base, folder, error="it failed", protein_stem="1HSG")
    page.seed(lambda state: setattr(state, "viewed_job_id", folder))
    await user.open("/")

    open_results(user, page)
    await results_loaded(page)

    await _shown_eventually(user, folder)


async def test_niceguis_sanitising_stays_on_for_the_guis_markdown(user: User):
    """EC7's pin: the GUI's one markdown widget keeps `sanitize=True`, NiceGUI's default."""
    from ui_nice.widgets import markdown

    await user.open("/")
    with user.client:
        ours = markdown("x")
        default = ui.markdown("x")

    assert ours.props.get("sanitize") is True
    assert default.props.get("sanitize") is True
