"""Stage 23, GUI tier: EC7 (the page calls a stored Job a "Job", R10-18) and EC8's widget half (the
upload widgets set the configured limits, R10-20).

GUI tier only (NiceGUI lives in the UI image); skipped on the host:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-docking-ui-test:<tag> python -m pytest -c ui_nice/pytest.ini \
      tests/acceptance/23/test_stage23_gui.py -p no:cacheprovider --fail-on-skip

This file is in the CI `gui-tier` job's file list and in CLAUDE.md's GUI-tier command.

What the page shows is read off the server's elements (NiceGUI 3.17.1): each element's text, its
`label`, `placeholder` and `innerHTML` props, and its tooltips (tooltip elements of their own). The
host half of EC7 (`test_stage23_structure.py`) lists the strings in the source; this half reads the
page as built, with a stored Job listed and loaded.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from nicegui.testing import User

pytest.importorskip("nicegui")

pytestmark = pytest.mark.acceptance

#: As in `test_stage23_structure.py`: texts in which "session" is the glossary's Session (the
#: conversation). None today.
CONVERSATION = frozenset()
_WORD = re.compile(r"\bsessions?\b", re.IGNORECASE)
JOB_ID = "job_20261224_000001_words23"
FAILED_JOB_ID = "job_20261224_000002_words23"


def _shown(user) -> list:
    """Every text the page's elements carry, hidden ones included (a closed expansion's)."""
    from nicegui import ElementFilter

    texts = []
    with user.client:
        for element in ElementFilter(local_scope=False):
            for value in (getattr(element, "text", None), *(element.props.get(k) for k in ("label", "placeholder", "innerHTML"))):
                if isinstance(value, str) and value.strip():
                    texts.append(value)
    return texts


def _calling_a_job_a_session(user) -> list:
    return sorted({t for t in _shown(user) if _WORD.search(t) and t not in CONVERSATION})


def _failed_job(output_base, job_id: str) -> None:
    job_dir = output_base / job_id
    job_dir.mkdir()
    (job_dir / "workflow_results.json").write_text(json.dumps({
        "status": "failed", "errors": ["the tool service is down"], "results": {}}), encoding="utf-8")


@pytest.mark.parametrize("viewed", ["completed", "failed"])
async def test_the_page_calls_a_stored_job_a_job(user: User, page, output_base, viewed):
    """EC7: "No user-visible string in `ui/`, `ui/core/` or `ui_nice/` calls a Job a "session"": the
    Setup tab, the tab listing stored Jobs (one completed, one failed), and the Results tab viewing
    either."""
    from tests.nicegui_harness import (
        completed_job_on_disk,
        open_results,
        open_sessions,
        results_loaded,
        sessions_listed,
    )

    completed_job_on_disk(output_base, JOB_ID)
    _failed_job(output_base, FAILED_JOB_ID)
    page.seed(lambda state: setattr(state, "viewed_job_id", {"completed": JOB_ID, "failed": FAILED_JOB_ID}[viewed]))
    await user.open("/")
    seen = set(_calling_a_job_a_session(user))

    open_sessions(user, page)
    await sessions_listed(page)
    seen |= set(_calling_a_job_a_session(user))

    open_results(user, page)
    await results_loaded(page)
    seen |= set(_calling_a_job_a_session(user))

    assert sorted(seen) == []


async def test_the_upload_widgets_set_the_configured_limits(user: User, page):
    """EC8: "The widget sets the same limits": every upload widget's `max-file-size` is the
    configured size, and every one that takes several files has the configured count as
    `max-files` (NiceGUI's `ui.upload(max_file_size=..., max_files=...)`)."""
    from nicegui import ElementFilter, ui

    from ui.core.uploads import upload_limits

    limits = upload_limits()
    await user.open("/")
    with user.client:
        uploads = list(ElementFilter(kind=ui.upload, local_scope=False))

    assert len(uploads) >= 2
    for upload in uploads:
        assert upload.props.get("max-file-size") == limits.max_file_size, upload.props
        if upload.props.get("multiple"):
            assert upload.props.get("max-files") == limits.max_files, upload.props
