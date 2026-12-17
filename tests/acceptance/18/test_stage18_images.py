"""Stage 18 acceptance — the built images (EC4, EC5, EC6, EC8 in the images) and the
throwaway-stack checks (EC4's healthchecks, EC7's `tools/mutate.sh` run).

Opt-in Docker tier, after `./docker_build.sh --tag <t>` and `./docker_build.sh --tag <t> --test`
(never the owner's stack: images are only inspected or run with `--rm --network none`, and the
healthchecks run in a throwaway `dockingtest-*` project):

    DOCKING_IMAGE_TAG=<t> python3 -m pytest tests/acceptance/18 -m docker -p no:cacheprovider

EC5 compares with the `:s17` images (`DOCKING_BASELINE_TAG` overrides the tag).
"""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest
from stage18_support import (
    ALL_IMAGES,
    BASE_IMAGE,
    BASELINE_TAG,
    COMPILERS_AND_BUILD_TOOLS,
    EARLIER_CEILINGS,
    REPO,
    REQUIRED_RUNTIME_TOOLS,
    RUNTIME_IMAGES,
    TAG,
    TEST_IMAGES,
    TEST_LOCK,
    images_module,
    is_test_tooling,
    lock_entries,
    normalise,
    output_of,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.docker]

TOOL_SERVICES = ("rcsb-downloader", "ligand-preparer", "protein-preparer", "moldina-runner")


def _packages(ref: str) -> dict[str, str]:
    return {normalise(name): version for name, version in images_module().installed_packages(ref).items()}


def _layers(ref: str) -> list[str]:
    done = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{json .RootFS.Layers}}", ref],
        check=False, capture_output=True, text=True, timeout=120,
    )
    assert done.returncode == 0, output_of(done)
    return json.loads(done.stdout)


# ---------------------------------------------------------------------------
# EC4 — no test tooling, no compilers, curl present
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("image", ALL_IMAGES)
def test_no_test_tooling_is_installed_in_the_image(image):
    """EC4: "`pip list` shows no `pytest`, `pytest-*`, `coverage` or `mutmut`"."""
    packages = _packages(f"{image}:{TAG}")

    assert packages, f"{image}:{TAG}: no installed package listed"
    tooling = sorted(name for name in packages if is_test_tooling(name))
    assert not tooling, f"{image}:{TAG} carries test tooling: {tooling}"


@pytest.mark.parametrize("image", ALL_IMAGES)
def test_no_compiler_or_build_tool_is_on_the_path_and_curl_is(image):
    """EC4: "`which gcc g++ cc make cmake git` finds nothing; `curl` exists"."""
    found = images_module().which(f"{image}:{TAG}", *COMPILERS_AND_BUILD_TOOLS, *REQUIRED_RUNTIME_TOOLS)

    present = {tool: found.get(tool) for tool in COMPILERS_AND_BUILD_TOOLS if found.get(tool)}
    assert not present, f"{image}:{TAG} still has {present}"
    for tool in REQUIRED_RUNTIME_TOOLS:
        assert found.get(tool), f"{image}:{TAG} has no {tool} (the healthchecks need it)"


# ---------------------------------------------------------------------------
# What each image runs still runs without the build layers (Scope: CF-5)
# ---------------------------------------------------------------------------

#: The imports each image's service needs, the native extensions included.
SERVICE_IMPORTS = {
    "mcp-rcsb-downloader": "import requests, flask, waitress, pydantic, yaml, common",
    "mcp-ligand-preparer": (
        "from rdkit import Chem; from rdkit.Chem import AllChem, Draw; "
        "import meeko, gemmi, dimorphite_dl; from openbabel import openbabel"
    ),
    "mcp-protein-preparer": (
        "from rdkit import Chem; from rdkit.Chem import AllChem, Draw; "
        "import meeko, gemmi, pdb2pqr, propka"
    ),
    "mcp-moldina-runner": "import flask, waitress, common",
    "mcp-docking-ui": "import nicegui, plotly, pandas, yaml",
}


@pytest.mark.parametrize("image", RUNTIME_IMAGES)
def test_the_libraries_the_service_runs_still_load(image):
    """Scope: the preparer images add the X libraries their wheels link; the other images keep
    what they run. Every native extension the service imports loads."""
    done = images_module().run_in_image(f"{image}:{TAG}", "python", "-c", SERVICE_IMPORTS[image])

    assert done.returncode == 0, output_of(done)


def test_the_moldina_binary_finds_every_library_it_links():
    """Scope: "moldina-runner's build-tool layer goes (the binary needs only libstdc++, libgcc_s,
    libm and libc)" — the binary still starts in the slimmed image."""
    done = images_module().run_in_image(f"mcp-moldina-runner:{TAG}", "/usr/local/bin/moldina", "--help")
    output = output_of(done)

    assert "error while loading shared libraries" not in output, output
    assert "Vina" in output or "moldina" in output.lower(), output[:500]


# ---------------------------------------------------------------------------
# EC5 — smaller than :s17, and the earlier ceilings hold
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("image", RUNTIME_IMAGES)
def test_each_runtime_image_is_smaller_than_at_s17(image):
    """EC5: "Each runtime image is smaller than its `:s17` size"."""
    images = images_module()
    before = images.image_size(f"{image}:{BASELINE_TAG}")
    after = images.image_size(f"{image}:{TAG}")

    assert after < before, f"{image}: {after} bytes at :{TAG}, not below {before} at :{BASELINE_TAG}"


@pytest.mark.parametrize("image", sorted(EARLIER_CEILINGS))
def test_the_image_size_ceilings_earlier_stages_set_still_hold(image):
    """EC5: "the image-size ceilings that earlier stages set still hold" (Stage 1 EC5's three
    ceilings, Stage 2 EC8's protein-preparer ceiling, Stage 3 EC12's ligand-preparer ceiling)."""
    size = images_module().image_size(f"{image}:{TAG}")

    assert size <= EARLIER_CEILINGS[image], f"{image}: {size} bytes > {EARLIER_CEILINGS[image]}"


# ---------------------------------------------------------------------------
# EC6 — the test images
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("image", ALL_IMAGES)
def test_the_test_image_is_built_on_its_runtime_image(image):
    """EC6: `mcp-<service>-test:<t>` is built from `docker/test.Dockerfile` `FROM` the runtime
    image: its layers start with the runtime image's layers."""
    runtime = _layers(f"{image}:{TAG}")
    test = _layers(f"{TEST_IMAGES[image]}:{TAG}")

    assert test[: len(runtime)] == runtime, f"{TEST_IMAGES[image]}:{TAG} is not built on {image}:{TAG}"
    assert len(test) > len(runtime)


@pytest.mark.parametrize("image", ALL_IMAGES)
def test_the_test_image_has_pytest_and_every_plugin_the_test_lock_pins(image):
    """EC6: "a test image has pytest and the plugins `requirements/test.txt` pins", at the
    pinned versions."""
    packages = _packages(f"{TEST_IMAGES[image]}:{TAG}")
    pins = {name: version for name, (version, _) in lock_entries(REPO / TEST_LOCK).items()}

    assert "pytest" in packages, sorted(packages)
    wrong = {name: (packages.get(name), version) for name, version in pins.items()
             if packages.get(name) != version}
    assert not wrong, f"{TEST_IMAGES[image]}:{TAG}: (installed, pinned) differ: {wrong}"


def test_pytest_runs_in_the_base_test_image():
    """EC6/EC7: the test image runs pytest, which the runtime base no longer can."""
    done = images_module().run_in_image(f"{TEST_IMAGES[BASE_IMAGE]}:{TAG}", "python", "-m", "pytest", "--version")

    assert done.returncode == 0, output_of(done)
    assert "pytest" in output_of(done)


# ---------------------------------------------------------------------------
# EC8 — Open Babel in the ligand-preparer image only
# ---------------------------------------------------------------------------


def test_obabel_runs_in_the_ligand_preparer_image():
    """EC8: "`obabel` runs in the ligand-preparer image"."""
    done = images_module().run_in_image(f"mcp-ligand-preparer:{TAG}", "obabel", "-V")

    assert done.returncode == 0, output_of(done)
    assert "Open Babel" in output_of(done)


def test_openbabel_is_not_installed_in_the_protein_preparer_image():
    """EC8 (R1-32): the protein-preparer image no longer carries `openbabel-wheel`."""
    packages = _packages(f"mcp-protein-preparer:{TAG}")

    assert packages, "no installed package listed"
    assert "openbabel-wheel" not in packages


# ---------------------------------------------------------------------------
# EC4 — every compose healthcheck passes in a throwaway stack
# ---------------------------------------------------------------------------


def _compose_health(project: str) -> dict[str, str]:
    """`{compose service: docker's health status}` of a compose project's containers."""
    done = subprocess.run(
        ["docker", "ps", "--filter", f"label=com.docker.compose.project={project}", "--format",
         '{{.Label "com.docker.compose.service"}} {{.ID}}'],
        check=False, capture_output=True, text=True, timeout=120,
    )
    assert done.returncode == 0, output_of(done)
    health = {}
    for line in done.stdout.splitlines():
        service, container = line.split()
        state = subprocess.run(
            ["docker", "inspect", "--format", "{{if .State.Health}}{{.State.Health.Status}}{{end}}", container],
            check=False, capture_output=True, text=True, timeout=120,
        )
        health[service] = state.stdout.strip()
    return health


def test_every_services_compose_healthcheck_passes_in_a_throwaway_stack():
    """EC4: "`curl` exists and each service's compose healthcheck passes in a throwaway stack" —
    the four tool services and the GUI, from the stage's images."""
    services = (*TOOL_SERVICES, "ui")
    with images_module().stack_of(TAG, *services) as stack:
        health = _compose_health(stack.project)
        answered = {service: stack.health(service) for service in services}

    assert {s: health.get(s) for s in services} == {s: "healthy" for s in services}, health
    assert answered == {s: True for s in services}, answered


# ---------------------------------------------------------------------------
# EC7 — tools/mutate.sh runs on the test images
# ---------------------------------------------------------------------------


def _tree_state() -> str:
    done = subprocess.run(
        ["git", "status", "--porcelain", "--ignored=matching", "--untracked-files=all"],
        check=False, cwd=REPO, capture_output=True, text=True, timeout=300,
    )
    assert done.returncode == 0, done.stderr
    return "\n".join(sorted(line for line in done.stdout.splitlines() if "__pycache__" not in line))


def test_mutate_sh_runs_on_the_stage_test_images_without_touching_the_tree():
    """EC7: "`tools/mutate.sh --tag <t>` runs on them": exit 0, mutmut's results printed, the
    working tree unchanged."""
    shell = shutil.which("bash")
    assert shell, "bash is needed to run tools/mutate.sh"
    before = _tree_state()

    done = subprocess.run(
        [shell, "tools/mutate.sh", "--tag", TAG, "common/http_retry.py"],
        check=False, cwd=REPO, capture_output=True, text=True, timeout=3600,
    )

    assert done.returncode == 0, output_of(done)
    assert done.stdout.strip(), "mutate.sh printed no results"
    assert _tree_state() == before
