"""Stage 1 acceptance: the split base, per-image hashed locks and image sizes (EC5).

Hermetic checks read the lock files, Dockerfiles and compose file. The `docker`-tier checks
inspect the images tagged `stage1` (built beforehand with `./docker_build.sh --tag stage1`);
they only run `docker image inspect` and short-lived `docker run --rm` containers.
"""

from __future__ import annotations

import json
import re

import pytest
import yaml
from stage1_support import (
    CHEMISTRY,
    REPO,
    docker,
    lock_logical_lines,
    lock_pins,
    normalise,
)

pytestmark = pytest.mark.acceptance

IMAGE_TAG = "stage1"
LOCKS = ("base", "ligand-preparer", "protein-preparer", "ui", "dev")

# image -> lock files whose union must cover its `pip freeze`
IMAGES = {
    "mcp-docking-base": ("base",),
    "mcp-rcsb-downloader": ("base",),
    "mcp-moldina-runner": ("base",),
    "mcp-ligand-preparer": ("base", "ligand-preparer"),
    "mcp-protein-preparer": ("base", "protein-preparer"),
    "mcp-docking-ui": ("base", "ui"),
}

# Recorded `latest` sizes in bytes (stage file, EC5): these images may not grow.
SIZE_CEILINGS = {
    "mcp-rcsb-downloader": 1_989_096_923,
    "mcp-moldina-runner": 2_007_084_130,
    "mcp-docking-ui": 2_198_038_204,
}
NO_CHEMISTRY_IMAGES = tuple(SIZE_CEILINGS)

SERVICE_DOCKERFILES = (
    "docker/rcsb_downloader.Dockerfile",
    "docker/ligand_preparer.Dockerfile",
    "docker/protein_preparer.Dockerfile",
    "docker/moldina_runner.Dockerfile",
    "Dockerfile.ui",
)
ALL_DOCKERFILES = ("docker/base.Dockerfile",) + SERVICE_DOCKERFILES


# ---------------------------------------------------------------------------
# Hermetic: lock files
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", LOCKS)
def test_every_lock_entry_is_pinned_exactly_with_a_sha256_hash(name):
    """EC5: each requirements/<name>.txt exists beside its .in, and every entry is
    `name==version` with at least one --hash=sha256."""
    assert (REPO / "requirements" / f"{name}.in").is_file()
    pins = lock_pins(REPO / "requirements" / f"{name}.txt")
    assert pins, f"{name}.txt is empty"


@pytest.mark.parametrize("name", ["base", "ui"])
def test_no_chemistry_package_in_the_base_or_ui_locks(name):
    """EC5: the chemistry stack reaches only the two preparer images."""
    pins = lock_pins(REPO / "requirements" / f"{name}.txt")
    assert not (set(pins) & CHEMISTRY), sorted(set(pins) & CHEMISTRY)


def test_preparer_locks_carry_the_chemistry_stack_and_the_ph_additions():
    """EC5 / design: pdb2pqr 3.8.0 and PROPKA 3.5.1 for protein-preparer, Dimorphite-DL 2.1.0
    for ligand-preparer; both keep rdkit, meeko and gemmi."""
    protein = lock_pins(REPO / "requirements" / "protein-preparer.txt")
    ligand = lock_pins(REPO / "requirements" / "ligand-preparer.txt")
    assert protein.get("pdb2pqr") == "3.8.0"
    assert protein.get("propka") == "3.5.1"
    assert ligand.get("dimorphite-dl") == "2.1.0"
    for pins in (protein, ligand):
        for package in ("rdkit", "meeko", "gemmi"):
            assert package in pins, package
    assert "dimorphite-dl" not in protein and "pdb2pqr" not in ligand


def test_root_requirements_is_the_host_entry_point_over_base_and_dev():
    """EC5: CI's `pip install --require-hashes -r requirements.txt` resolves only hashed locks."""
    lines = lock_logical_lines(REPO / "requirements.txt")
    assert lines
    for line in lines:
        assert re.fullmatch(r"-r\s+requirements/[\w.-]+\.txt", line), line
    included = {re.sub(r"^-r\s+", "", line) for line in lines}
    assert {"requirements/base.txt", "requirements/dev.txt"} <= included


# ---------------------------------------------------------------------------
# Hermetic: Dockerfiles and compose
# ---------------------------------------------------------------------------

def _instructions(path):
    """Dockerfile instructions with line continuations joined."""
    text = (REPO / path).read_text(encoding="utf-8")
    text = re.sub(r"\\\r?\n", " ", text)
    return [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]


@pytest.mark.parametrize("path", SERVICE_DOCKERFILES)
def test_service_dockerfiles_build_from_the_tagged_split_base(path):
    """EC5: `ARG BASE_TAG=latest` and `FROM mcp-docking-base:${BASE_TAG}`."""
    lines = _instructions(path)
    froms = [i for i, line in enumerate(lines) if line.upper().startswith("FROM ")]
    args = [i for i, line in enumerate(lines) if re.fullmatch(r"ARG\s+BASE_TAG=latest", line)]
    assert args and froms and args[0] < froms[0], lines[:5]
    assert re.fullmatch(r"FROM\s+mcp-docking-base:\$\{?BASE_TAG\}?(\s+AS\s+\S+)?", lines[froms[0]], re.IGNORECASE)


@pytest.mark.parametrize("path", ALL_DOCKERFILES)
def test_every_pip_install_in_a_dockerfile_requires_hashes(path):
    """EC5: every package an image installs comes from a hashed lock (`--require-hashes -r
    requirements/<lock>.txt`); no unpinned `pip install` remains."""
    installs = [line for line in _instructions(path) if re.search(r"\bpip3?\s+install\b", line)]
    for line in installs:
        for command in re.split(r"&&|;", line):
            if re.search(r"\bpip3?\s+install\b", command):
                assert "--require-hashes" in command, f"{path}: {command.strip()}"
                assert re.search(r"-r\s+\S*requirements/[\w.-]+\.txt", command), f"{path}: {command.strip()}"


def test_base_dockerfile_installs_only_the_base_lock():
    text = " ".join(_instructions("docker/base.Dockerfile"))
    assert "requirements/base.txt" in text
    for other in ("ligand-preparer.txt", "protein-preparer.txt", "ui.txt", "dev.txt"):
        assert other not in text, other


@pytest.mark.parametrize(
    "service, image",
    [
        ("rcsb-downloader", "mcp-rcsb-downloader"),
        ("ligand-preparer", "mcp-ligand-preparer"),
        ("protein-preparer", "mcp-protein-preparer"),
        ("moldina-runner", "mcp-moldina-runner"),
        ("ui", "mcp-docking-ui"),
    ],
)
def test_compose_images_take_the_tag_variable_defaulting_to_latest(service, image):
    """EC5 / design: the owner's plain `docker compose up` still uses `latest`."""
    compose = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))
    assert compose["services"][service]["image"] == f"{image}:${{DOCKING_IMAGE_TAG:-latest}}"


# ---------------------------------------------------------------------------
# docker tier: the stage1 images
# ---------------------------------------------------------------------------

def _inspect(image: str, fmt: str) -> str:
    return docker("image", "inspect", "--format", fmt, f"{image}:{IMAGE_TAG}").stdout.strip()


def _freeze(image: str) -> dict[str, str]:
    out = docker("run", "--rm", f"{image}:{IMAGE_TAG}", "python", "-m", "pip", "freeze", timeout=300).stdout
    pins = {}
    for line in out.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        assert "==" in line and " @ " not in line, f"{image}: not a pinned install: {line}"
        name, version = line.split("==", 1)
        pins[normalise(name)] = version
    return pins


@pytest.mark.docker
@pytest.mark.parametrize("image", [i for i in IMAGES if i != "mcp-docking-base"])
def test_every_image_is_built_on_the_stage1_split_base(image):
    """EC5: each image's layers start with mcp-docking-base:stage1's layers."""
    base_layers = _inspect("mcp-docking-base", "{{json .RootFS.Layers}}")
    layers = _inspect(image, "{{json .RootFS.Layers}}")
    base, own = json.loads(base_layers), json.loads(layers)
    assert own[: len(base)] == base


@pytest.mark.docker
@pytest.mark.parametrize("image", list(SIZE_CEILINGS))
def test_non_chemistry_images_are_no_larger_than_the_recorded_latest(image):
    """EC5: rcsb-downloader, moldina-runner and the UI image do not grow."""
    size = int(_inspect(image, "{{.Size}}"))
    assert size <= SIZE_CEILINGS[image], f"{image}:{IMAGE_TAG} is {size} bytes > {SIZE_CEILINGS[image]}"


@pytest.mark.docker
@pytest.mark.parametrize("image", list(IMAGES))
def test_pip_freeze_is_a_subset_of_base_plus_the_image_lock(image):
    """EC5: nothing is installed in an image that its lock files do not pin, at that version."""
    allowed: dict[str, str] = {}
    for lock in IMAGES[image]:
        allowed.update(lock_pins(REPO / "requirements" / f"{lock}.txt"))
    frozen = _freeze(image)
    stray = {n: v for n, v in frozen.items() if allowed.get(n) != v}
    assert not stray, f"{image}: installed but not pinned by {IMAGES[image]}: {stray}"


@pytest.mark.docker
@pytest.mark.parametrize("image", NO_CHEMISTRY_IMAGES)
def test_no_chemistry_package_is_installed_in_the_three_lean_images(image):
    frozen = _freeze(image)
    assert not (set(frozen) & CHEMISTRY), sorted(set(frozen) & CHEMISTRY)


@pytest.mark.docker
@pytest.mark.parametrize(
    "image, modules",
    [
        ("mcp-protein-preparer", "pdb2pqr, propka, rdkit, meeko, gemmi"),
        ("mcp-ligand-preparer", "dimorphite_dl, rdkit, meeko, gemmi"),
    ],
)
def test_ph_additions_import_in_their_preparer_image(image, modules):
    """EC5: pdb2pqr and PROPKA import in protein-preparer, Dimorphite-DL in ligand-preparer,
    and both keep the chemistry stack they have today."""
    proc = docker("run", "--rm", f"{image}:{IMAGE_TAG}", "python", "-c", f"import {modules}",
                  timeout=300, check=False)
    assert proc.returncode == 0, proc.stdout + proc.stderr
