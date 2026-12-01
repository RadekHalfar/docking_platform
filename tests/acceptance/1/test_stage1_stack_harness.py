"""Stage 1 acceptance: the throwaway-stack harness (EC4).

The hermetic checks drive `ThrowawayStack` through its `runner` seam. The `docker`-tier checks
bring real stacks up and down; they never stop, recreate or send work to any other compose
project, and compare every other running container's id and start time before and after.
Images come from DOCKING_IMAGE_TAG (default `latest`; use `stage1` once the stage's images exist).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request
import uuid

import pytest
from stage1_support import (
    REPO,
    docker,
    force_cleanup,
    is_docker_program,
    load_tool,
    make_inner_project,
    names_own_project,
    output_of,
    project_label,
    project_leftovers,
    run_inner,
    running_containers_started_at,
)

pytestmark = pytest.mark.acceptance

TAG = os.environ.get("DOCKING_IMAGE_TAG", "latest")
OWNER_PORTS = {8001, 8002, 8003, 8004}
URL_ENV = {
    "rcsb-downloader": "MCP_RCSB_DOWNLOADER_URL",
    "ligand-preparer": "MCP_LIGAND_PREPARER_URL",
    "protein-preparer": "MCP_PROTEIN_PREPARER_URL",
    "moldina-runner": "MCP_MOLDINA_RUNNER_URL",
}


@pytest.fixture(scope="module")
def harness():
    return load_tool("stack_harness")


class FakeRunner:
    """Records every argv; answers every command with success and empty output."""

    def __init__(self):
        self.calls: list[list[str]] = []

    def __call__(self, argv, *args, **kwargs):
        argv = [str(a) for a in argv]
        self.calls.append(argv)
        empty = b"" if not (kwargs.get("text") or kwargs.get("universal_newlines") or kwargs.get("encoding")) else ""
        return subprocess.CompletedProcess(argv, 0, stdout=empty, stderr=empty)


def _new_project() -> str:
    return f"dockingtest-{uuid.uuid4().hex[:8]}"


# ---------------------------------------------------------------------------
# Hermetic: naming, the down command, the command log
# ---------------------------------------------------------------------------

def test_tool_services_are_the_four_tool_services(harness):
    assert tuple(harness.TOOL_SERVICES) == (
        "rcsb-downloader", "ligand-preparer", "protein-preparer", "moldina-runner",
    )


def test_default_project_name_is_dockingtest_and_eight_hex_and_unique(harness):
    """EC4: the harness works under its own project name, never a caller's stack."""
    a = harness.ThrowawayStack(runner=FakeRunner())
    b = harness.ThrowawayStack(runner=FakeRunner())
    assert re.fullmatch(r"dockingtest-[0-9a-f]{8}", a.project)
    assert re.fullmatch(r"dockingtest-[0-9a-f]{8}", b.project)
    assert a.project != b.project


def test_a_caller_name_with_the_prefix_is_kept(harness):
    assert harness.ThrowawayStack(project="dockingtest-mine", runner=FakeRunner()).project == "dockingtest-mine"


@pytest.mark.parametrize("name", ["docking_platform", "mcp", "dockingtest", "test-dockingtest-1", ""])
def test_a_project_name_without_the_prefix_is_refused(harness, name):
    """EC4 negative: the harness cannot be pointed at the owner's (or any other) project."""
    with pytest.raises(ValueError):
        harness.ThrowawayStack(project=name, runner=FakeRunner())


def test_down_removes_the_project_with_its_volumes_and_names_only_its_own_project(harness):
    """EC4: down is `docker compose -p <project> down -v --remove-orphans`; every command it
    ran names the stack's own project and is in `.commands`."""
    fake = FakeRunner()
    stack = harness.ThrowawayStack(project="dockingtest-0000abcd", runner=fake)
    stack.down()
    assert fake.calls, "down() ran no command"
    assert [list(map(str, c)) for c in stack.commands] == fake.calls
    for argv in fake.calls:
        assert is_docker_program(argv), argv
        assert names_own_project(argv, "dockingtest-0000abcd"), argv
    assert any(
        "compose" in argv and "down" in argv and "-v" in argv and "--remove-orphans" in argv
        for argv in fake.calls
    ), fake.calls


# ---------------------------------------------------------------------------
# docker tier: a real stack up, health, refusal of an occupied project, down
# ---------------------------------------------------------------------------

class RecordingRunner:
    def __init__(self):
        self.calls: list[list[str]] = []

    def __call__(self, argv, *args, **kwargs):
        self.calls.append([str(a) for a in argv])
        check = kwargs.pop("check", False)
        return subprocess.run(argv, *args, check=check, **kwargs)


def _project_container_ids(project: str) -> list[str]:
    return sorted(docker("ps", "-aq", "--no-trunc", "--filter", project_label(project)).stdout.split())


def _owner_output_entries() -> set[str]:
    out = REPO / "orchestrator_output"
    return {p.name for p in out.iterdir()} if out.exists() else set()


@pytest.mark.docker
def test_throwaway_stack_lifecycle_leaves_other_containers_and_output_untouched(harness):
    """EC4: up under its own project with its own output volume, all four services healthy and
    reachable on their own ports, an occupied project refused, down leaves nothing; every docker
    command named the project; every other running container keeps its id and start time."""
    before = running_containers_started_at()
    output_before = _owner_output_entries()
    runner = RecordingRunner()
    stack = harness.ThrowawayStack(tag=TAG, runner=runner)
    project = stack.project
    try:
        stack.up()
        ids_up = _project_container_ids(project)
        assert len(ids_up) >= len(harness.TOOL_SERVICES)

        for service in harness.TOOL_SERVICES:
            assert stack.health(service), f"{service} not healthy"
            url = stack.url(service)
            m = re.fullmatch(r"http://127\.0\.0\.1:(\d+)", url)
            assert m, url
            assert int(m.group(1)) not in OWNER_PORTS, f"{service} took an owner port: {url}"
            with urllib.request.urlopen(url + "/health", timeout=10) as resp:
                assert resp.status == 200

        # Its own output volume: no bind mount of the repo's orchestrator_output.
        for cid in ids_up:
            mounts = json.loads(docker("inspect", "--format", "{{json .Mounts}}", cid).stdout)
            for mount in mounts:
                if mount.get("Destination", "").endswith("orchestrator_output"):
                    assert mount.get("Type") == "volume", mount
        assert project_leftovers(project)["volumes"], "the project has no volume of its own"

        # An occupied project is refused and left running.
        second = harness.ThrowawayStack(project=project, tag=TAG, runner=RecordingRunner())
        with pytest.raises(RuntimeError):
            second.up()
        assert _project_container_ids(project) == ids_up
        for argv in second.commands:
            assert names_own_project(argv, project), argv

        stack.down()
        assert project_leftovers(project) == {"containers": [], "networks": [], "volumes": []}

        assert runner.calls, "the harness ran no command through its runner"
        assert [list(map(str, c)) for c in stack.commands] == runner.calls
        for argv in runner.calls:
            assert is_docker_program(argv), argv
            assert names_own_project(argv, project), argv

        after = running_containers_started_at()
        for cid, started in before.items():
            assert after.get(cid) == started, f"container {cid[:12]} was restarted or removed"
        assert _owner_output_entries() == output_before
    finally:
        force_cleanup(project)


@pytest.mark.docker
def test_context_manager_tears_down_when_the_body_raises(harness):
    """EC4: entering the context starts the stack; leaving it by an exception runs down()."""
    project = _new_project()

    class Boom(Exception):
        pass

    try:
        with (
            pytest.raises(Boom),
            harness.ThrowawayStack(project=project, tag=TAG, services=("rcsb-downloader",)) as stack,
        ):
            assert _project_container_ids(project), "entering the context did not start the stack"
            assert stack.health("rcsb-downloader")
            raise Boom()
        assert project_leftovers(project) == {"containers": [], "networks": [], "volumes": []}
    finally:
        force_cleanup(project)


FAILING_INNER = """
import json
import os
from pathlib import Path

import pytest

URL_ENV = %r

@pytest.mark.docker
def test_fails_inside_a_throwaway_stack(throwaway_stack):
    Path(os.environ["STAGE1_PROBE_OUT"]).write_text(json.dumps({
        "project": throwaway_stack.project,
        "urls": {k: os.environ.get(k) for k in URL_ENV.values()},
        "own_urls": {s: throwaway_stack.url(s) for s in URL_ENV},
    }), encoding="utf-8")
    assert False, "deliberate failure: the fixture must still tear the stack down"
"""


@pytest.mark.docker
def test_fixture_tears_the_stack_down_after_a_failing_test(tmp_path):
    """EC4: a deliberately failing inner session using `throwaway_stack` leaves no container,
    network or volume of its project; the fixture exported the MCP_*_URL set to its stack."""
    out_file = tmp_path / "probe.json"
    inner = make_inner_project(tmp_path, {"test_probe.py": FAILING_INNER % (URL_ENV,)})
    before = running_containers_started_at()
    proc = run_inner(
        tmp_path, inner, "test_probe.py", "-m", "docker",
        env={"STAGE1_PROBE_OUT": str(out_file), "DOCKING_IMAGE_TAG": TAG},
        timeout=1800,
    )
    out = output_of(proc)
    assert out_file.exists(), f"the inner test never got a stack:\n{out}"
    probe = json.loads(out_file.read_text(encoding="utf-8"))
    project = probe["project"]
    try:
        assert proc.returncode == 1, f"expected exactly one failed test:\n{out}"
        assert "deliberate failure" in out
        assert re.fullmatch(r"dockingtest-[0-9a-f]{8}", project)
        assert project_leftovers(project) == {"containers": [], "networks": [], "volumes": []}
        for service, var in URL_ENV.items():
            assert probe["urls"][var] == probe["own_urls"][service]
            assert probe["urls"][var].startswith("http://127.0.0.1:")
        after = running_containers_started_at()
        for cid, started in before.items():
            assert after.get(cid) == started, f"container {cid[:12]} was restarted or removed"
    finally:
        force_cleanup(project)


@pytest.mark.docker
def test_cli_up_health_down_round_trip():
    """EC4 / real-data example: the CLI prints the project, health exits 0 only when every
    service is healthy, and down leaves no container, network or volume behind."""
    project = _new_project()
    cli = [sys.executable, str(REPO / "tools" / "stack_harness.py")]
    try:
        up = subprocess.run([*cli, "up", "--project", project, "--tag", TAG, "--service", "rcsb-downloader"],
                            check=False, capture_output=True, text=True, timeout=900, cwd=REPO)
        assert up.returncode == 0, output_of(up)
        assert project in up.stdout

        health = subprocess.run([*cli, "health", "--project", project],
                                check=False, capture_output=True, text=True, timeout=300, cwd=REPO)
        assert health.returncode == 0, output_of(health)

        down = subprocess.run([*cli, "down", "--project", project],
                              check=False, capture_output=True, text=True, timeout=600, cwd=REPO)
        assert down.returncode == 0, output_of(down)
        assert project_leftovers(project) == {"containers": [], "networks": [], "volumes": []}

        gone = subprocess.run([*cli, "health", "--project", project],
                              check=False, capture_output=True, text=True, timeout=300, cwd=REPO)
        assert gone.returncode != 0, "health reported a removed stack as healthy"
    finally:
        force_cleanup(project)
