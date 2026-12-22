"""Stage 17 in a throwaway stack: EC3 over the wire (a 9 MiB POST without the secret is answered 413
before it is buffered) and the real-data example (a crafted call whose `output_dir` lies in another
Job folder than its inputs is refused and leaves that folder untouched; a real Workflow with a
ligand folder of 8 files still runs).

Opt-in Docker tier (a throwaway stack, never the owner's; images built from this stage's code):

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/17/test_stage17_docker.py -m docker -p no:cacheprovider
"""

from __future__ import annotations

import http.client
import json
import textwrap
import uuid
from urllib.parse import urlsplit

import pytest
from stage17_support import names_argument

from tests import harness

pytestmark = [pytest.mark.docker, pytest.mark.acceptance]

SERVICES = ("rcsb-downloader", "ligand-preparer", "protein-preparer", "moldina-runner")
MIB = 1024 * 1024
#: The output base as `script-runner` sees it, and as the services see it.
RUNNER_BASE = "/workspace/orchestrator_output"
SERVICE_BASE = "/app/orchestrator_output"
STEPS = ["get_input_files", "prepare_ligands", "prepare_protein", "dock"]


def _raw_post(url: str, *, length: int, body: bytes = b"", headers=None):
    """A POST to `/mcp` that declares *length* bytes and sends *body*; returns (status, body)."""
    parts = urlsplit(url)
    connection = http.client.HTTPConnection(parts.hostname, parts.port, timeout=60)
    try:
        connection.putrequest("POST", "/mcp", skip_host=True)
        connection.putheader("Host", "localhost")
        connection.putheader("Content-Type", "application/json")
        connection.putheader("Content-Length", str(length))
        for name, value in (headers or {}).items():
            connection.putheader(name, value)
        connection.endheaders()
        if body:
            connection.send(body)
        reply = connection.getresponse()
        return reply.status, reply.read()
    finally:
        connection.close()


@pytest.mark.parametrize("service", SERVICES)
def test_a_9_mib_post_without_the_secret_is_answered_413_unread(throwaway_stack, service):
    """EC3: the body is never sent; the service answers from the declared length alone."""
    status, _ = _raw_post(throwaway_stack.url(service), length=9 * MIB)

    assert status == 413, service


@pytest.mark.parametrize("service", SERVICES)
def test_a_body_under_the_limit_still_reaches_the_auth_check(throwaway_stack, service):
    """EC3's control: a 1 MiB body is read and answered by the envelope (401, no secret)."""
    body = json.dumps({"jsonrpc": "2.0", "id": "b17", "method": "tools/list",
                       "params": {"pad": "x" * MIB}}).encode()

    status, answer = _raw_post(throwaway_stack.url(service), length=len(body), body=body)

    assert status == 401, (service, answer[:500])
    assert json.loads(answer)["error"]["code"] == -32004


def _in_runner(stack, code: str):
    return stack.run("script-runner", "python", "-c", textwrap.dedent(code), timeout=1800)


def _listing(stack, folder: str) -> list:
    done = _in_runner(stack, f"""
        import json, os
        top = {f"{RUNNER_BASE}/{folder}"!r}
        print("LIST17 " + json.dumps(sorted(os.path.relpath(os.path.join(d, n), top)
                                            for d, ds, fs in os.walk(top) for n in ds + fs)))
    """)
    lines = [line for line in done.stdout.splitlines() if line.startswith("LIST17 ")]
    assert lines, done.stdout[-2000:] + done.stderr[-2000:]
    return json.loads(lines[-1][len("LIST17 "):])


@pytest.fixture
def two_jobs(throwaway_stack):
    """Job folders A (holding `in.sdf`) and B (holding `marker.txt`) on the stack's output volume."""
    tag = uuid.uuid4().hex[:8]
    a, b = f"job_s17a_{tag}", f"job_s17b_{tag}"
    done = _in_runner(throwaway_stack, f"""
        import os, shutil
        for folder in ({a!r}, {b!r}):
            os.makedirs(os.path.join({RUNNER_BASE!r}, folder), exist_ok=True)
            os.chmod(os.path.join({RUNNER_BASE!r}, folder), 0o777)
        shutil.copy("/workspace/tests/fixtures/benzene.sdf", os.path.join({RUNNER_BASE!r}, {a!r}, "in.sdf"))
        open(os.path.join({RUNNER_BASE!r}, {b!r}, "marker.txt"), "w").write("untouched")
    """)
    assert done.returncode == 0, done.stderr[-2000:]
    return a, b


def test_a_call_writing_into_another_job_folder_is_refused_and_leaves_it_untouched(throwaway_stack, two_jobs):
    """The real-data example, first half (EC1 over the wire, with the stack's secret)."""
    a, b = two_jobs
    before = _listing(throwaway_stack, b)

    reply = harness.stack_call(throwaway_stack, "ligand_preparer", "prepare_ligands", {
        "ligand_paths": [f"{SERVICE_BASE}/{a}/in.sdf"], "output_dir": f"{SERVICE_BASE}/{b}/prepared"})

    assert reply.get("error", {}).get("code") == -32602, reply
    assert names_argument(reply["error"]["message"], "output_dir"), reply
    assert _listing(throwaway_stack, b) == before == ["marker.txt"]


def test_the_same_call_inside_its_own_job_folder_runs(throwaway_stack, two_jobs):
    """The control: inputs and `output_dir` in one Job folder are not refused."""
    a, _ = two_jobs

    reply = harness.stack_call(throwaway_stack, "ligand_preparer", "prepare_ligands", {
        "ligand_paths": [f"{SERVICE_BASE}/{a}/in.sdf"], "output_dir": f"{SERVICE_BASE}/{a}/prepared"})

    assert "error" not in reply, reply
    assert reply["result"]["successful"] == 1, reply


def test_a_real_workflow_with_a_ligand_folder_of_8_files_runs(throwaway_stack):
    """The real-data example, second half (EC6's default roots: the folder is under the output base).

    Both local inputs lie under the output base, the orchestrator's default allowed root: the ligand
    folder of 8 files, and a copy of the receptor beside it (outside the folder, which holds ligands only).
    """
    tag = uuid.uuid4().hex[:8]
    job, folder, receptor = f"job_s17_{tag}", f"ligs_s17_{tag}", f"rec_s17_{tag}.pdb"
    done = _in_runner(throwaway_stack, f"""
        import json, os, shutil
        from pathlib import Path
        from common.config import load_tool_service_settings
        from common.mcp_client import HttpToolServices
        from tests import harness

        base = Path({RUNNER_BASE!r})
        folder = base / {folder!r}
        folder.mkdir()
        for i in range(8):
            shutil.copy("/workspace/tests/fixtures/benzene.sdf", folder / f"lig{{i}}.sdf")
        receptor = base / {receptor!r}
        shutil.copy("/workspace/tests/fixtures/mini_protein.pdb", receptor)
        settings = load_tool_service_settings()
        tools = HttpToolServices(settings.urls, settings.secret)
        results = harness.orchestrator(base, tools).execute_workflow({{
            "services": {STEPS!r},
            "parameters": {{
                "protein_file": str(receptor),
                "ligand_folder": str(folder),
                "center": [6.0, 12.0, 18.0], "box_size": [24.0, 24.0, 24.0],
                "cpu": 2, "population": 20, "exhaustiveness": 1, "num_modes": 3,
            }},
        }}, job_id={job!r})
        dock = results["results"].get("dock", {{}})
        print("RESULT17 " + json.dumps({{"status": results["status"], "errors": results["errors"],
                                         "docked": dock.get("successful")}}))
    """)

    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT17 ")]
    assert lines, done.stdout[-4000:] + done.stderr[-4000:]
    summary = json.loads(lines[-1][len("RESULT17 "):])
    assert summary["status"] == "completed", summary
    assert summary["docked"] == 8, summary
