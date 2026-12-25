"""Installer for the docking platform.

Run this from inside a clone of this repo (or pass --compose-file to point
at one explicitly). The platform's own images (rcsb-downloader, ligand-
preparer, protein-preparer, moldina-runner, ui) are built locally from the Dockerfiles here — they are not
published to any registry — so a git clone is required; there is no
zero-dependency standalone download. No LLM is installed: the GUI works
without one, and its Settings dialog explains how to add a cloud provider
or start the optional local Ollama (`docker compose --profile local-llm`).

Stdlib-only so it can be frozen into a single-file executable via PyInstaller
(see build.sh) without bundling any third-party dependencies.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import os
import platform
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Callable, List, Optional

HEALTH_URL = "http://localhost:3000/health"
DOCKER_LINUX_SCRIPT_URL = "https://get.docker.com"
#: Docker Desktop's download per system and CPU (`platform.machine()`, lower-cased).
_DOCKER_DESKTOP = {
    "windows": "https://desktop.docker.com/win/main/{arch}/Docker%20Desktop%20Installer.exe",
    "mac": "https://desktop.docker.com/mac/main/{arch}/Docker.dmg",
}
_ARCH = {"amd64": "amd64", "x86_64": "amd64", "arm64": "arm64", "aarch64": "arm64"}

DOCKER_GROUP_MESSAGE = (
    "Docker is installed, but your user may not use it. Add your user to the docker group:\n"
    "    sudo usermod -aG docker $USER\n"
    "then log out and back in (or run `newgrp docker`) and re-run the installer."
)
RESTART_SHELL_MESSAGE = (
    "Docker Desktop is installed, but `docker` is not on this shell's PATH yet. Restart your shell "
    "so docker is on PATH (close this terminal and open a new one), then re-run the installer."
)


class Host:
    """Everything outside this process that the installer touches.

    One object, so that a test can answer all of it at once (`tests/installer_fakes.py`) and so
    this file has a single place where the real world is reached: processes, downloads, the clock,
    the machine it runs on, the environment and temporary folders. Every other function here takes
    a host and reaches nothing itself.
    """

    # -- processes ---------------------------------------------------------------------------
    def run(self, args, **kwargs):
        return subprocess.run(args, **kwargs)

    def popen(self, args, **kwargs):
        return subprocess.Popen(args, **kwargs)

    def which(self, name):
        return shutil.which(name)

    # -- downloads ---------------------------------------------------------------------------
    def urlopen(self, url, **kwargs):
        return urllib.request.urlopen(url, **kwargs)

    def urlretrieve(self, url, filename):
        return urllib.request.urlretrieve(url, filename)

    # -- clock -------------------------------------------------------------------------------
    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def time(self) -> float:
        return time.time()

    # -- the machine -------------------------------------------------------------------------
    def system(self) -> str:
        return platform.system()

    def machine(self) -> str:
        return platform.machine()

    def release(self) -> str:
        """The kernel release, which is where a WSL distribution says what it is."""
        return platform.release()

    def getenv(self, name: str, default: str = "") -> str:
        return os.environ.get(name, default)

    def make_temp_dir(self, prefix: str) -> Path:
        """A fresh folder only this user can open."""
        return Path(tempfile.mkdtemp(prefix=prefix))

    # -- the desktop -------------------------------------------------------------------------
    def open_browser(self, url: str) -> None:
        webbrowser.open(url)


_REAL_HOST = Host()
#: The host the functions here use when they are given none. A test world registers itself
#: (`tests/installer_fakes.World`), so the frozen checks that call `main([...])` with no host
#: still reach the world rather than this machine; `tests/conftest.py` puts it back afterwards.
_CURRENT_HOST: List[Host] = []


def use_host(host: Optional[Host]) -> None:
    """Make *host* the one the installer uses when it is given none; None restores the real one."""
    _CURRENT_HOST.clear()
    if host is not None:
        _CURRENT_HOST.append(host)


def current_host() -> Host:
    return _CURRENT_HOST[0] if _CURRENT_HOST else _REAL_HOST


class InstallStepError(RuntimeError):
    """Installing Docker failed at *step* (what the installer was doing) for *reason*."""

    def __init__(self, step: str, reason: str) -> None:
        super().__init__(f"{step}: {reason}")
        self.step = step
        self.reason = reason


def detect_os(host: Optional[Host] = None) -> str:
    """Return 'windows', 'mac', or 'linux'."""
    system = (host or current_host()).system().lower()
    if system == "windows":
        return "windows"
    if system == "darwin":
        return "mac"
    return "linux"


#: What a WSL kernel release carries, whichever distribution it is.
WSL_RELEASE_MARK = "microsoft"

WSL_MESSAGE = (
    "This looks like a WSL distribution, and `docker` is not on its PATH. Do not install a second "
    "Docker engine here: install Docker Desktop on Windows and turn on its WSL integration for "
    "this distribution (Docker Desktop -> Settings -> Resources -> WSL integration), then re-run "
    "the installer."
)


def is_wsl(host: Optional[Host] = None) -> bool:
    """True inside a WSL distribution: its kernel release names Microsoft."""
    return WSL_RELEASE_MARK in (host or current_host()).release().lower()


def _docker_probe(question: str, *, run) -> Optional[subprocess.CompletedProcess]:
    """Ask the docker CLI *question* ("version" or "info"); None when it cannot be started.

    The only place the CLI is called: "is it installed", "is the daemon up" and "may this user
    use it" were three overlapping probes, which disagreed about what counted as installed.
    """
    probes = {"version": ["docker", "--version"], "info": ["docker", "info"]}
    try:
        return run(probes[question], capture_output=True, text=True, check=False)
    except (FileNotFoundError, OSError):
        return None


def is_docker_installed(*, host: Optional[Host] = None) -> bool:
    """True if the `docker` CLI is on PATH and runs."""
    result = _docker_probe("version", run=(host or current_host()).run)
    return result is not None and result.returncode == 0


def _desktop_docker_root(host: Optional[Host] = None) -> Path:
    """Where Docker Desktop installs itself on Windows (the one place that path is built)."""
    program_files = (host or current_host()).getenv("ProgramFiles", "C:/Program Files")
    return Path(program_files) / "Docker" / "Docker"


def _desktop_docker_exe(host: Optional[Host] = None) -> Path:
    """Where Docker Desktop's installer puts its CLI on Windows."""
    return _desktop_docker_root(host) / "resources" / "bin" / "docker.exe"


def docker_problem(
    os_name: str,
    *,
    run: Optional[Callable[..., subprocess.CompletedProcess]] = None,
    which: Optional[Callable[[str], Optional[str]]] = None,
) -> Optional[str]:
    """What stops this user from using an installed Docker, as the message to print, or None.

    None also covers what the installer handles itself: no Docker at all (it installs it) and a
    daemon that is down (it starts it and waits). Two conditions are reported at once instead:
    on Linux, a socket that refuses the user (not in the docker group); on Windows, Docker
    Desktop installed but `docker` not on this shell's PATH (the shell predates the install).
    *run* and *which* default to the current host's."""
    host = current_host()
    run = run or host.run
    which = which or host.which
    if which("docker") is None:
        if os_name == "windows" and _desktop_docker_exe().is_file():
            return RESTART_SHELL_MESSAGE
        return None
    if os_name != "linux":
        return None
    result = _docker_probe("info", run=run)
    if result is None:
        return None
    if result.returncode != 0 and "permission denied" in (result.stderr or "").lower():
        return DOCKER_GROUP_MESSAGE
    return None


def is_docker_running(*, host: Optional[Host] = None) -> bool:
    """True if the Docker daemon is reachable."""
    result = _docker_probe("info", run=(host or current_host()).run)
    return result is not None and result.returncode == 0


def _download_and_verify(
    url: str, dest: Path, *, min_size: int = 1024, expect_shebang: bool = False,
    host: Optional[Host] = None,
) -> None:
    """Download url to dest and sanity-check it before it's ever executed.

    This can't pin a hash: Docker's own installers (get.docker.com, Docker
    Desktop) are versioned and change whenever Docker ships an update, so
    there's no stable checksum to verify against without the pin breaking
    future installs. What this does instead:
    - refuses anything but HTTPS (urllib validates the TLS cert by default)
    - confirms the download actually produced a plausible installer, not an
      empty file or an HTML error page from a captive portal/proxy
    - for shell scripts, checks for a `#!` shebang before running it as one
    - prints the SHA-256 of exactly what's about to run, so there's an
      audit trail in the installer's own output even though nothing here
      blocks execution on it
    """
    if not url.startswith("https://"):
        raise ValueError(f"Refusing to download over a non-HTTPS URL: {url}")

    (host or current_host()).urlretrieve(url, dest)

    size = dest.stat().st_size
    if size < min_size:
        raise RuntimeError(
            f"Downloaded file from {url} is only {size} bytes — looks corrupted "
            "or intercepted (e.g. a captive portal/proxy error page). Refusing to run it."
        )

    content = dest.read_bytes()
    if expect_shebang and not content.startswith(b"#!"):
        raise RuntimeError(
            f"Downloaded file from {url} doesn't start with a shebang — doesn't "
            "look like the expected shell script. Refusing to run it."
        )

    checksum = hashlib.sha256(content).hexdigest()
    print(f"  Downloaded {url}")
    print(f"  -> {dest} ({size:,} bytes, sha256={checksum})")


def docker_download_url(os_name: str, machine: str) -> str:
    """The Docker installer to download on *os_name* with CPU *machine* (`platform.machine()`):
    Docker Desktop for the CPU on Windows and macOS, the convenience script on Linux. A CPU with
    no Docker Desktop build raises `InstallStepError`."""
    if os_name not in _DOCKER_DESKTOP:
        return DOCKER_LINUX_SCRIPT_URL
    arch = _ARCH.get(machine.lower())
    if arch is None:
        raise InstallStepError("choose the Docker download",
                               f"no Docker Desktop build for the CPU {machine!r} on {os_name}")
    return _DOCKER_DESKTOP[os_name].format(arch=arch)


def _fetch(url: str, dest: Path, *, min_size: int = 1024, expect_shebang: bool = False,
           host: Optional[Host] = None) -> None:
    """`_download_and_verify`, its failures as `InstallStepError` naming the download or the check."""
    try:
        _download_and_verify(url, dest, min_size=min_size, expect_shebang=expect_shebang, host=host)
    except (ValueError, RuntimeError) as exc:
        raise InstallStepError("check the Docker download", str(exc)) from exc
    except (OSError, http.client.HTTPException) as exc:  # URLError is an OSError; IncompleteRead is not
        reason = getattr(exc, "reason", exc)
        raise InstallStepError("download the Docker installer", f"could not download {url}: {reason}") from exc


def _run_step(step: str, argv: List[str], *, host: Optional[Host] = None) -> None:
    """Run *argv* as *step*; a failure is an `InstallStepError` naming the step."""
    try:
        (host or current_host()).run(argv, check=True)
    except subprocess.CalledProcessError as exc:
        raise InstallStepError(step, f"{Path(argv[0]).name} exited with status {exc.returncode}") from exc
    except OSError as exc:
        raise InstallStepError(step, f"could not start {Path(argv[0]).name}: {exc.strerror or exc}") from exc


def install_docker(os_name: str, *, host: Optional[Host] = None) -> None:
    """Download and run the Docker Desktop / Engine installer for os_name.

    Windows/Mac use Docker Desktop's own installer (may prompt for admin
    rights). Linux uses Docker's official convenience script, which needs
    root — the user will be prompted for their sudo password in the terminal.

    Each download goes into a fresh folder only this user can open (`mkdtemp`, mode 0700 on
    POSIX), and the file run is the one that passed the check, so nothing another local user
    leaves in the shared temp folder is ever run. The download is deleted afterwards; its empty
    folder stays. Any failure raises `InstallStepError` naming the step.
    """
    host = host or current_host()
    url = docker_download_url(os_name, host.machine())
    try:
        folder = host.make_temp_dir("docking-docker-")
    except OSError as exc:
        raise InstallStepError("make a private download folder",
                               f"could not create a temporary folder: {exc.strerror or exc}") from exc
    try:
        if os_name == "windows":
            installer_path = folder / "DockerDesktopInstaller.exe"
            _fetch(url, installer_path, min_size=1_000_000, host=host)
            _run_step("run the Docker Desktop installer",
                      [str(installer_path), "install", "--quiet", "--accept-license"], host=host)
        elif os_name == "mac":
            dmg_path = folder / "Docker.dmg"
            _fetch(url, dmg_path, min_size=1_000_000, host=host)
            mount_point = "/Volumes/Docker"
            _run_step("open the Docker Desktop disk image",
                      ["hdiutil", "attach", str(dmg_path), "-mountpoint", mount_point], host=host)
            try:
                _run_step("copy Docker.app to /Applications",
                          ["cp", "-R", f"{mount_point}/Docker.app", "/Applications/"], host=host)
            finally:
                # Best effort: a volume left mounted is harmless, and the copy step's own result
                # is what the user needs to see.
                try:
                    host.run(["hdiutil", "detach", mount_point], check=False)
                except OSError:
                    pass
        else:
            script_path = folder / "get-docker.sh"
            _fetch(url, script_path, min_size=1024, expect_shebang=True, host=host)
            _run_step("run the Docker install script", ["sh", str(script_path)], host=host)
    finally:
        # Best effort: a download left in the private folder harms nothing, and a failed delete
        # (a file still locked on Windows) must not replace the step's own result.
        for download in folder.iterdir():
            try:
                download.unlink(missing_ok=True)
            except OSError:
                pass


def start_docker_daemon(os_name: str, *, host: Optional[Host] = None) -> None:
    """Launch the Docker Desktop app so its daemon starts (Windows/Mac only).

    Linux manages the Docker daemon via systemd, which should already be
    running as a service — nothing to launch here.
    """
    host = host or current_host()
    if os_name == "windows":
        docker_desktop = _desktop_docker_root(host) / "Docker Desktop.exe"
        if docker_desktop.exists():
            host.popen([str(docker_desktop)])
    elif os_name == "mac":
        host.popen(["open", "-a", "Docker"])


def build_images(compose_file: str, *, host: Optional[Host] = None) -> None:
    """Build the platform's own images from the Dockerfiles alongside
    compose_file (requires a git clone — there's nothing to pull them from).

    Every service image starts ``FROM mcp-docking-base:<tag>``, which no compose service builds,
    so the base is built first, with the tag compose uses (``DOCKING_IMAGE_TAG``, else latest)."""
    # Resolve to an absolute path *before* splitting it into the -f argument
    # and cwd: passing a relative -f path together with a cwd derived from it
    # would make docker re-resolve that same ".." against the new cwd and
    # land two directories up instead of one.
    host = host or current_host()
    resolved = str(Path(compose_file).resolve())
    folder = str(Path(resolved).parent)
    # Compose takes the tag from the shell first, then from the .env beside the compose file.
    tag = host.getenv("DOCKING_IMAGE_TAG") or _env_file_value(Path(folder), "DOCKING_IMAGE_TAG") or "latest"
    host.run(
        ["docker", "build", "-f", str(Path(folder) / "docker" / "base.Dockerfile"),
         "-t", f"mcp-docking-base:{tag}", folder],
        check=True,
        cwd=folder,
    )
    host.run(
        ["docker", "compose", "-f", resolved, "build"],
        check=True,
        cwd=folder,
    )


def start_services(compose_file: str, *, host: Optional[Host] = None) -> None:
    # The platform's own services use the images built by build_images()
    # above; the optional Ollama (profile local-llm) isn't started here.
    # --remove-orphans: a service dropped from docker-compose.yml is stopped
    # too, instead of being left running next to the current stack.
    resolved = str(Path(compose_file).resolve())
    (host or current_host()).run(
        ["docker", "compose", "-f", resolved, "up", "-d", "--remove-orphans"],
        check=True,
        cwd=str(Path(resolved).parent),
    )


def wait_for_health(url: str, timeout: float = 120, poll_interval: float = 2.0, *,
                    host: Optional[Host] = None) -> bool:
    """Poll url until it returns HTTP 200, or timeout seconds elapse."""
    host = host or current_host()
    deadline = host.time() + timeout
    while host.time() < deadline:
        try:
            with host.urlopen(url, timeout=5) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, OSError):
            pass
        host.sleep(poll_interval)
    return False


def open_browser(url: str, *, host: Optional[Host] = None) -> None:
    (host or current_host()).open_browser(url)


#: Each launcher's name, line end and lines; `{compose}` is the compose file's name, which the
#: launcher finds in its own folder.
_LAUNCHER_CONTENT = {
    "windows": ("docking-platform.bat", "\r\n", [
        "@echo off",
        'cd /d "%~dp0"',
        'docker compose -f "{compose}" up -d --remove-orphans',
        'start "" http://localhost:3000',
    ]),
    "mac": ("docking-platform.command", "\n", [
        "#!/bin/bash",
        'cd "$(dirname "$0")"',
        'docker compose -f "{compose}" up -d --remove-orphans',
        "open http://localhost:3000",
    ]),
    "linux": ("docking-platform.sh", "\n", [
        "#!/bin/bash",
        'cd "$(dirname "$0")"',
        'docker compose -f "{compose}" up -d --remove-orphans',
        "xdg-open http://localhost:3000 2>/dev/null || true",
    ]),
}
#: Characters a double-quoted name cannot carry safely in a .bat or bash launcher.
_UNSAFE_IN_LAUNCHER = set('"$`%\r\n')


def write_launcher(os_name: str, target_dir: str = ".", compose_name: str = "docker-compose.yml") -> Path:
    """Write a one-click launcher for os_name into target_dir: it starts the stack from the compose
    file *compose_name* in the launcher's own folder. Written as bytes, so the Windows launcher has
    exactly CRLF line ends and the others LF. A name a launcher cannot quote raises ValueError."""
    if _UNSAFE_IN_LAUNCHER & set(compose_name):
        raise ValueError(f"a launcher cannot name the compose file {compose_name!r}")
    filename, line_end, lines = _LAUNCHER_CONTENT[os_name]
    path = Path(target_dir) / filename
    text = line_end.join(line.format(compose=compose_name) for line in lines) + line_end
    path.write_bytes(text.encode("utf-8"))
    if os_name in ("mac", "linux"):
        path.chmod(path.stat().st_mode | 0o111)
    return path


SECRET_VARIABLE = "MCP_SHARED_SECRET"


def ensure_env_secret(install_dir: Path) -> bool:
    """Give the install a shared secret: write a generated ``MCP_SHARED_SECRET`` (64 hex
    characters) into ``<install_dir>/.env`` when the file, the line or its value is missing, and
    change nothing when one is set. Other lines are kept as they are. True when one was written.

    A file this creates is readable by its owner only: it carries the secret and usually the LLM
    key, and on a shared host every local user can otherwise read it. A file that already exists
    keeps the mode its owner chose."""
    env_file = Path(install_dir) / ".env"
    existed = env_file.exists()
    text = env_file.read_text(encoding="utf-8") if existed else ""
    lines = text.splitlines()
    for line in lines:
        name, sep, value = line.partition("=")
        if sep and name.strip() == SECRET_VARIABLE and value.strip():
            return False
    entry = f"{SECRET_VARIABLE}={secrets.token_hex(32)}"
    kept = [line for line in lines if line.partition("=")[0].strip() != SECRET_VARIABLE]
    if not existed:
        # Created with the narrow mode rather than widened afterwards, so the secret is never
        # written into a world-readable file, even for an instant.
        env_file.touch(mode=0o600)
    env_file.write_text("\n".join([*kept, entry]) + "\n", encoding="utf-8")
    return True


def _env_file_value(install_dir: Path, name: str) -> str:
    """The value of *name* in ``<install_dir>/.env`` (surrounding quotes removed), or "" when the
    file or the line is missing."""
    env_file = Path(install_dir) / ".env"
    try:
        text = env_file.read_text(encoding="utf-8")
    except OSError:
        return ""
    value = ""
    for line in text.splitlines():
        key, sep, rest = line.partition("=")
        if sep and key.strip() == name:
            value = rest.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value


#: The services refuse a shared secret shorter than this (``common/config.py``); the installer is
#: stdlib-only, so the number is written here too.
MIN_SECRET_LENGTH = 32

WEAK_SECRET_MESSAGE = (
    f"MCP_SHARED_SECRET in .env is shorter than {MIN_SECRET_LENGTH} characters, so the services will "
    "refuse to start. Replace it, or delete the line and run the installer again to generate one."
)


def weak_env_secret(install_dir: Path) -> bool:
    """True when ``<install_dir>/.env`` sets ``MCP_SHARED_SECRET`` to a value the services refuse
    (quotes around nothing, or fewer than 32 characters). The installer never replaces a secret
    that is set (``ensure_env_secret``), so it says so instead."""
    if not (Path(install_dir) / ".env").exists():
        return False
    return len(_env_file_value(install_dir, SECRET_VARIABLE)) < MIN_SECRET_LENGTH


ENV_SHARED_MESSAGE = (
    ".env is readable by other users on this machine, and it holds the shared secret. "
    "Make it private: chmod 600 .env"
)


def env_file_readable_by_others(install_dir: Path, *, posix: bool = os.name == "posix") -> bool:
    """True when ``<install_dir>/.env`` has a group or world permission bit. An existing file keeps
    its owner's mode (``ensure_env_secret``), so the installer says so instead of changing it. Only
    POSIX mode bits are read; a missing file is not reported."""
    if not posix:
        return False
    try:
        mode = (Path(install_dir) / ".env").stat().st_mode
    except OSError:
        return False
    return bool(mode & 0o077)


SETTINGS_NAME = ".docking_platform_settings.json"


def move_settings_file(install_dir: Path) -> None:
    """Make ``<install_dir>/ui_settings/``, the GUI's settings folder (only the ``ui`` container
    mounts it), and move a settings file left in ``cache/`` into it, so no remembered LLM key
    stays where the tool services can read it. A file already in ``ui_settings/`` is never
    overwritten: both stay, and the old one is named for deletion. Says what it did; never prints
    the file's contents. The move keeps the file's mode."""
    install_dir = Path(install_dir)
    settings_dir = install_dir / "ui_settings"
    settings_dir.mkdir(exist_ok=True)
    old = install_dir / "cache" / SETTINGS_NAME
    if not old.is_file():
        return
    new = settings_dir / SETTINGS_NAME
    if new.exists():
        print(f"  {new} already exists, so {old} was left where it is. Delete {old}: "
              "it may hold a remembered API key.")
        return
    os.replace(old, new)
    print(f"  Moved {old} to {new} (the GUI's settings now live in ui_settings/).")


#: What `main` does, in order. `main` prints `[i/N] <step>` from this list and `--dry-run` says
#: it would do each one, so the two cannot drift apart.
STEPS = (
    "Checking Docker",
    "Checking Docker is running",
    "Building platform images (first run ~5 min)",
    "Starting services",
    "Waiting for UI to be ready",
)
#: What `main` does before the numbered steps, printed by `--dry-run` as well.
PREPARATIONS = (
    "write a generated MCP_SHARED_SECRET into .env if it has none",
    "move a settings file left in cache/ into ui_settings/",
)


def _step(number: int) -> None:
    print(f"[{number}/{len(STEPS)}] {STEPS[number - 1]}...")


def _print_dry_run() -> None:
    for preparation in PREPARATIONS:
        print(f"[DRY RUN] Would {preparation}...")
    for number, step in enumerate(STEPS, start=1):
        print(f"[DRY RUN] [{number}/{len(STEPS)}] Would: {step}...")
    print("[DRY RUN] Would open http://localhost:3000")


def main(argv: Optional[List[str]] = None, *, host: Optional[Host] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Docking platform installer — run from inside a clone of the repo."
    )
    parser.add_argument("--dry-run", action="store_true", help="Print steps without doing anything")
    parser.add_argument(
        "--compose-file",
        default="docker-compose.yml",
        help="Path to docker-compose.yml (defaults to the one in the current directory)",
    )
    args = parser.parse_args(argv)
    host = host or current_host()

    if args.dry_run:
        _print_dry_run()
        return 0

    compose_path = Path(args.compose_file).resolve()
    if not compose_path.exists():
        print(f"  {compose_path} not found.")
        print("  Run this from inside a clone of the docking-platform repo, "
              "or pass --compose-file path/to/docker-compose.yml.")
        return 1
    compose_file = str(compose_path)
    install_dir = compose_path.parent

    if ensure_env_secret(install_dir):
        print(f"  Wrote a new {SECRET_VARIABLE} into {install_dir / '.env'}.")
    if env_file_readable_by_others(install_dir):
        print(f"  Warning: {ENV_SHARED_MESSAGE}")
    if weak_env_secret(install_dir):
        print(f"  Warning: {WEAK_SECRET_MESSAGE}")
    move_settings_file(install_dir)

    os_name = detect_os(host)

    _step(1)
    problem = docker_problem(os_name, run=host.run, which=host.which)
    if problem is None and not is_docker_installed(host=host):
        if is_wsl(host):
            # A WSL distribution shares the Windows machine's engine through Docker Desktop.
            # Installing Docker Engine inside it leaves two engines and a daemon systemd does not
            # start, so the installer stops here instead.
            print("\n".join(f"  {line}" for line in WSL_MESSAGE.splitlines()))
            return 1
        print("  Docker not found. Installing...")
        try:
            install_docker(os_name, host=host)
        except InstallStepError as exc:
            print(f"  Installing Docker failed: {exc.step}: {exc.reason}")
            return 1
        problem = docker_problem(os_name, run=host.run, which=host.which)
    if problem is not None:
        print("\n".join(f"  {line}" for line in problem.splitlines()))
        return 1

    _step(2)
    if not is_docker_running(host=host):
        print("  Starting Docker...")
        start_docker_daemon(os_name, host=host)
        deadline = host.time() + 60
        while host.time() < deadline and not is_docker_running(host=host):
            host.sleep(2)
        if not is_docker_running(host=host):
            print("  Docker daemon did not start within 60s. Please start Docker manually and re-run.")
            return 1

    _step(3)
    try:
        build_images(compose_file, host=host)
    except (subprocess.CalledProcessError, OSError) as exc:
        print(f"  Building the images failed: {exc}")
        print("  Make sure you're running this from inside a full clone of the repo "
              "(the Dockerfiles must be present alongside docker-compose.yml).")
        return 1

    _step(4)
    try:
        start_services(compose_file, host=host)
    except (subprocess.CalledProcessError, OSError) as exc:
        print(f"  'docker compose up' failed: {exc}")
        print("  Run 'docker compose logs' (or check for a port/container-name "
              "conflict with an existing stack) to debug.")
        return 1

    _step(5)
    if wait_for_health(HEALTH_URL, host=host):
        open_browser("http://localhost:3000", host=host)
        try:
            write_launcher(os_name, target_dir=str(install_dir), compose_name=compose_path.name)
        except ValueError as exc:
            print(f"  No launcher written: {exc}.")
        print("Done! Platform is running at http://localhost:3000")
        return 0

    print("Timeout waiting for services. Run 'docker compose logs' to debug.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
