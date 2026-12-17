"""Stage 2 acceptance — the image budget (EC8 / CF-5).

Docker tier, run from the host after `./docker_build.sh --tag <tag>`:

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/2 -m docker -p no:cacheprovider

The baseline is the `stage1` tag of the same images (override with `DOCKING_BASELINE_TAG`).
"""

from __future__ import annotations

import os
import subprocess

import pytest
from stage2_support import BASELINE_IMAGE_SIZES, MUST_NOT_GROW

pytestmark = [pytest.mark.acceptance, pytest.mark.docker]

TAG = os.environ.get("DOCKING_IMAGE_TAG", "latest")
BASELINE_TAG = os.environ.get("DOCKING_BASELINE_TAG", "stage1")

#: EC8: "`mcp-protein-preparer` is no larger than 1 960 000 000 bytes (`:stage1` measures
#: 1 948 202 734, so the allowance is ~11.8 MB of code and nothing else)".
PROTEIN_PREPARER_CEILING_BYTES = 1_960_000_000


def docker(*args: str, timeout: float = 600) -> str:
    proc = subprocess.run(
        ["docker", *args], check=False, capture_output=True, text=True, timeout=timeout
    )
    assert proc.returncode == 0, f"docker {' '.join(args)} failed:\n{proc.stdout}{proc.stderr}"
    return proc.stdout


def image_size(image: str) -> int:
    return int(docker("image", "inspect", image, "--format", "{{.Size}}").strip())


def pip_freeze(image: str) -> dict[str, str]:
    out = docker("run", "--rm", "--entrypoint", "python", image, "-m", "pip", "freeze")
    pins = {}
    for line in out.splitlines():
        if "==" in line and not line.startswith("#"):
            name, _, version = line.strip().partition("==")
            pins[name.strip().lower().replace("_", "-")] = version.strip()
    return pins


@pytest.mark.parametrize("image", MUST_NOT_GROW)
def test_the_three_non_chemistry_images_do_not_grow(image):
    """EC8/CF-5: "`rcsb-downloader`, `moldina-runner` and the UI image do not grow at all
    (sizes compared before and after; growth of those three fails this criterion)"."""
    before = BASELINE_IMAGE_SIZES[image]
    after = image_size(f"{image}:{TAG}")

    assert after <= before, f"{image} grew by {after - before} bytes ({before} -> {after})"


def test_the_protein_preparer_stays_under_its_stated_ceiling():
    """EC8: "`mcp-protein-preparer` is no larger than 1 960 000 000 bytes"."""
    size = image_size(f"mcp-protein-preparer:{TAG}")

    assert size <= PROTEIN_PREPARER_CEILING_BYTES, (
        f"mcp-protein-preparer is {size} bytes, over the stated ceiling "
        f"{PROTEIN_PREPARER_CEILING_BYTES} (baseline "
        f"{BASELINE_IMAGE_SIZES['mcp-protein-preparer']})"
    )


def test_the_protein_preparer_adds_no_dependency():
    """EC8/CF-5: "this stage adds no dependency" — no package is installed that Stage 1
    did not install, and every package present in both images keeps Stage 1's version.
    A removed package is allowed: later stages slim the runtime images (e.g. dropping
    test tooling), and removing a package adds no dependency."""
    before = pip_freeze(f"mcp-protein-preparer:{BASELINE_TAG}")
    after = pip_freeze(f"mcp-protein-preparer:{TAG}")

    assert set(after) - set(before) == set(), sorted(set(after) - set(before))
    changed = {
        name: (before[name], after[name])
        for name in set(before) & set(after)
        if after[name] != before[name]
    }
    assert changed == {}, changed
