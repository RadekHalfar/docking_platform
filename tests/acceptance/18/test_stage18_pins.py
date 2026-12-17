"""Stage 18 acceptance — supply-chain pins (EC1 base images by digest, EC2 actions by SHA with
least privilege, EC3 PyInstaller from a hashed lock).

Host tier: reads the Dockerfiles, compose files, workflows and installer scripts.

    python3 -m pytest tests/acceptance/18 -p no:cacheprovider
"""

from __future__ import annotations

import re

import pytest
import yaml
from stage18_support import (
    REPO,
    TEST_DOCKERFILE,
    job_runs,
    lock_entries,
    logical_lines,
    pip_install_commands,
    read,
    tracked_files,
    workflows,
)

pytestmark = pytest.mark.acceptance

DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
ACTION_SHA = re.compile(r"@[0-9a-f]{40}$")


# ---------------------------------------------------------------------------
# EC1 — every literal FROM and compose's ollama image end in a digest
# ---------------------------------------------------------------------------


def _dockerfiles() -> list[str]:
    tracked = [
        path for path in tracked_files()
        if re.search(r"(^|/)(Dockerfile[^/]*|[^/]*\.Dockerfile)$", path)
    ]
    if (REPO / TEST_DOCKERFILE).exists() and TEST_DOCKERFILE not in tracked:
        tracked.append(TEST_DOCKERFILE)
    return sorted(tracked)


def _literal_from_images(path: str) -> list[str]:
    """The image of every `FROM` that names an image without a `${...}`/`$` argument, skipping
    `scratch` and references to an earlier build stage (`FROM <alias>`)."""
    aliases: set[str] = set()
    images = []
    for line in logical_lines(read(path)):
        match = re.match(r"FROM\s+(?P<rest>.+)$", line, re.IGNORECASE)
        if not match:
            continue
        words = [w for w in match.group("rest").split() if not w.startswith("--")]
        image = words[0]
        earlier_stage = image.lower() in aliases
        if len(words) >= 3 and words[1].upper() == "AS":
            aliases.add(words[2].lower())
        if "$" in image or image.lower() == "scratch" or earlier_stage:
            continue
        images.append(image)
    return images


def test_the_repository_has_the_dockerfiles_this_check_reads():
    """EC1's scope is real: the six image Dockerfiles and the test overlay are all read."""
    found = _dockerfiles()

    for expected in (
        "docker/base.Dockerfile",
        "docker/rcsb_downloader.Dockerfile",
        "docker/ligand_preparer.Dockerfile",
        "docker/protein_preparer.Dockerfile",
        "docker/moldina_runner.Dockerfile",
        "Dockerfile.ui",
        TEST_DOCKERFILE,
    ):
        assert expected in found, (expected, found)


def test_every_literal_from_ends_in_a_sha256_digest():
    """EC1: "Every `FROM` that names an image without a `${…}` argument ... ends in
    `@sha256:<64 hex>`"."""
    unpinned = {
        path: image
        for path in _dockerfiles()
        for image in _literal_from_images(path)
        if not DIGEST.search(image)
    }
    literal = [image for path in _dockerfiles() for image in _literal_from_images(path)]

    assert literal, "no literal FROM found; the base must build from a public image"
    assert not unpinned, f"FROM without a digest: {unpinned}"


def test_the_base_still_builds_from_python_3_12_slim_and_says_so():
    """Scope: the base's `FROM python:3.12-slim` is pinned by digest "with its tag in a comment"
    (or in the reference itself), so a reader can tell which tag the digest is."""
    text = read("docker/base.Dockerfile")
    images = _literal_from_images("docker/base.Dockerfile")

    assert any(image.startswith("python") for image in images), images
    assert "3.12-slim" in text, "the base no longer names its python:3.12-slim tag"


def _ollama_block(text: str) -> str:
    match = re.search(r"^  ollama:\s*$(.*?)(?=^  [A-Za-z0-9_-]+:\s*$|^\S|\Z)", text, re.M | re.S)
    assert match, "docker-compose.yml has no ollama service"
    return match.group(1)


def test_composes_ollama_image_ends_in_a_digest_with_its_tag_in_a_comment():
    """EC1: "... and compose's `ollama` image, ends in `@sha256:<64 hex>`"; Scope: with its tag
    in a comment."""
    compose = yaml.safe_load(read("docker-compose.yml"))
    image = compose["services"]["ollama"]["image"]

    assert image.startswith("ollama/ollama"), image
    assert DIGEST.search(image), f"ollama is not pinned by digest: {image}"
    block = _ollama_block(read("docker-compose.yml"))
    named_tag = re.search(r"ollama/ollama:[\w.-]+@sha256", image) or re.search(
        r"#.*ollama(/ollama)?:[\w.-]+", block
    )
    assert named_tag, "the ollama digest has no tag beside it (in the reference or a comment)"


# ---------------------------------------------------------------------------
# EC2 — actions pinned by SHA; contents: read; no job widens it
# ---------------------------------------------------------------------------


def _uses_lines() -> list[tuple[str, str, str]]:
    """`(workflow file, uses value, raw line)` for every `uses:` in every workflow."""
    found = []
    for path in sorted((REPO / ".github" / "workflows").glob("*.y*ml")):
        for raw in path.read_text(encoding="utf-8").splitlines():
            match = re.match(r"^\s*(-\s*)?uses:\s*(?P<value>[^\s#]+)", raw)
            if match:
                found.append((path.name, match.group("value").strip("\"'"), raw))
    return found


def test_every_action_is_pinned_by_a_40_hex_sha():
    """EC2: "Every `uses:` in `.github/workflows/*.yml` ends in `@<40 hex>`"."""
    uses = _uses_lines()
    unpinned = [(name, value) for name, value, _ in uses
                if not value.startswith("./") and not ACTION_SHA.search(value)]

    assert uses, "no `uses:` found in the workflows"
    assert not unpinned, f"actions not pinned by SHA: {unpinned}"


def test_every_pinned_action_names_its_version_in_a_comment():
    """Scope: "pinned by a 40-hex SHA (version in a comment)", so an update is reviewable."""
    bare = [(name, value) for name, value, raw in _uses_lines()
            if not value.startswith("./") and not re.search(r"#\s*\S*\d", raw)]

    assert not bare, f"`uses:` lines without a version comment: {bare}"


@pytest.mark.parametrize("name", sorted(workflows()))
def test_every_workflow_declares_top_level_contents_read(name):
    """EC2: "every workflow declares top-level `permissions: contents: read`"."""
    workflow = workflows()[name]

    assert workflow.get("permissions") == {"contents": "read"}, (name, workflow.get("permissions"))


def test_no_job_widens_the_permissions_to_a_write_scope():
    """EC2: "no job widens it beyond what it uses". No job of these workflows writes to the
    repository, its packages, its issues or its pull requests (they build, test, scan and
    upload an artifact, none of which needs a write scope), so a job-level `permissions:` may
    only name `read` or `none` scopes, never a `write` scope or `write-all`/`read-all`."""
    widened = {}
    for name, workflow in workflows().items():
        for job_id, job in (workflow.get("jobs") or {}).items():
            permissions = job.get("permissions")
            if permissions is None:
                continue
            if not isinstance(permissions, dict):
                widened[f"{name}:{job_id}"] = permissions
                continue
            bad = {scope: level for scope, level in permissions.items() if level not in ("read", "none")}
            if bad:
                widened[f"{name}:{job_id}"] = bad

    assert not widened, f"jobs widening the workflow's permissions: {widened}"


# ---------------------------------------------------------------------------
# EC3 — PyInstaller from a hashed lock
# ---------------------------------------------------------------------------


def test_pyinstaller_is_pinned_exactly_with_hashes_in_its_own_lock():
    """EC3 / public interface: `requirements/installer.in` pins PyInstaller `==`, and
    `requirements/installer.txt` locks the same version with sha256 hashes for every entry."""
    source = lock_entries(REPO / "requirements" / "installer.in")
    lock = lock_entries(REPO / "requirements" / "installer.txt")

    assert "pyinstaller" in source, sorted(source)
    assert "pyinstaller" in lock, sorted(lock)
    assert lock["pyinstaller"][0] == source["pyinstaller"][0]
    unhashed = [name for name, (_, hashed) in lock.items() if not hashed]
    assert not unhashed, f"entries without a hash in installer.txt: {unhashed}"


def _assert_installs_only_from_the_installer_lock(where: str, text: str) -> None:
    commands = pip_install_commands(text)
    assert commands, f"{where} installs nothing with pip"
    assert any("requirements/installer.txt" in command for command in commands), (where, commands)
    for command in commands:
        assert "--require-hashes" in command, f"{where}: {command}"
        assert re.search(r"-r\s+\S*requirements/[\w.-]+\.txt", command), f"{where}: {command}"
        bare = [w for w in command.split()[2:] if not w.startswith("-") and "requirements/" not in w
                and not re.fullmatch(r"(pip3?|install|python3?|-m)", w)]
        assert not bare, f"{where}: a package named outside the lock: {command}"


def test_the_installer_build_script_installs_pyinstaller_from_the_hashed_lock():
    """EC3: "PyInstaller is installed `==` with `--require-hashes` from
    `requirements/installer.txt` in ... `installer/build.sh`"."""
    _assert_installs_only_from_the_installer_lock("installer/build.sh", read("installer/build.sh"))


def test_the_installer_workflow_installs_pyinstaller_from_the_hashed_lock():
    """EC3: "... and `build-installer.yml`"."""
    workflow = workflows()["build-installer.yml"]
    runs = "\n".join(run for job in workflow["jobs"].values() for run in job_runs(job))

    _assert_installs_only_from_the_installer_lock("build-installer.yml", runs)
