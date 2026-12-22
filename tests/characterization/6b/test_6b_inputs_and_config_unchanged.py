"""What input copying and `common.config` do today, pinned for Stage 6b (EC16).

Left out on purpose (the stage changes them): a stem or basename clash between local files
(R0-22), the folder local files are copied into (`downloads/` today), out-of-range or non-numeric
configuration values (R0-53) and the import-time thread constants of `common.mcp_base`.

The orchestrator and the probe server are built by `tests/harness/` (the orchestrator on a Tool
fake that is never called; the server from settings loaded by `load_server_settings`), so these
pins survive Stage 13's constructor changes. `get_max_tool_runtime_seconds` is not pinned: Stage 13
removes it (R3-24); `MAX_JOB_RUNTIME_SECONDS` is pinned through `load_server_settings`.

    python3 -m pytest tests/characterization/6b -p no:cacheprovider
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from tests import harness


def _orchestrator(tmp_path):
    output_base = tmp_path / "out"
    output_base.mkdir(parents=True, exist_ok=True)
    return harness.orchestrator(output_base, harness.fake_tools())


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# _copy_local_input, no clash
# ---------------------------------------------------------------------------
# The files lie under the output base (amended 2026-12-22, R9-1), inside the allowed roots, so
# these pins hold wherever the roots check sits.

def test_copy_local_input_copies_under_the_same_basename_and_returns_the_normalized_path(tmp_path):
    orchestrator = _orchestrator(tmp_path)
    source = _write(tmp_path / "out" / "uploads" / "HEM.sdf", "HEM CONTENT\n")
    dest = tmp_path / "out" / "dest"
    dest.mkdir()

    returned = orchestrator._copy_local_input(str(source), dest)

    assert (dest / "HEM.sdf").read_text(encoding="utf-8") == "HEM CONTENT\n"
    assert returned == orchestrator.normalize_path(str(dest / "HEM.sdf"))
    assert source.read_text(encoding="utf-8") == "HEM CONTENT\n"


def test_copy_local_input_of_a_missing_file_raises_runtime_error(tmp_path):
    orchestrator = _orchestrator(tmp_path)
    dest = tmp_path / "out" / "dest"
    dest.mkdir()

    with pytest.raises(RuntimeError, match="Local input file not found"):
        orchestrator._copy_local_input(str(tmp_path / "out" / "uploads" / "nope.sdf"), dest)


# ---------------------------------------------------------------------------
# common.config, valid values
# ---------------------------------------------------------------------------

PORT_VARS = {
    "rcsb_downloader": ("RCSB_DOWNLOADER_PORT", 8001),
    "ligand_preparer": ("LIGAND_PREPARER_PORT", 8002),
    "protein_preparer": ("PROTEIN_PREPARER_PORT", 8003),
    "moldina_runner": ("MOLDINA_RUNNER_PORT", 8004),
}


@pytest.mark.parametrize("service", sorted(PORT_VARS))
def test_each_service_port_defaults_and_follows_a_valid_override(monkeypatch, service):
    from common.config import get_service_port

    variable, default = PORT_VARS[service]
    monkeypatch.delenv(variable, raising=False)
    assert get_service_port(service) == default

    monkeypatch.setenv(variable, "18080")
    assert get_service_port(service) == 18080


def test_an_unknown_service_name_raises_key_error():
    from common.config import get_service_port

    with pytest.raises(KeyError):
        get_service_port("no_such_service")


def test_the_tool_runtime_defaults_to_an_hour_and_follows_a_valid_override():
    from common.config import load_server_settings

    assert load_server_settings({}).tool_runtime_seconds == 3600
    assert load_server_settings({"MAX_JOB_RUNTIME_SECONDS": "120"}).tool_runtime_seconds == 120


def test_the_cache_dir_defaults_and_follows_its_override(monkeypatch):
    from common.config import get_cache_dir

    monkeypatch.delenv("CACHE_DIR", raising=False)
    assert get_cache_dir() == "./cache"
    monkeypatch.setenv("CACHE_DIR", "/data/cache")
    assert get_cache_dir() == "/data/cache"


def _server(environ):
    """A probe server with one `slow` Tool, built with the settings `load_server_settings` reads
    from *environ*."""
    from common.config import load_server_settings
    from common.mcp_base import MCPTool
    from common.schemas import MCPToolParameter

    def slow(seconds: float = 0) -> dict:
        time.sleep(float(seconds))
        return {"status": "ok"}

    settings = load_server_settings(environ)
    seconds = MCPToolParameter(name="seconds", type="number", description="how long to sleep",
                               required=False, default=0)
    tools = [MCPTool(name="slow", description="sleeps", parameters=[seconds], handler=slow)]
    return harness.probe_server(tools, tool_runtime_seconds=settings.tool_runtime_seconds,
                                tool_threads=settings.tool_threads,
                                health_reserve_threads=settings.health_reserve_threads)


def test_a_valid_runtime_bounds_each_tool_call():
    """MAX_JOB_RUNTIME_SECONDS=1: a call that outlives it is answered with a timeout error."""
    server = _server({"MAX_JOB_RUNTIME_SECONDS": "1"})
    client = server.app.test_client()

    response = client.post("/mcp", json={"jsonrpc": "2.0", "id": "1", "method": "tool_call",
                                         "params": {"name": "slow", "arguments": {"seconds": 2.5}}},
                           headers=harness.auth_headers())

    body = json.loads(response.data)
    assert "error" in body, body
    assert "timed out after 1s" in body["error"]["message"], body


def test_the_server_with_default_settings_serves_with_twelve_waitress_threads(monkeypatch):
    calls = []
    # Further keyword arguments (such as a request-body cap) are accepted and not pinned here.
    monkeypatch.setattr("waitress.serve",
                        lambda app, host, port, threads, **kwargs: calls.append((host, port, threads)))

    server = _server({})
    server.host = "127.0.0.1"
    server.port = 9999
    server.run()

    assert calls == [("127.0.0.1", 9999, 12)]


def test_health_answers_ok_with_the_service_name():
    server = _server({})
    client = server.app.test_client()

    response = client.get("/health")

    assert response.status_code == 200
    assert isinstance(server.name, str) and server.name
    assert json.loads(response.data) == {"status": "ok", "service": server.name}
