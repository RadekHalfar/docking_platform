"""What input copying and `common.config` do today, pinned for Stage 6b (EC16).

Left out on purpose (the stage changes them): a stem or basename clash between local files
(R0-22), the folder local files are copied into (`downloads/` today), out-of-range or non-numeric
configuration values (R0-53) and the import-time thread constants of `common.mcp_base`.

    python3 -m pytest tests/characterization/6b -p no:cacheprovider
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest


def _orchestrator(tmp_path):
    from services.llm_orchestrator.orchestrator import WorkflowOrchestrator

    return WorkflowOrchestrator(output_base=str(tmp_path / "out"))


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# _copy_local_input(s), no clash
# ---------------------------------------------------------------------------

def test_copy_local_input_copies_under_the_same_basename_and_returns_the_normalized_path(tmp_path):
    orchestrator = _orchestrator(tmp_path)
    source = _write(tmp_path / "src" / "HEM.sdf", "HEM CONTENT\n")
    dest = tmp_path / "dest"
    dest.mkdir()

    returned = orchestrator._copy_local_input(str(source), dest)

    assert (dest / "HEM.sdf").read_text(encoding="utf-8") == "HEM CONTENT\n"
    assert returned == orchestrator.normalize_path(str(dest / "HEM.sdf"))
    assert source.read_text(encoding="utf-8") == "HEM CONTENT\n"


def test_copy_local_input_of_a_missing_file_raises_runtime_error(tmp_path):
    orchestrator = _orchestrator(tmp_path)
    dest = tmp_path / "dest"
    dest.mkdir()

    with pytest.raises(RuntimeError, match="Local input file not found"):
        orchestrator._copy_local_input(str(tmp_path / "nope.sdf"), dest)


def test_copy_local_inputs_without_a_clash_keeps_order_names_and_content(tmp_path):
    orchestrator = _orchestrator(tmp_path)
    sources = [_write(tmp_path / "a" / "ATP.sdf", "A\n"), _write(tmp_path / "b" / "HEM.mol2", "B\n"),
               _write(tmp_path / "c" / "NAD.pdb", "C\n")]
    dest = tmp_path / "dest"
    dest.mkdir()

    returned = orchestrator._copy_local_inputs([str(s) for s in sources], dest)

    assert [Path(p).name for p in returned] == ["ATP.sdf", "HEM.mol2", "NAD.pdb"]
    assert returned == [orchestrator.normalize_path(str(dest / s.name)) for s in sources]
    assert [(dest / s.name).read_text(encoding="utf-8") for s in sources] == ["A\n", "B\n", "C\n"]


def test_copy_local_inputs_of_one_file_listed_twice_copies_it_to_one_destination(tmp_path):
    orchestrator = _orchestrator(tmp_path)
    source = _write(tmp_path / "a" / "ATP.sdf", "A\n")
    dest = tmp_path / "dest"
    dest.mkdir()

    returned = orchestrator._copy_local_inputs([str(source), str(source)], dest)

    assert len(returned) == 2 and returned[0] == returned[1]
    assert sorted(p.name for p in dest.iterdir()) == ["ATP.sdf"]


def test_copy_local_inputs_of_nothing_returns_nothing(tmp_path):
    orchestrator = _orchestrator(tmp_path)
    dest = tmp_path / "dest"
    dest.mkdir()

    assert orchestrator._copy_local_inputs([], dest) == []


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


def test_the_tool_runtime_defaults_to_an_hour_and_follows_a_valid_override(monkeypatch):
    from common.config import MAX_TOOL_RUNTIME_DEFAULT, MAX_TOOL_RUNTIME_ENV, get_max_tool_runtime_seconds

    assert (MAX_TOOL_RUNTIME_ENV, MAX_TOOL_RUNTIME_DEFAULT) == ("MAX_JOB_RUNTIME_SECONDS", 3600)
    monkeypatch.delenv("MAX_JOB_RUNTIME_SECONDS", raising=False)
    assert get_max_tool_runtime_seconds() == 3600
    monkeypatch.setenv("MAX_JOB_RUNTIME_SECONDS", "120")
    assert get_max_tool_runtime_seconds() == 120


def test_the_cache_dir_defaults_and_follows_its_override(monkeypatch):
    from common.config import get_cache_dir

    monkeypatch.delenv("CACHE_DIR", raising=False)
    assert get_cache_dir() == "./cache"
    monkeypatch.setenv("CACHE_DIR", "/data/cache")
    assert get_cache_dir() == "/data/cache"


def _server(name="probe"):
    from common.mcp_base import MCPServer, MCPTool

    class _Server(MCPServer):
        def setup_tools(self):
            def slow(seconds: float = 0) -> dict:
                time.sleep(float(seconds))
                return {"status": "ok"}

            self.register_tool(MCPTool(name="slow", description="sleeps", parameters=[], handler=slow))

    server = _Server(name=name, port=9999)
    server.setup_tools()
    return server


def test_a_valid_runtime_bounds_each_tool_call(monkeypatch):
    """MAX_JOB_RUNTIME_SECONDS=1: a call that outlives it is answered with a timeout error."""
    monkeypatch.setenv("MAX_JOB_RUNTIME_SECONDS", "1")
    server = _server()
    client = server.app.test_client()

    response = client.post("/mcp", json={"jsonrpc": "2.0", "id": "1", "method": "tool_call",
                                         "params": {"name": "slow", "arguments": {"seconds": 2.5}}})

    body = json.loads(response.data)
    assert "error" in body, body
    assert "timed out after 1s" in body["error"]["message"], body


def test_the_server_with_default_settings_serves_with_twelve_waitress_threads(monkeypatch):
    for variable in ("MCP_SERVER_THREADS", "MCP_HEALTH_RESERVE_THREADS", "MAX_JOB_RUNTIME_SECONDS"):
        monkeypatch.delenv(variable, raising=False)
    calls = []
    monkeypatch.setattr("waitress.serve", lambda app, host, port, threads: calls.append((host, port, threads)))

    server = _server()
    server.host = "127.0.0.1"
    server.run()

    assert calls == [("127.0.0.1", 9999, 12)]


def test_health_answers_ok_with_the_service_name():
    client = _server("svc").app.test_client()

    response = client.get("/health")

    assert response.status_code == 200
    assert json.loads(response.data) == {"status": "ok", "service": "svc"}
