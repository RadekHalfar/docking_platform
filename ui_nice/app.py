"""NiceGUI GUI entry point. Run: ``python ui_nice/app.py`` with
the repo root on ``PYTHONPATH`` (the container sets ``/workspace``).

Serves the page at ``/``, a ``/health`` route for the compose
healthcheck, and the Results tab's downloads at ``/files/<job_id>/<path>``
streamed from disk, and only files inside that
session's directory (``ui.core.results_view.open_job_file``). A request
whose ``Host`` header names no allowed host (``localhost``, ``127.0.0.1``,
``::1`` and ``DOCKING_ALLOWED_HOSTS``; port and case ignored) is refused with
HTTP 400 on every route, so a page on another site cannot reach the GUI
through a rebound DNS name. Each
browser client gets its own :class:`GuiSession` when its page is built;
nothing per-user lives at module level.
"""
from __future__ import annotations

import functools
import os
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from nicegui import app, ui
from starlette.middleware.trustedhost import TrustedHostMiddleware

from common.config import gui_host_patterns, load_allowed_hosts, load_tool_service_settings
from common.mcp_client import HttpToolServices
from ui.core.results_view import DOWNLOAD_ROUTE, open_job_file
from ui.core.state import GuiSession
from ui.settings import build_llm_client, load_settings
from ui.worker_cap import detect_moldina_worker_cap
from ui_nice.layout import PAGE_TITLE, build_page
from ui_nice.mol_viewer import serve_vendor_files

PORT = 3000

# Read once from docker-compose.yml / the environment: shared config, not
# per-user state.
WORKER_CAP = detect_moldina_worker_cap()
OUTPUT_BASE = Path(os.getenv("OUTPUT_BASE", "/workspace/orchestrator_output"))

serve_vendor_files()

app.add_middleware(TrustedHostMiddleware, allowed_hosts=gui_host_patterns(load_allowed_hosts(None)))


@functools.lru_cache(maxsize=1)
def tool_services() -> HttpToolServices:
    """The tool-call adapter every docking run of this process uses, built on the first run from
    ``MCP_*_URL`` and ``MCP_SHARED_SECRET`` (compose requires the secret, so a missing one stops
    the GUI's container before it starts)."""
    settings = load_tool_service_settings()
    return HttpToolServices(settings.urls, settings.secret)


@app.get("/health")
def health() -> dict:
    return {"status": "healthy"}


@app.get(DOWNLOAD_ROUTE + "/{job_id}/{rel_path:path}")
def download(job_id: str, rel_path: str) -> StreamingResponse:
    # Served from the descriptor the check opened, not from the path again:
    # see ui.core.results_view.open_job_file.
    fd = open_job_file(OUTPUT_BASE, job_id, rel_path)
    if fd is None:
        raise HTTPException(status_code=404, detail="Not found")
    size = os.fstat(fd).st_size
    name = Path(rel_path).name

    def chunks():
        with os.fdopen(fd, "rb") as handle:
            while chunk := handle.read(64 * 1024):
                yield chunk

    return StreamingResponse(
        chunks(),
        media_type="application/octet-stream",
        headers={
            "content-length": str(size),
            "content-disposition": f'attachment; filename="{name}"',
        },
    )


@ui.page("/", title=PAGE_TITLE)
def index() -> None:
    # Settings are re-read per client: another tab may have saved new ones.
    settings = load_settings()
    state = GuiSession(worker_cap=WORKER_CAP, settings=settings, llm_client=build_llm_client(settings))
    build_page(state, OUTPUT_BASE, tool_services)


if __name__ in {"__main__", "__mp_main__"}:
    ui.run(host="0.0.0.0", port=PORT, reload=False, show=False, title=PAGE_TITLE, favicon="🧬")
