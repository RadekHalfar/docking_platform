"""Stage 13 over the wire, in a throwaway stack: EC5 and EC6 in all four services, and EC7 (the
documented setup still runs: compose refuses a missing secret, every `run` container gets the
stack's secret, and a full Workflow runs through `HttpToolServices` inside `script-runner`).

Opt-in Docker tier (a throwaway stack, never the owner's):

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/13/test_stage13_docker.py -m docker -p no:cacheprovider

The Workflow docks copies of the repository's fixtures (`mini_protein.pdb`, `benzene.sdf`), placed
in a fresh folder under the output base's `uploads/` the way uploads land (local input files must
sit under the allowed roots), with a tiny search, so it needs no network and takes seconds; Stage 5's redocking validation is run
separately (`docs/stages/13/acceptance.md`).
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import textwrap
import uuid

import pytest
import requests
from stage13_support import ALL_STEPS, REPO

pytestmark = [pytest.mark.docker, pytest.mark.acceptance]

SERVICES = ("rcsb-downloader", "ligand-preparer", "protein-preparer", "moldina-runner")
VAR = "MCP_SHARED_SECRET"
LISTING = {"jsonrpc": "2.0", "id": "d1", "method": "tools/list"}


def _post(url: str, body, *, secret=None, raw=False):
    headers = {"Content-Type": "application/json"}
    if secret is not None:
        headers["Authorization"] = f"Bearer {secret}"
    data = body if raw else json.dumps(body)
    return requests.post(f"{url}/mcp", data=data, headers=headers, timeout=60)


def _in_runner(stack, code: str, service: str = "script-runner") -> subprocess.CompletedProcess:
    return stack.run(service, "python", "-c", textwrap.dedent(code), timeout=1800)


@pytest.mark.parametrize("service", SERVICES)
def test_every_service_answers_401_and_32004_without_the_secret(throwaway_stack, service):
    url = throwaway_stack.url(service)

    for secret in (None, "w" * 48):
        reply = _post(url, LISTING, secret=secret)
        assert reply.status_code == 401, (service, reply.text)
        assert reply.json()["error"]["code"] == -32004
        assert reply.json()["id"] is None

    assert _post(url, LISTING, secret=throwaway_stack.secret).status_code == 200
    assert requests.get(f"{url}/health", timeout=30).status_code == 200


@pytest.mark.parametrize("service", SERVICES)
def test_every_service_refuses_unknown_argument_names_with_32602(throwaway_stack, service):
    url = throwaway_stack.url(service)
    tool = _post(url, LISTING, secret=throwaway_stack.secret).json()["result"]["tools"][0]
    arguments = {p["name"]: "x" for p in tool["parameters"] if p["required"]}
    arguments.update({"bogus_one": 1, "bogus_two": 2})

    reply = _post(url, {"jsonrpc": "2.0", "id": "d2", "method": "tool_call",
                        "params": {"name": tool["name"], "arguments": arguments}}, secret=throwaway_stack.secret)

    error = reply.json()["error"]
    assert error["code"] == -32602, (service, error)
    assert "bogus_one" in error["message"] and "bogus_two" in error["message"]


def test_an_unauthenticated_tool_call_runs_nothing(throwaway_stack):
    url = throwaway_stack.url("ligand-preparer")
    folder = f"unauth13_{uuid.uuid4().hex[:8]}"
    call = {"jsonrpc": "2.0", "id": "d3", "method": "tool_call",
            "params": {"name": "prepare_ligands",
                       "arguments": {"ligand_paths": [], "output_dir": f"/app/orchestrator_output/{folder}"}}}
    probe = f"import os, sys; sys.exit(0 if os.path.exists('/workspace/orchestrator_output/{folder}') else 3)"

    assert _post(url, call).status_code == 401
    assert _in_runner(throwaway_stack, probe).returncode == 3

    assert _post(url, call, secret=throwaway_stack.secret).status_code == 200
    assert _in_runner(throwaway_stack, probe).returncode == 0, "the probe cannot see what the service writes"


def test_the_real_data_curls(throwaway_stack):
    """The real-data example's three `curl`s, from Python."""
    url = throwaway_stack.url("rcsb-downloader")

    truncated = _post(url, '{"jsonrpc": "2.0", "id": "1", "method": "tools/li', secret=throwaway_stack.secret, raw=True)
    assert truncated.status_code == 400 and truncated.json()["error"]["code"] == -32700

    anonymous = _post(url, LISTING)
    assert anonymous.status_code == 401 and anonymous.json()["error"]["code"] == -32004

    assert requests.get(f"{url}/health", timeout=30).status_code == 200


@pytest.mark.parametrize("runner", ["script-runner", "chem-runner"])
def test_run_containers_get_the_stacks_secret(throwaway_stack, runner):
    done = _in_runner(throwaway_stack, f"""
        import hashlib, os
        print("SHA", hashlib.sha256(os.environ.get("{VAR}", "").encode()).hexdigest())
    """, service=runner)

    expected = hashlib.sha256(throwaway_stack.secret.encode()).hexdigest()
    assert f"SHA {expected}" in done.stdout, done.stdout + done.stderr


def test_a_full_workflow_runs_through_the_real_adapter_in_the_stack(throwaway_stack):
    job = f"job_stage13_{uuid.uuid4().hex[:8]}"
    uploads = f"/workspace/orchestrator_output/uploads/stage13_{uuid.uuid4().hex[:8]}"
    done = _in_runner(throwaway_stack, f"""
        import json
        import shutil
        from pathlib import Path
        from common.config import load_tool_service_settings
        from common.mcp_client import HttpToolServices
        from tests import harness

        # Local input files must sit under the allowed roots, so the fixtures go in as uploads do.
        uploads = Path({uploads!r})
        uploads.mkdir(parents=True, exist_ok=True)
        protein = shutil.copy("/workspace/tests/fixtures/mini_protein.pdb", uploads / "mini_protein.pdb")
        ligand = shutil.copy("/workspace/tests/fixtures/benzene.sdf", uploads / "benzene.sdf")

        settings = load_tool_service_settings()
        tools = HttpToolServices(settings.urls, settings.secret)
        orchestrator = harness.orchestrator(Path("/workspace/orchestrator_output"), tools)
        results = orchestrator.execute_workflow({{
            "services": {ALL_STEPS!r},
            "parameters": {{
                "protein_file": str(protein),
                "ligand_files": [str(ligand)],
                "center": [6.0, 12.0, 18.0], "box_size": [24.0, 24.0, 24.0],
                "cpu": 2, "population": 20, "exhaustiveness": 1, "num_modes": 3,
            }},
        }}, job_id={job!r})
        dock = results["results"].get("dock", {{}})
        print("RESULT13 " + json.dumps({{
            "status": results["status"], "executed": results["services_executed"],
            "errors": results["errors"], "docked": dock.get("successful"),
            "converted": len(results["results"].get("visualize", {{}}).get("converted", [])),
        }}))
    """)

    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT13 ")]
    assert lines, done.stdout[-4000:] + done.stderr[-4000:]
    summary = json.loads(lines[-1][len("RESULT13 "):])
    assert summary["status"] == "completed", summary
    assert summary["executed"] == ALL_STEPS, summary
    assert summary["docked"] >= 1 and summary["converted"] >= 1, summary


def _compose_config(tmp_path, secret):
    env = {k: v for k, v in os.environ.items() if k != VAR}
    if secret is not None:
        env[VAR] = secret
    empty = tmp_path / "empty.env"
    empty.write_text("", encoding="utf-8")
    return subprocess.run(
        ["docker", "compose", "-f", str(REPO / "docker-compose.yml"), "--env-file", str(empty),
         "--profile", "dev", "config", "--format", "json"],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=120)


def test_compose_stops_naming_the_secret_when_env_lacks_it(tmp_path):
    done = _compose_config(tmp_path, None)

    assert done.returncode != 0, done.stdout[:2000]
    assert VAR in done.stderr + done.stdout


def test_compose_passes_the_secret_to_every_consumer(tmp_path):
    secret = "c" * 40
    done = _compose_config(tmp_path, secret)

    assert done.returncode == 0, done.stderr
    services = json.loads(done.stdout)["services"]
    for name in (*SERVICES, "script-runner", "chem-runner", "ui"):
        assert services[name]["environment"].get(VAR) == secret, name
