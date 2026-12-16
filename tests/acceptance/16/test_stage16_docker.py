"""Stage 16 in a throwaway stack: EC4 over the wire (each service refuses a foreign `Host` and
answers `localhost`; the compose healthchecks still pass; the services still answer each other's
callers by compose name), EC5 (compose starts `ui` with the narrowed mounts) and the services'
half of the real-data example's `curl`s.

Opt-in Docker tier (a throwaway stack, never the owner's):

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/16/test_stage16_docker.py -m docker -p no:cacheprovider

The GUI's half of the real-data example (a key configured, the page and its websocket frames,
`curl` against port 3000) is the owner's check in `docs/stages/16/acceptance.md`: the
`throwaway_stack` fixture starts the four tool services, not the GUI.
"""

from __future__ import annotations

import json
import os
import subprocess
import textwrap

import pytest
import requests
from stage16_support import COMPOSE_NAMES, REPO, SERVICES

from tests import harness

pytestmark = [pytest.mark.docker, pytest.mark.acceptance]

LISTING = {"jsonrpc": "2.0", "id": "d16", "method": "tools/list"}


@pytest.mark.parametrize("service", COMPOSE_NAMES)
def test_every_service_refuses_a_foreign_host_and_answers_localhost(throwaway_stack, service):
    """EC4 and the real-data example: `curl -H "Host: evil.test"` is refused, `Host: localhost` answered."""
    url = throwaway_stack.url(service)
    headers = {"Content-Type": "application/json", **harness.stack_headers(throwaway_stack)}

    for path, method in (("/health", "GET"), ("/mcp", "POST")):
        refused = requests.request(method, f"{url}{path}", headers={**headers, "Host": "evil.test"},
                                   data=json.dumps(LISTING), timeout=30)
        assert refused.status_code == 400, (service, path, refused.text)
        assert refused.json()["error"]["code"] == -32600, (service, path, refused.text)
        assert "Host not allowed" in refused.json()["error"]["message"]

        answered = requests.request(method, f"{url}{path}", headers={**headers, "Host": "localhost"},
                                    data=json.dumps(LISTING), timeout=30)
        assert answered.status_code == 200, (service, path, answered.text)


@pytest.mark.parametrize("service", COMPOSE_NAMES)
def test_the_compose_healthchecks_still_pass(throwaway_stack, service):
    """EC4: "the compose healthchecks … keep working" (`curl -f http://localhost:<port>/health` inside)."""
    assert throwaway_stack.health(service), f"{service}'s healthcheck fails"


def test_the_services_answer_their_compose_names_inside_the_stack(throwaway_stack):
    """EC4: each service's compose name is in its allowed set, so `script-runner` (and the GUI,
    and `chem-runner`) still reach them; a neighbour's name is refused."""
    calls = [(f"http://{compose}:{port}/health", compose) for compose, port in SERVICES.values()]
    wrong = [(f"http://{compose}:{port}/health", next(c for c in COMPOSE_NAMES if c != compose))
             for compose, port in SERVICES.values()]
    code = textwrap.dedent(f"""
        import json, urllib.request, urllib.error
        out = {{}}
        for kind, rows in (("own", {calls!r}), ("neighbour", {wrong!r})):
            for url, host in rows:
                request = urllib.request.Request(url, headers={{"Host": host}})
                try:
                    with urllib.request.urlopen(request, timeout=30) as reply:
                        out[kind + " " + url] = reply.status
                except urllib.error.HTTPError as error:
                    out[kind + " " + url] = error.code
        print("HOSTS16 " + json.dumps(out))
    """)
    done = throwaway_stack.run("script-runner", "python", "-c", code, timeout=600)

    lines = [line for line in done.stdout.splitlines() if line.startswith("HOSTS16 ")]
    assert lines, done.stdout[-3000:] + done.stderr[-3000:]
    statuses = json.loads(lines[-1][len("HOSTS16 "):])
    assert {k: v for k, v in statuses.items() if k.startswith("own ")} == {
        f"own {url}": 200 for url, _ in calls}, statuses
    assert set(v for k, v in statuses.items() if k.startswith("neighbour ")) == {400}, statuses


def test_a_full_tool_call_still_crosses_the_stack_by_compose_name(throwaway_stack):
    """EC4: the documented callers keep working — a Tool call from `script-runner` through the
    real adapter at the compose URLs (the Docking-box refusal: it crosses the envelope, the secret
    and the Host check, and writes nothing; every path in one work folder under
    `/app/orchestrator_output`). EC7: a deliberate refusal keeps its message."""
    done = throwaway_stack.run("script-runner", "python", "-c", textwrap.dedent("""
        from common.config import load_tool_service_settings
        from common.mcp_client import HttpToolServices
        from common.tool_port import ToolRefusedError
        settings = load_tool_service_settings()
        tools = HttpToolServices(settings.urls, settings.secret)
        print("HEALTH16", sorted(name for name, up in tools.healthy().items() if up))
        try:
            tools.call("moldina_runner", "run_docking", {
                "receptor_path": "/app/orchestrator_output/stage16_hosts/r.pdbqt",
                "ligand_paths": ["/app/orchestrator_output/stage16_hosts/L.pdbqt"],
                "output_dir": "/app/orchestrator_output/stage16_hosts/docking_results", "center": [0.0, 0.0],
                "box_size": [20.0, 20.0, 20.0]}, timeout=120)
        except ToolRefusedError as error:
            print("REFUSED16", error.code, repr(error.message))
    """), timeout=600)

    out = done.stdout[-3000:] + done.stderr[-3000:]
    assert "HEALTH16 ['ligand_preparer', 'moldina_runner', 'protein_preparer', 'rcsb_downloader']" in done.stdout, out
    assert "REFUSED16 -32000 'Tool execution failed: center: expected 3 numbers, got 2'" in done.stdout, out


def test_compose_starts_the_ui_with_the_narrowed_mounts(tmp_path):
    """EC5 with compose itself resolving the file: the `ui` service's binds hold neither the repo
    root nor `cache/`, and `ui_settings/` is mounted read-write."""
    env = dict(os.environ)
    env["MCP_SHARED_SECRET"] = "c" * 40
    empty = tmp_path / "empty.env"
    empty.write_text("", encoding="utf-8")
    done = subprocess.run(
        ["docker", "compose", "-f", str(REPO / "docker-compose.yml"), "--env-file", str(empty),
         "config", "--format", "json"],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr

    volumes = json.loads(done.stdout)["services"]["ui"].get("volumes") or []
    sources = {os.path.normcase(os.path.normpath(v.get("source", ""))): v for v in volumes if v.get("type") == "bind"}
    root = os.path.normcase(os.path.normpath(str(REPO)))
    cache = os.path.normcase(os.path.normpath(str(REPO / "cache")))
    settings = os.path.normcase(os.path.normpath(str(REPO / "ui_settings")))

    assert root not in sources and cache not in sources, sorted(sources)
    assert settings in sources and not sources[settings].get("read_only"), sorted(sources)
