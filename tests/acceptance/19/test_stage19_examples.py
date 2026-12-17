"""Stage 19, EC10 (and the public interface's URL and exit-code promise for both example scripts):
`example_complete_workflow.py` exits 1 on a refused connection, a missing `MCP_SHARED_SECRET` or a
`failed` result; both scripts take the service URLs from `MCP_*_URL` and exit 0 on success.

Host tier, in process: each script is run as `python <script>` runs it (`runpy`, `__main__`), its
exit code read from `SystemExit` (an exception escaping the script counts as exit 1, as the
interpreter would exit). Its HTTP calls go through Stage 13's scripted wire to probe servers
(`harness.probe_server`) at the URLs these checks put in `MCP_*_URL`; a URL nothing answers is a
refused connection. The working directory is a temp folder (the script's `demo_output/` lands
there, and the probe's docking answer leaves its pose files there, as the shared volume would).

    python3 -m pytest tests/acceptance/19/test_stage19_examples.py -p no:cacheprovider
"""

from __future__ import annotations

import runpy

import pytest
from stage19_support import REPO, TEST_URLS, URL_VARS, contract_example, example_services

from tests import harness

pytestmark = pytest.mark.acceptance

COMPLETE = "example_complete_workflow.py"
PREPARE = "example_prepare_ligand.py"


def _exit_code(script: str) -> int:
    """The exit code `python <script>` would end with."""
    try:
        runpy.run_path(str(REPO / script), run_name="__main__")
    except SystemExit as stop:
        code = stop.code
        if code is None:
            return 0
        return code if isinstance(code, int) else 1
    except Exception:  # an uncaught exception ends the interpreter with exit 1
        return 1
    return 0


@pytest.fixture
def environment(monkeypatch, tmp_path):
    """`MCP_*_URL` pointing at `TEST_URLS`, the secret set, a temp working directory."""
    for service, var in URL_VARS.items():
        monkeypatch.setenv(var, TEST_URLS[service])
    monkeypatch.setenv("MCP_SHARED_SECRET", harness.TEST_SECRET)
    monkeypatch.chdir(tmp_path)
    return tmp_path / "demo_output"


def _hosts_reached(wire) -> set:
    return {sent.url.split("/")[2] for sent in wire.sent}


# ---------------------------------------------------------------------------
# Success, at the MCP_*_URL services
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("script, tools", [
    (COMPLETE, {"download_structures", "prepare_proteins", "prepare_ligands", "run_docking"}),
    (PREPARE, {"download_structures", "prepare_ligands"}),
])
def test_the_example_exits_0_after_calling_the_services_named_by_mcp_url(script, tools, environment,
                                                                          monkeypatch):
    """The public interface: "exit 0 on success"; "URLs from `MCP_RCSB_DOWNLOADER_URL`,
    `MCP_LIGAND_PREPARER_URL`, `MCP_PROTEIN_PREPARER_URL`, `MCP_MOLDINA_RUNNER_URL`" (the services
    answer only there)."""
    calls, wire = example_services(monkeypatch, environment)

    code = _exit_code(script)

    assert {tool for tool, _ in calls} >= tools, calls
    assert _hosts_reached(wire) <= {url.split("/")[2] for url in TEST_URLS.values()}, _hosts_reached(wire)
    assert code == 0


# ---------------------------------------------------------------------------
# EC10: every failure exits 1
# ---------------------------------------------------------------------------

def test_a_refused_connection_exits_1(environment, monkeypatch):
    """EC10: "exits 1 on a refused connection" (no service answers at the `MCP_*_URL`s)."""
    from tool_wire import Wire

    wire = Wire(monkeypatch)  # no routes: every request is refused

    code = _exit_code(COMPLETE)

    assert wire.sent, "the script made no request"
    assert code == 1


@pytest.mark.parametrize("script", [COMPLETE, PREPARE])
def test_a_missing_shared_secret_exits_1(script, environment, monkeypatch):
    """EC10: "exits 1 on … a missing `MCP_SHARED_SECRET`" (and the interface's "1 on any failure"
    for the second script)."""
    example_services(monkeypatch, environment)
    monkeypatch.delenv("MCP_SHARED_SECRET", raising=False)

    assert _exit_code(script) == 1


def _failed_protein(arguments):
    return {"status": "failed", "prepared_proteins": [], "errors": [
        {"protein": path, "error": "no atoms left after cleaning"} for path in arguments["protein_paths"]],
        "successful": 0, "failed": len(arguments["protein_paths"]), "total": len(arguments["protein_paths"]),
        "preparation_version": 2}


def _refused_docking(arguments):
    raise RuntimeError("every ligand failed to dock")


FAILED = {
    "download_structures": lambda a: contract_example("rcsb-downloader", "download_structures.failed.json"),
    "prepare_proteins": _failed_protein,
    "prepare_ligands": lambda a: contract_example("ligand-preparer", "prepare_ligands.failed.json"),
    "run_docking": _refused_docking,
}


@pytest.mark.parametrize("tool", list(FAILED))
def test_a_failed_result_exits_1(tool, environment, monkeypatch):
    """EC10: "exits 1 on … a `failed` result" — each Tool result's `status` is checked (the
    download and preparation answers are the contracts' `failed` examples; moldina-runner has no
    `failed` status and refuses the call instead, which is a failure too)."""
    calls, _ = example_services(monkeypatch, environment, replace={tool: FAILED[tool]})

    code = _exit_code(COMPLETE)

    assert tool in {name for name, _ in calls}, calls
    assert code == 1
