"""A logging stand-in for `docker` and a runner for the repository's shell and PowerShell scripts
with only that stand-in on `PATH` (the host tier refuses a real `docker` process).

Not a test module: `harness.stub_docker` and `harness.run_build_script` wire it.

The stub logs one JSON object per invocation, `{"argv": [...], "cwd": "..."}`, appended in one
`write` behind a lock file so concurrent invocations (PowerShell's `Start-Job`) neither interleave
nor overwrite each other, and exits 1 when an argument (`\\` read as `/`) contains one of
`fail_on`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Sequence

REPO = Path(__file__).resolve().parents[1]

_LOGGER = """\
import json, os, sys, time
LOG = {log!r}
FAIL_ON = {fail_on!r}
argv = sys.argv[1:]
line = json.dumps({{"argv": argv, "cwd": os.getcwd()}}) + "\\n"

# One writer at a time: Windows turns an O_APPEND write into a seek and a write, so without this
# two concurrent invocations can take the same offset and one line overwrites the other. After the
# deadline the line is written anyway, so a stale lock cannot fail the script under test.
lock = None
deadline = time.time() + 60
while time.time() < deadline:
    try:
        lock = os.open(LOG + ".lock", os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        break
    except OSError:  # held, or (on Windows) held and being deleted right now
        time.sleep(0.005)
try:
    fd = os.open(LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, line.encode("utf-8"))
    finally:
        os.close(fd)
finally:
    if lock is not None:
        os.close(lock)
        os.unlink(LOG + ".lock")
sys.exit(1 if any(f in a.replace("\\\\", "/") for a in argv for f in FAIL_ON) else 0)
"""

#: Commands the build scripts and launchers use, linked into a tools folder on POSIX hosts.
_SHELL_COMMANDS = ("date", "dirname", "basename", "cat", "head", "tail", "sed", "awk", "grep", "mkdir",
                   "rm", "cp", "mv", "chmod", "env", "printf", "echo", "sleep", "tr", "sort", "uniq",
                   "wc", "mktemp", "uname", "id", "ls", "true", "false", "python3")


def write_stub(bin_dir: Path, fail_on: Sequence[str] = ()) -> Path:
    """Write the stub into *bin_dir* (`docker` for bash, `docker.cmd` for PowerShell and cmd);
    return the log file's path (created on the first call)."""
    bin_dir = Path(bin_dir)
    bin_dir.mkdir(parents=True, exist_ok=True)
    log = bin_dir.parent / f"{bin_dir.name}-docker-log.jsonl"
    logger = bin_dir / "docker_stub_logger.py"
    logger.write_text(_LOGGER.format(log=str(log), fail_on=list(fail_on)), encoding="utf-8")
    python = Path(sys.executable).as_posix()
    script = bin_dir / "docker"
    script.write_text(f'#!/bin/sh\nexec "{python}" "{logger.as_posix()}" "$@"\n', encoding="utf-8", newline="\n")
    script.chmod(0o755)
    (bin_dir / "docker.cmd").write_text(
        f'@"{sys.executable}" "{logger}" %*\r\n@exit /b %errorlevel%\r\n', encoding="utf-8", newline="")
    return log


def read_log(log: Path) -> List[dict]:
    path = Path(log)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _git_bash() -> str:
    """Git for Windows' bash (never WSL's `System32\\bash.exe`); plain `bash` elsewhere."""
    if os.name != "nt":
        found = shutil.which("bash")
        if not found:
            raise FileNotFoundError("bash")
        return found
    git = shutil.which("git")
    for folder in (Path(git).parents if git else ()):
        for candidate in (folder / "bin" / "bash.exe", folder / "usr" / "bin" / "bash.exe"):
            if candidate.is_file():
                return str(candidate)
    found = shutil.which("bash")
    if found and "system32" not in found.lower():
        return found
    raise FileNotFoundError("Git for Windows' bash.exe")


def _powershell() -> List[str]:
    if os.name == "nt":
        exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        return [str(exe), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
    found = shutil.which("pwsh")
    if not found:
        raise FileNotFoundError("pwsh")
    return [found, "-NoProfile", "-File"]


def _tools_dir(stub_dir: Path) -> List[str]:
    """Folders the shell needs for its own commands, none of them holding a real `docker`."""
    if os.name == "nt":
        system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
        git_usr = Path(_git_bash()).parents[1] / "usr" / "bin"
        # tools/mutate.sh reads the mutation plan with python3 before it starts a container.
        folders = [str(git_usr), str(Path(sys.executable).parent), str(system),
                   str(system / "WindowsPowerShell" / "v1.0")]
        return [f for f in folders if not (Path(f) / "docker.exe").exists() and not (Path(f) / "docker").exists()]
    tools = Path(stub_dir).parent / f"{Path(stub_dir).name}-tools"
    tools.mkdir(exist_ok=True)
    for name in _SHELL_COMMANDS:
        found = shutil.which(name)
        link = tools / name
        if found and not link.exists():
            link.symlink_to(found)
    return [str(tools)]


def run_script(script: str, args: Sequence[str], stub_dir: Path, timeout: float = 300,
               cwd: Path = REPO) -> subprocess.CompletedProcess:
    """Run *script* from *cwd* (default the repository root) with `PATH` = the stub, then the
    shell's own tools."""
    path = Path(script) if Path(script).is_absolute() else REPO / script
    if path.suffix.lower() == ".ps1":
        argv = [*_powershell(), str(path), *args]
    else:
        argv = [_git_bash(), path.as_posix(), *args]
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join([str(stub_dir), *_tools_dir(Path(stub_dir))])
    env["MSYS_NO_PATHCONV"] = "1"
    return subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, check=False)


# --- the installer in a container (docker tier) ---------------------------------------------------

#: docker:29.10.2-cli, by its multi-arch index digest (resolved 2026-12-17), plus Python 3.
INSTALLER_IMAGE = "dockingtest-installer-cli:29.10.2"
_INSTALLER_DOCKERFILE = (
    "FROM docker:29.10.2-cli@sha256:cc8dfc3346c62e18fef4a763004e6a4a09edbe23c2796b5a531bc416fea27439\n"
    "RUN apk add --no-cache python3 && adduser -D installer\n"
)
#: As root: a root-owned mode-0600 dummy socket; then, as `installer` (not in the docker group),
#: the installer copied out of the read-only repository, under `timeout 50`.
_INSTALLER_RUN = (
    "set -e; rm -f /var/run/docker.sock; touch /var/run/docker.sock; chmod 600 /var/run/docker.sock; "
    "mkdir -p /home/installer/clone && cp -r /repo/installer /home/installer/clone/ && "
    "printf 'services: {}\\n' > /home/installer/clone/docker-compose.yml && "
    "chown -R installer /home/installer/clone; "
    "exec su -s /bin/sh installer -c 'cd /home/installer/clone && "
    "exec timeout 50 python3 installer/install.py --compose-file /home/installer/clone/docker-compose.yml \"$@\"' -- \"$@\""
)


def run_installer_in_container(argv: Sequence[str] = ()) -> subprocess.CompletedProcess:
    """`installer/install.py` as a non-root user in a throwaway container with the docker CLI and
    a root-owned dummy socket (never the host's), `timeout 50`; the exit is returned."""
    build = subprocess.run(["docker", "build", "-q", "-t", INSTALLER_IMAGE, "-"], input=_INSTALLER_DOCKERFILE,
                           capture_output=True, text=True, timeout=600, check=False)
    if build.returncode != 0:
        return build
    env = {**os.environ, "MSYS_NO_PATHCONV": "1"}
    return subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "-v", f"{REPO}:/repo:ro", "--entrypoint", "sh",
         INSTALLER_IMAGE, "-c", _INSTALLER_RUN, "sh", *argv],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, check=False, env=env)
