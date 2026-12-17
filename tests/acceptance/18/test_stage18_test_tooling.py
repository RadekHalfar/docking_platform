"""Stage 18 acceptance — test tooling out of the runtime images, the test images and who uses
them, and Open Babel's move (EC4's lock side, EC6, EC7's wiring, EC8's locks).

Host tier. The build scripts and `tools/mutate.sh` run for real, with a stand-in `docker` first
on `PATH` that records its arguments and exits 0 with no output (`stage18_support.fake_docker`),
so their command line is checked without Docker.

    python3 -m pytest tests/acceptance/18 -p no:cacheprovider
"""

from __future__ import annotations

import re

import pytest
import yaml
from stage18_support import (
    ALL_IMAGES,
    REPO,
    RUNTIME_LOCKS,
    TEST_DOCKERFILE,
    TEST_IMAGES,
    TEST_LOCK,
    TEST_PLUGINS,
    bash,
    build_calls_for,
    fake_docker,
    is_test_tooling,
    job_runs,
    lock_entries,
    logical_lines,
    output_of,
    pip_install_commands,
    powershell,
    read,
    recorded_calls,
    run_script,
    runtime_build_calls_for,
    workflows,
)

pytestmark = pytest.mark.acceptance

PROBE_TAG = "t18probe"


# ---------------------------------------------------------------------------
# EC4 (locks) — no runtime lock carries test tooling; it lives in requirements/test.txt
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("lock", RUNTIME_LOCKS)
def test_no_runtime_lock_pins_test_tooling(lock):
    """EC4: a runtime image installs only its runtime locks, so none of them may pin `pytest`,
    `pytest-*`, `coverage` or `mutmut`."""
    for suffix in ("in", "txt"):
        entries = lock_entries(REPO / "requirements" / f"{lock}.{suffix}")
        tooling = sorted(name for name in entries if is_test_tooling(name))
        assert not tooling, f"requirements/{lock}.{suffix} pins test tooling: {tooling}"


def test_the_test_lock_pins_pytest_and_its_plugins_with_hashes():
    """Scope / public interface: `requirements/test.in` and its hashed `requirements/test.txt`
    hold pytest and the plugins the image tiers use."""
    source = lock_entries(REPO / "requirements" / "test.in")
    lock = lock_entries(REPO / TEST_LOCK)

    for package in TEST_PLUGINS:
        assert package in source, f"requirements/test.in does not pin {package}"
        assert package in lock, f"{TEST_LOCK} does not lock {package}"
        assert lock[package][0] == source[package][0], package
    unhashed = [name for name, (_, hashed) in lock.items() if not hashed]
    assert not unhashed, f"entries without a hash in {TEST_LOCK}: {unhashed}"


def test_the_host_entry_point_includes_the_test_lock():
    """Scope: "the root `requirements.txt` includes it", so the host tier keeps pytest."""
    included = {re.sub(r"^-r\s+", "", line) for line in logical_lines(read("requirements.txt"))}

    assert TEST_LOCK in included, included


# ---------------------------------------------------------------------------
# EC6 — the test overlay and the build scripts that make test images
# ---------------------------------------------------------------------------


def test_the_test_overlay_builds_on_the_image_it_is_given_and_installs_the_hashed_test_lock():
    """Public interface: `docker/test.Dockerfile` (`ARG IMAGE`, `FROM ${IMAGE}`, installs
    `requirements/test.txt` with `--require-hashes`)."""
    lines = logical_lines(read(TEST_DOCKERFILE))
    args = [i for i, line in enumerate(lines) if re.fullmatch(r"ARG\s+IMAGE(=\S*)?", line)]
    froms = [i for i, line in enumerate(lines) if re.match(r"FROM\s", line, re.IGNORECASE)]
    installs = pip_install_commands(read(TEST_DOCKERFILE))

    assert args and froms and args[0] < froms[0], lines[:5]
    assert re.fullmatch(r"FROM\s+\$\{?IMAGE\}?(\s+AS\s+\S+)?", lines[froms[0]], re.IGNORECASE), lines[froms[0]]
    assert any(TEST_LOCK in command for command in installs), installs
    for command in installs:
        assert "--require-hashes" in command, command
        assert re.search(r"-r\s+\S*requirements/[\w.-]+\.txt", command), command


def _assert_builds_every_test_image(calls: list[list[str]], tag: str) -> None:
    assert calls, "the build script never called docker"
    for image, test_image in TEST_IMAGES.items():
        test_builds = build_calls_for(calls, f"{test_image}:{tag}", f"{image}:{tag}")
        assert test_builds, (
            f"no `docker build -f {TEST_DOCKERFILE} -t {test_image}:{tag} --build-arg "
            f"IMAGE={image}:{tag}` among the calls:\n" + "\n".join(" ".join(c) for c in calls)
        )
        runtime_builds = runtime_build_calls_for(calls, f"{image}:{tag}")
        if runtime_builds:
            assert max(runtime_builds) < min(test_builds), (
                f"{test_image} is built before {image}, which it is built FROM"
            )


def test_docker_build_sh_with_test_builds_a_test_image_of_every_image(tmp_path):
    """EC6: "`docker_build.sh --test --tag <t>` ... builds `mcp-<service>-test:<t>` for each
    image from `docker/test.Dockerfile`"."""
    env, log = fake_docker(tmp_path)

    proc = run_script([bash(), "docker_build.sh", "--test", "--tag", PROBE_TAG], env)

    assert proc.returncode == 0, output_of(proc)
    _assert_builds_every_test_image(recorded_calls(log), PROBE_TAG)


def test_docker_build_sh_without_test_builds_no_test_image(tmp_path):
    """EC6's edge: a plain build is unchanged, so `docker_build.sh --tag <t>` makes runtime
    images only and never builds from the test overlay."""
    env, log = fake_docker(tmp_path)

    proc = run_script([bash(), "docker_build.sh", "--tag", PROBE_TAG], env)

    assert proc.returncode == 0, output_of(proc)
    calls = recorded_calls(log)
    assert calls, "the build script never called docker"
    assert not [c for c in calls if any(t.endswith(TEST_DOCKERFILE) for t in c)], calls
    for image in ALL_IMAGES:
        assert runtime_build_calls_for(calls, f"{image}:{PROBE_TAG}"), image


def test_docker_build_ps1_with_test_builds_a_test_image_of_every_image(tmp_path):
    """EC6: "(and `docker_build.ps1 -Test -Tag <t>`)"."""
    shell = powershell()
    if shell is None:
        pytest.skip("neither pwsh nor powershell is on PATH")
    env, log = fake_docker(tmp_path)

    proc = run_script(
        [shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
         "docker_build.ps1", "-Test", "-Tag", PROBE_TAG],
        env,
    )

    assert proc.returncode == 0, output_of(proc)
    _assert_builds_every_test_image(recorded_calls(log), PROBE_TAG)


# ---------------------------------------------------------------------------
# EC7 — who uses the test images
# ---------------------------------------------------------------------------

IMAGE_TIER_JOBS = ("gui-tier", "chemistry", "receptor-chemistry", "real-docking")


def _jobs() -> dict[str, dict]:
    return {job_id: job for workflow in workflows().values()
            for job_id, job in (workflow.get("jobs") or {}).items()}


@pytest.mark.parametrize("job_id", IMAGE_TIER_JOBS)
def test_each_image_tier_job_runs_pytest_in_a_test_image_it_builds(job_id):
    """EC7: "`gui-tier`, `chemistry`, `receptor-chemistry` and `real-docking` pass on test images
    built from this stage's Dockerfiles": every `docker run` of pytest in the job names an
    `mcp-*-test` image, and the job builds test images (`--test`)."""
    runs = job_runs(_jobs()[job_id])
    pytest_runs = [run for run in runs if "docker run" in run and "pytest" in run]

    assert pytest_runs, f"{job_id} runs no pytest in a container"
    for run in pytest_runs:
        images = re.findall(r"\b(mcp-[a-z-]+):\S+", run)
        assert images, run
        assert all(image.endswith("-test") for image in images), (job_id, images)
    assert any(re.search(r"docker_build\.sh\b.*--test\b", run, re.S) for run in runs), (
        f"{job_id} does not build the test images it runs in"
    )


#: CLAUDE.md's tier commands, by the words their bullet starts with.
CLAUDE_TIERS = ("GUI tier", "Chemistry tier", "Receptor tier", "Real dock")


@pytest.mark.parametrize("tier", CLAUDE_TIERS)
def test_the_claude_md_tier_commands_name_test_images(tier):
    """Scope: "the CLAUDE.md tier commands ... use test images"."""
    lines = [line for line in read("CLAUDE.md").splitlines() if line.startswith(f"- {tier}")]

    assert lines, f"CLAUDE.md has no `- {tier}` command"
    images = re.findall(r"\b(mcp-[a-z-]+):[\w<>.-]+", lines[0])
    assert images, lines[0]
    assert all(image.endswith("-test") for image in images), (tier, images)


def test_composes_script_runner_uses_the_base_test_image():
    """Scope: "compose's `script-runner` use[s] test images" (it runs pytest)."""
    compose = yaml.safe_load(read("docker-compose.yml"))

    assert compose["services"]["script-runner"]["image"] == (
        "mcp-docking-base-test:${DOCKING_IMAGE_TAG:-latest}"
    )


def test_mutate_sh_runs_mutmut_in_the_base_test_image_of_its_tag(tmp_path):
    """EC7 / public interface: "`tools/mutate.sh --tag T` builds from
    `mcp-docking-base-test:<T>`" — the runtime base has no pytest any more."""
    env, log = fake_docker(tmp_path)

    proc = run_script([bash(), "tools/mutate.sh", "--tag", PROBE_TAG, "common/http_retry.py"], env)

    assert proc.returncode == 0, output_of(proc)
    calls = recorded_calls(log)
    runs = [c for c in calls if "run" in c or "build" in c]
    assert runs, calls
    named = {t for c in runs for t in c}
    assert f"mcp-docking-base-test:{PROBE_TAG}" in named, runs
    assert f"mcp-docking-base:{PROBE_TAG}" not in named, runs


# ---------------------------------------------------------------------------
# EC8 (locks) — Open Babel only where it runs
# ---------------------------------------------------------------------------


def test_openbabel_is_locked_for_the_ligand_preparer_only():
    """EC8: "`openbabel-wheel` is in `requirements/ligand-preparer.txt` and not in
    `requirements/protein-preparer.txt`"; Scope: it moves out of the shared `chemistry.in`."""
    ligand = lock_entries(REPO / "requirements" / "ligand-preparer.txt")
    protein = lock_entries(REPO / "requirements" / "protein-preparer.txt")

    assert "openbabel-wheel" in ligand
    assert "openbabel-wheel" not in protein
    assert "openbabel-wheel" in lock_entries(REPO / "requirements" / "ligand-preparer.in")
    assert "openbabel-wheel" not in lock_entries(REPO / "requirements" / "chemistry.in")


# ---------------------------------------------------------------------------
# Scope — moldina-runner's comments describe what the image does
# ---------------------------------------------------------------------------


def test_moldina_runner_dockerfile_no_longer_claims_to_compile_moldina():
    """Scope: moldina-runner's "compiled from source"/"placeholder" comments are corrected: the
    image copies the repository's prebuilt binary."""
    text = read("docker/moldina_runner.Dockerfile").lower()

    for claim in ("compiled from source", "placeholder", "build moldina from source"):
        assert claim not in text, claim
