"""Shared helpers and the stage's stated targets for the Stage 18 acceptance checks.

Not a test module. Every name and number below is quoted from `docs/stages/18/stage.md`
(exit criteria and the public interface), from an earlier stage's frozen acceptance checks
(the image-size ceilings), or hand-derived from the Dockerfiles as they stand at `98740ab`
(the minimum each image's inputs must include).

The build scripts are run with a stand-in `docker` first on `PATH` that records its argv and
exits 0 with no output, so `docker_build.sh --test`, `docker_build.ps1 -Test` and
`tools/mutate.sh --tag` are checked at their command line without Docker (host tier).
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[3]

#: The images the docker tier inspects: `DOCKING_IMAGE_TAG` (the stage tag, e.g. `s18`).
TAG = os.environ.get("DOCKING_IMAGE_TAG", "latest")
#: EC5's "before": the images built at the end of Stage 17 (`:s17`).
BASELINE_TAG = os.environ.get("DOCKING_BASELINE_TAG", "s17")

BASE_IMAGE = "mcp-docking-base"
#: EC4/EC5: "the five runtime images".
RUNTIME_IMAGES = (
    "mcp-rcsb-downloader",
    "mcp-ligand-preparer",
    "mcp-protein-preparer",
    "mcp-moldina-runner",
    "mcp-docking-ui",
)
#: EC4: "the base and the five runtime images".
ALL_IMAGES = (BASE_IMAGE, *RUNTIME_IMAGES)
#: Public interface: `mcp-<service>-test:<T>` for each image.
TEST_IMAGES = {image: f"{image}-test" for image in ALL_IMAGES}

#: EC4: tools that must not exist in a runtime image, and the one that must.
COMPILERS_AND_BUILD_TOOLS = ("gcc", "g++", "cc", "make", "cmake", "git")
REQUIRED_RUNTIME_TOOLS = ("curl",)

#: Scope: "pytest and its plugins (and coverage) move ... into a new hashed requirements/test.in".
TEST_PLUGINS = ("pytest", "pytest-mock", "pytest-cov", "pytest-asyncio")
#: The locks a runtime image installs (Stage 1's per-image locks).
RUNTIME_LOCKS = ("base", "ligand-preparer", "protein-preparer", "ui")

#: The image-size ceilings earlier stages set, in bytes (EC5: "still hold").
#: Stage 1 EC5 (`tests/acceptance/1/test_stage1_images_and_locks.py`, SIZE_CEILINGS),
#: Stage 2 EC8 (`PROTEIN_PREPARER_CEILING_BYTES`), Stage 3 EC12 (`LIGAND_PREPARER_CEILING_BYTES`).
EARLIER_CEILINGS = {
    "mcp-rcsb-downloader": 1_989_096_923,
    "mcp-moldina-runner": 2_007_084_130,
    "mcp-docking-ui": 2_198_038_204,
    "mcp-protein-preparer": 1_960_000_000,
    "mcp-ligand-preparer": 1_958_000_000,
}

# ---------------------------------------------------------------------------
# EC10 — what each image's inputs must at least include (hand-derived at 98740ab)
# ---------------------------------------------------------------------------

#: The Dockerfile chain of each image.
DOCKERFILE_CHAIN = {
    "mcp-docking-base": ("docker/base.Dockerfile",),
    "mcp-rcsb-downloader": ("docker/base.Dockerfile", "docker/rcsb_downloader.Dockerfile"),
    "mcp-ligand-preparer": ("docker/base.Dockerfile", "docker/ligand_preparer.Dockerfile"),
    "mcp-protein-preparer": ("docker/base.Dockerfile", "docker/protein_preparer.Dockerfile"),
    "mcp-moldina-runner": ("docker/base.Dockerfile", "docker/moldina_runner.Dockerfile"),
    "mcp-docking-ui": ("docker/base.Dockerfile", "Dockerfile.ui"),
}
#: The lock files each image installs.
LOCK_FILES = {
    "mcp-docking-base": ("requirements/base.txt",),
    "mcp-rcsb-downloader": ("requirements/base.txt",),
    "mcp-ligand-preparer": ("requirements/base.txt", "requirements/ligand-preparer.txt"),
    "mcp-protein-preparer": ("requirements/base.txt", "requirements/protein-preparer.txt"),
    "mcp-moldina-runner": ("requirements/base.txt",),
    "mcp-docking-ui": ("requirements/base.txt", "requirements/ui.txt"),
}
#: Repository code each image copies.
COPIED_CODE = {
    "mcp-docking-base": ("common",),
    "mcp-rcsb-downloader": ("common", "services/rcsb_downloader"),
    "mcp-ligand-preparer": ("common", "services/ligand_preparer"),
    "mcp-protein-preparer": ("common", "services/protein_preparer"),
    "mcp-moldina-runner": ("common", "services/moldina_runner", "Moldina/moldina"),
    "mcp-docking-ui": ("common",),
}
TEST_DOCKERFILE = "docker/test.Dockerfile"
TEST_LOCK = "requirements/test.txt"


def images_module():
    """`tests/harness/images.py`, imported when a check needs it (the builder adds it), so the
    hermetic checks of this folder still collect while it is missing."""
    from tests.harness import images

    return images


def relative(path) -> str:
    """*path* as a repository-relative POSIX string, without a trailing slash."""
    candidate = Path(path)
    if candidate.is_absolute():
        candidate = candidate.resolve().relative_to(REPO.resolve())
    return candidate.as_posix().rstrip("/")


def input_set(image: str) -> set[str]:
    return {relative(p) for p in images_module().image_inputs(image)}


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------


def read(relative_path: str) -> str:
    return (REPO / relative_path).read_text(encoding="utf-8")


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=REPO, check=False, capture_output=True, text=True, timeout=120
    )


def logical_lines(text: str) -> list[str]:
    """Non-comment lines with `\\` continuations joined (Dockerfiles, lock files, shell)."""
    text = re.sub(r"\\\r?\n", " ", text)
    lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            lines.append(line)
    return lines


_PIN = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)\s*==\s*(?P<version>[^\s;\\]+)")


def normalise(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def lock_entries(path: Path) -> dict[str, tuple[str, bool]]:
    """`{package: (version, has a sha256 hash)}` of a `requirements/*.txt` or `*.in` file."""
    entries = {}
    for line in logical_lines(path.read_text(encoding="utf-8")):
        if line.startswith("-"):
            continue
        match = _PIN.match(line)
        if match:
            entries[normalise(match.group("name"))] = (
                match.group("version"),
                "--hash=sha256:" in line,
            )
    return entries


def is_test_tooling(package: str) -> bool:
    """EC4's list: `pytest`, `pytest-*`, `coverage` or `mutmut`."""
    name = normalise(package)
    return name in ("pytest", "coverage", "mutmut") or name.startswith("pytest-")


def workflows() -> dict[str, dict]:
    """`{file name: parsed workflow}` for `.github/workflows/*.yml`."""
    found = {}
    for path in sorted((REPO / ".github" / "workflows").glob("*.y*ml")):
        found[path.name] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return found


def job_runs(job: dict) -> list[str]:
    return [str(step.get("run", "")) for step in job.get("steps", []) or []]


def pip_install_commands(text: str) -> list[str]:
    """Every `pip install ...` command in a shell script or a `run:` block."""
    commands = []
    for line in logical_lines(text):
        for command in re.split(r"&&|;|\|\|", line):
            if re.search(r"\bpip3?\s+install\b", command):
                commands.append(command.strip())
    return commands


def tracked_files(*paths: str) -> list[str]:
    listing = git("ls-files", "--", *paths)
    assert listing.returncode == 0, listing.stderr
    return listing.stdout.split()


def section(text: str, heading: str) -> str:
    """The body of the `## <heading>` section of a markdown file, up to the next `## `."""
    match = re.search(rf"^## {re.escape(heading)}\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return match.group(1) if match else ""


# ---------------------------------------------------------------------------
# A stand-in `docker` that records its argv (host tier)
# ---------------------------------------------------------------------------

END_OF_CALL = "--- end of call ---"


def fake_docker(directory: Path) -> tuple[dict[str, str], Path]:
    """An environment whose `PATH` starts with a stand-in `docker` (POSIX sh, and `docker.cmd`
    for PowerShell on Windows) that appends its arguments to a log and exits 0 printing
    nothing; returns `(env, log)`."""
    directory = Path(directory)
    bin_dir = directory / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    log = directory / "docker.log"
    log.write_text("", encoding="utf-8")

    script = bin_dir / "docker"
    script.write_text(
        "#!/bin/sh\n"
        'for a in "$@"; do printf \'%s\\n\' "$a" >> "$DOCKER_ARGV_LOG"; done\n'
        f'printf \'%s\\n\' "{END_OF_CALL}" >> "$DOCKER_ARGV_LOG"\n'
        "exit 0\n",
        encoding="utf-8",
        newline="\n",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    (bin_dir / "docker.cmd").write_text(
        "@echo off\r\n"
        'echo %* >> "%DOCKER_ARGV_LOG%"\r\n'
        f'echo {END_OF_CALL} >> "%DOCKER_ARGV_LOG%"\r\n'
        "exit /b 0\r\n",
        encoding="utf-8",
        newline="",
    )
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    env["DOCKER_ARGV_LOG"] = log.as_posix()
    env["MSYS_NO_PATHCONV"] = "1"
    return env, log


def recorded_calls(log: Path) -> list[list[str]]:
    """The stand-in's calls, each as its whitespace-separated tokens, quotes stripped and
    backslashes turned into slashes."""
    text = log.read_text(encoding="utf-8", errors="replace")
    calls = []
    for chunk in text.split(END_OF_CALL):
        tokens = [t.strip("\"'").replace("\\", "/") for t in chunk.split()]
        if tokens:
            calls.append(tokens)
    return calls


def bash() -> str:
    found = shutil.which("bash")
    assert found, "bash is needed to run the repository's shell scripts"
    return found


def powershell() -> str | None:
    return shutil.which("pwsh") or shutil.which("powershell")


def run_script(argv: list[str], env: dict[str, str], timeout: float = 300) -> subprocess.CompletedProcess:
    return subprocess.run(
        argv, cwd=REPO, env=env, check=False, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=timeout,
    )


def output_of(proc: subprocess.CompletedProcess) -> str:
    return (proc.stdout or "") + "\n" + (proc.stderr or "")


def build_calls_for(calls: list[list[str]], test_image: str, runtime_ref: str) -> list[int]:
    """Indexes of the calls that build *test_image* from `docker/test.Dockerfile` with
    `IMAGE=<runtime_ref>`."""
    found = []
    for index, tokens in enumerate(calls):
        if "build" not in tokens:
            continue
        names_file = any(t.endswith(TEST_DOCKERFILE) for t in tokens)
        names_tag = test_image in tokens or any(t.endswith(f"={test_image}") for t in tokens)
        names_base = any(t.endswith(f"IMAGE={runtime_ref}") for t in tokens)
        if names_file and names_tag and names_base:
            found.append(index)
    return found


def runtime_build_calls_for(calls: list[list[str]], runtime_ref: str) -> list[int]:
    """Indexes of the calls that build the runtime image *runtime_ref* (tagged `-t <ref>`)."""
    return [
        index
        for index, tokens in enumerate(calls)
        if "build" in tokens and runtime_ref in tokens and not any(t.endswith(TEST_DOCKERFILE) for t in tokens)
    ]
