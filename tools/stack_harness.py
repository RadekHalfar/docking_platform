"""Throwaway stack: a compose project of its own, for tests that need real tool services.

Never the owner's stack: every docker command carries `-p dockingtest-<id>`; the override
docker/compose.harness.yml drops the fixed container names, publishes ephemeral 127.0.0.1 ports
and gives the project its own named volumes (removed by `down`). The harness never builds, so it
never retags an image another stack uses; images come from DOCKING_IMAGE_TAG (default latest).

Library:
    with ThrowawayStack(tag="stage1") as stack:      # up() on enter, down() on exit
        stack.url("moldina-runner")                  # http://127.0.0.1:<published port>
        stack.health("moldina-runner")               # True when /health answers inside it

CLI:
    python3 tools/stack_harness.py up [--project NAME] [--tag TAG] [--service S ...]
    python3 tools/stack_harness.py health --project NAME    # exit 0 only if all are healthy
    python3 tools/stack_harness.py down --project NAME
"""

from __future__ import annotations

import argparse
import os
import secrets
import subprocess
import sys
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PREFIX = "dockingtest-"
TOOL_SERVICES = ("rcsb-downloader", "ligand-preparer", "protein-preparer", "moldina-runner")
PORTS = {
    "rcsb-downloader": 8001,
    "ligand-preparer": 8002,
    "protein-preparer": 8003,
    "moldina-runner": 8004,
    "ui": 3000,
}
COMPOSE_FILES = ("docker-compose.yml", "docker/compose.harness.yml")
URL_ENV = {
    "rcsb-downloader": "MCP_RCSB_DOWNLOADER_URL",
    "ligand-preparer": "MCP_LIGAND_PREPARER_URL",
    "protein-preparer": "MCP_PROTEIN_PREPARER_URL",
    "moldina-runner": "MCP_MOLDINA_RUNNER_URL",
}
UP_TIMEOUT_S = 900


class ThrowawayStack:
    def __init__(
        self,
        project: str | None = None,
        tag: str = "latest",
        services: Sequence[str] = TOOL_SERVICES,
        runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    ) -> None:
        if project is None:
            project = PREFIX + uuid.uuid4().hex[:8]
        if not project.startswith(PREFIX) or len(project) == len(PREFIX):
            raise ValueError(f"a throwaway project name starts with {PREFIX!r}: {project!r}")
        unknown = [s for s in services if s not in PORTS]
        if unknown:
            raise ValueError(f"unknown services {unknown}; known: {sorted(PORTS)}")
        self.project = project
        self.tag = tag
        self.services = tuple(services)
        self.commands: list[list[str]] = []
        self._runner = runner
        # This stack's own MCP_SHARED_SECRET: compose passes it to the services and to every
        # `run` container, so no throwaway stack shares the owner's secret or another's.
        self.secret = secrets.token_hex(32)

    def __repr__(self) -> str:
        return f"ThrowawayStack(project={self.project!r}, tag={self.tag!r})"

    # -- commands ---------------------------------------------------------------
    def _compose(self, *args: str, check: bool = False, timeout: float = 300) -> subprocess.CompletedProcess:
        argv = ["docker", "compose", "-p", self.project]
        for file in COMPOSE_FILES:
            argv += ["-f", str(REPO / file)]
        argv += list(args)
        self.commands.append(argv)
        env = {**os.environ, "DOCKING_IMAGE_TAG": self.tag, "MCP_SHARED_SECRET": self.secret}
        # UTF-8 whatever the host's code page: containers print UTF-8 (Windows would read it as ANSI).
        result = self._runner(argv, cwd=str(REPO), env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
        if check and result.returncode != 0:
            raise RuntimeError(f"`{' '.join(args)}` failed for {self.project}: {result.stderr or result.stdout}")
        return result

    def up(self) -> ThrowawayStack:
        existing = self._compose("ps", "-aq").stdout.split()
        if existing:
            raise RuntimeError(f"compose project {self.project} already has containers; refusing to reuse it")
        try:
            self._compose("up", "-d", "--no-build", "--wait", *self.services, check=True, timeout=UP_TIMEOUT_S)
        except BaseException:
            self._down_keeping_the_first_error()
            raise
        return self

    def down(self) -> None:
        """Remove the project's containers, network and volumes; raises when compose fails, so a
        stack that could not be removed is never left behind without a word."""
        self._compose("down", "-v", "--remove-orphans", check=True, timeout=600)

    def _down_keeping_the_first_error(self) -> None:
        """`down` while another exception is already propagating: a failed teardown is printed,
        naming the project, so it cannot replace the error that caused it."""
        try:
            self.down()
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            print(f"warning: could not remove throwaway stack {self.project}: {exc}", file=sys.stderr)

    def running_services(self) -> list[str]:
        return self._compose("ps", "--services", "--status", "running").stdout.split()

    def project_services(self) -> list[str]:
        """Every service this project has a container for, whatever its state."""
        return self._compose("ps", "-a", "--services").stdout.split()

    def health(self, service: str) -> bool:
        probe = f"http://localhost:{PORTS[service]}/health"
        return self._compose("exec", "-T", service, "curl", "-sf", probe).returncode == 0

    def run(self, service: str, *argv: str, env: dict[str, str] | None = None,
            volumes: Sequence[str] = (), timeout: float = 3600) -> subprocess.CompletedProcess:
        """A one-off container of `service` in this project (e.g. script-runner, which shares
        the stack's volumes and reaches the services by name).

        `volumes` are extra `-v` mounts for this container only, in docker's
        `source:target[:ro]` form. The redocking tier (tests/validation) mounts a host folder
        this way so the report the container writes outlives `down -v`.
        """
        extra = [arg for key, value in (env or {}).items() for arg in ("-e", f"{key}={value}")]
        for mount in volumes:
            extra += ["-v", str(mount)]
        return self._compose("run", "--rm", "--no-deps", "-T", *extra, service, *argv, timeout=timeout)

    def url(self, service: str) -> str:
        out = self._compose("port", service, str(PORTS[service]), check=True).stdout.strip()
        port = out.rsplit(":", 1)[-1]
        return f"http://127.0.0.1:{port}"

    def __enter__(self) -> ThrowawayStack:
        return self.up()

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is None:
            self.down()
        else:
            self._down_keeping_the_first_error()


def owner_containers(runner: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> dict[str, str]:
    """{container name: "<id> <started at>"} for every `mcp-*` container on this engine: the
    owner's stack, which a throwaway project must leave exactly as it found it.

    Docker's name filter matches anywhere in the name, so the prefix is applied here.
    """
    listed = runner(["docker", "ps", "-a", "--filter", "name=mcp-", "--format", "{{.Names}}"],
                    capture_output=True, text=True, timeout=120)
    names = [name for name in listed.stdout.split() if name.startswith("mcp-")]
    if not names:
        return {}
    inspected = runner(["docker", "inspect", "--format", "{{.Name}} {{.Id}} {{.State.StartedAt}}", *names],
                       capture_output=True, text=True, timeout=120)
    found = {}
    for line in inspected.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3:
            found[parts[0].lstrip("/")] = f"{parts[1]} {parts[2]}"
    return found


def tree_mtimes(root: str | os.PathLike, *relative: str) -> dict[str, int]:
    """{path relative to *root*: mtime_ns} for each folder in *relative* and everything under it."""
    root = Path(root)
    found: dict[str, int] = {}
    for rel in relative:
        top = root / rel
        if not top.exists():
            continue
        found[rel] = top.stat().st_mtime_ns
        for base, dirs, files in os.walk(top):
            dirs[:] = [name for name in dirs if name != "__pycache__"]
            for name in dirs + files:
                path = Path(base) / name
                try:
                    found[path.relative_to(root).as_posix()] = path.stat().st_mtime_ns
                except OSError:
                    continue
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    up = sub.add_parser("up")
    up.add_argument("--project")
    up.add_argument("--tag", default=os.environ.get("DOCKING_IMAGE_TAG", "latest"))
    up.add_argument("--service", action="append", dest="services")
    for name in ("health", "down"):
        sub.add_parser(name).add_argument("--project", required=True)
    args = parser.parse_args(argv)

    if args.command == "up":
        stack = ThrowawayStack(args.project, tag=args.tag, services=args.services or TOOL_SERVICES)
        stack.up()
        print(stack.project)
        return 0
    stack = ThrowawayStack(args.project)
    if args.command == "down":
        try:
            stack.down()
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            print(f"{stack.project}: {exc}", file=sys.stderr)
            return 1
        return 0
    # Judged against every service the project created, so one that has exited is reported
    # rather than left out of the list.
    created = [s for s in stack.project_services() if s in PORTS]
    running = set(stack.running_services())
    if not running.intersection(created):
        print(f"{stack.project}: no running services", file=sys.stderr)
        return 1
    healthy = True
    for service in created:
        if service not in running:
            print(f"{service}: UNHEALTHY (not running)")
            healthy = False
        elif stack.health(service):
            print(f"{service}: healthy")
        else:
            print(f"{service}: UNHEALTHY")
            healthy = False
    return 0 if healthy else 1


if __name__ == "__main__":
    sys.exit(main())
