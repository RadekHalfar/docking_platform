"""Stage 3 acceptance — the image budget (EC12 / CF-5).

Docker tier, run from the host after `./docker_build.sh --tag <tag>`:

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/3 -m docker -p no:cacheprovider

The baseline is the `stage2` tag of the same images (override with `DOCKING_BASELINE_TAG`).
"""

from __future__ import annotations

import os
import subprocess

import pytest
from stage3_support import (
    LIGAND_PREPARER_BASELINE_BYTES,
    LIGAND_PREPARER_CEILING_BYTES,
    MUST_NOT_GROW,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.docker]

TAG = os.environ.get("DOCKING_IMAGE_TAG", "latest")
BASELINE_TAG = os.environ.get("DOCKING_BASELINE_TAG", "stage2")


def docker(*args: str, timeout: float = 600) -> str:
    proc = subprocess.run(
        ["docker", *args], check=False, capture_output=True, text=True, timeout=timeout
    )
    assert proc.returncode == 0, f"docker {' '.join(args)} failed:\n{proc.stdout}{proc.stderr}"
    return proc.stdout


def image_size(image: str) -> int:
    return int(docker("image", "inspect", image, "--format", "{{.Size}}").strip())


def pip_freeze(image: str) -> dict:
    out = docker("run", "--rm", "--entrypoint", "python", image, "-m", "pip", "freeze")
    pins = {}
    for line in out.splitlines():
        if "==" in line and not line.startswith("#"):
            name, _, version = line.strip().partition("==")
            pins[name.strip().lower().replace("_", "-")] = version.strip()
    return pins


def test_the_ligand_preparer_stays_under_its_stated_ceiling():
    """EC12: "`mcp-ligand-preparer` is no larger than **1 958 000 000** bytes (`:stage2`
    measures 1 946 135 390, so the allowance is ~11.9 MB of code and nothing else)"."""
    size = image_size(f"mcp-ligand-preparer:{TAG}")

    assert size <= LIGAND_PREPARER_CEILING_BYTES, (
        f"mcp-ligand-preparer is {size} bytes, over the stated ceiling "
        f"{LIGAND_PREPARER_CEILING_BYTES} (baseline {LIGAND_PREPARER_BASELINE_BYTES})"
    )


def test_the_ligand_preparer_adds_no_dependency():
    """EC12: "its `pip freeze` is unchanged against `:stage2`" — this stage adds no
    dependency, because Stage 1 already pinned dimorphite-dl."""
    before = pip_freeze(f"mcp-ligand-preparer:{BASELINE_TAG}")
    after = pip_freeze(f"mcp-ligand-preparer:{TAG}")

    assert set(after) - set(before) == set(), sorted(set(after) - set(before))
    assert {name: after[name] for name in before if after.get(name) != before[name]} == {}


@pytest.mark.parametrize("image", sorted(MUST_NOT_GROW))
def test_the_four_other_images_do_not_grow_at_all(image):
    """EC12/CF-5: "`mcp-protein-preparer` (1 948 145 103), `mcp-rcsb-downloader`
    (1 484 442 951), `mcp-moldina-runner` (1 503 442 361) and `mcp-docking-ui`
    (1 759 000 231) do not grow at all; growth of any of those four fails this criterion"."""
    before = MUST_NOT_GROW[image]
    after = image_size(f"{image}:{TAG}")

    assert after <= before, f"{image} grew by {after - before} bytes ({before} -> {after})"
