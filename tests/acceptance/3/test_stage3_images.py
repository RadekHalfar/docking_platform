"""Stage 3 acceptance — the image budget (EC12 / CF-5).

Docker tier, run from the host after `./docker_build.sh --tag <tag>`:

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/3 -m docker -p no:cacheprovider

The baseline is the `stage2` tag of the same images (override with `DOCKING_BASELINE_TAG`).

EC12's criterion is that **this stage** grows none of the four other images, and three
independent checks say so, because a hard-coded byte count on its own cannot tell a size
difference this stage caused from one it inherited -- the trap this module was amended for on
2026-12-03 (`/amend-acceptance 3`; the measurements and the evidence are in
`stage3_support.py`'s EC12 section and in `docs/stages/3/acceptance.md`):

* `test_the_four_other_images_do_not_grow_at_all` -- the owner's criterion verbatim, against
  the `stage-2-done` byte counts, at full strictness: one byte of growth fails.
* `test_the_four_other_images_own_layers_do_not_grow` -- the same four measured against the
  `mcp-docking-base` image they are all built `FROM`, which charges each image only for its
  own layers. This is where a difference's **origin** becomes visible: an inherited base
  change moves the absolute sizes and leaves these numbers untouched.
* `test_the_baselines_of_the_four_images_are_a_like_for_like_measurement` and
  `test_no_commit_of_this_stage_touches_what_those_four_images_copy` -- host tier, so they
  also run in a plain `pytest`: every repository path these images copy is the same git
  object at `stage-2-done` as at the stage's end revision, and no commit of this stage
  touched one. Together they are the statement the byte counts rest on, and they fail at the
  path that broke it rather than at a number nobody can place.

The stage's end revision is `stage-3-done` once that tag exists and `HEAD` while the stage
is open (`/amend-acceptance 3`, R1-33): EC12 is about what **this stage** did, so a later
work item's commit to `common/` is not this stage's growth and must not fail its host tier.

The two Docker-tier byte checks measure whatever images `DOCKING_IMAGE_TAG` names, so they
prove EC12 only for images built from the stage's end revision (`:stage3`, built at
`stage-3-done`). Images built from a later tree carry that tree's `common/`; when the
absolute check then fails, its message and the own-layers check say whether the growth is
inherited through the base. Neither byte check is relaxed for that case.
"""

from __future__ import annotations

import os
import re
import subprocess

import pytest
from stage3_support import (
    IMAGE_DOCKERFILES,
    INHERITED_BASE_DELTA_BYTES,
    LIGAND_PREPARER_BASELINE_BYTES,
    LIGAND_PREPARER_CEILING_BYTES,
    MUST_NOT_GROW,
    SHARED_BASE_IMAGE,
    copied_repo_paths,
    git,
    git_object_hash,
    read_doc,
)

pytestmark = [pytest.mark.acceptance]

TAG = os.environ.get("DOCKING_IMAGE_TAG", "latest")
BASELINE_TAG = os.environ.get("DOCKING_BASELINE_TAG", "stage2")

#: The revision the recorded baselines are the sizes of, and the tag this stage's own
#: commits start at.
BASELINE_REVISION = "stage-2-done"
STAGE_START_REVISION = "stage-3-start"
#: The tag that ends this stage's commits once the owner has accepted it.
STAGE_DONE_REVISION = "stage-3-done"


def _revision_exists(revision: str) -> bool:
    return git("rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}").returncode == 0


def stage_end_revision() -> str:
    """`stage-3-done` when it is tagged, else `HEAD` (the stage is still open).

    EC12 judges what this stage did, so the two host-tier checks end at the stage's last
    commit; commits of later work items to the paths these images copy are theirs.
    """
    return STAGE_DONE_REVISION if _revision_exists(STAGE_DONE_REVISION) else "HEAD"


def docker(*args: str, timeout: float = 600) -> str:
    proc = subprocess.run(
        ["docker", *args], check=False, capture_output=True, text=True, timeout=timeout
    )
    assert proc.returncode == 0, f"docker {' '.join(args)} failed:\n{proc.stdout}{proc.stderr}"
    return proc.stdout


def image_size(image: str) -> int:
    return int(docker("image", "inspect", image, "--format", "{{.Size}}").strip())


def own_layer_bytes(image: str, tag: str) -> int:
    """How much *image* adds to the `mcp-docking-base` image of the same tag.

    Every service image is built `FROM mcp-docking-base`, so this is the part of its size
    that belongs to the image itself rather than to the shared base.
    """
    return image_size(f"{image}:{tag}") - image_size(f"{SHARED_BASE_IMAGE}:{tag}")


def pip_freeze(image: str) -> dict:
    out = docker("run", "--rm", "--entrypoint", "python", image, "-m", "pip", "freeze")
    pins = {}
    for line in out.splitlines():
        if "==" in line and not line.startswith("#"):
            name, _, version = line.strip().partition("==")
            pins[name.strip().lower().replace("_", "-")] = version.strip()
    return pins


def paths_the_four_images_copy(revision: str) -> list[str]:
    """Every repository path the four `MUST_NOT_GROW` images copy at *revision*, base
    included."""
    return sorted(
        {path for image in MUST_NOT_GROW for path in copied_repo_paths(image, revision)}
    )


def _digit_groups_joined(text: str) -> str:
    """`1 948 145 264` as `1948145264`, the way the stage file writes byte counts.

    Any whitespace but a newline joins a group, so a non-breaking or narrow space between
    two digits reads the same as the plain space the stage file uses today.
    """
    return re.sub(r"(?<=\d)[^\S\r\n](?=\d)", "", text)


@pytest.mark.docker
def test_the_ligand_preparer_stays_under_its_stated_ceiling():
    """EC12: "`mcp-ligand-preparer` is no larger than **1 958 000 000** bytes ... so the
    allowance is ~11.9 MB of code and nothing else".

    The ceiling is the owner's stated budget and is asserted exactly as written. The
    baseline only appears in the failure message, at its like-for-like `stage-2-done`
    value, so the message says how much of the ceiling this stage's own code used."""
    size = image_size(f"mcp-ligand-preparer:{TAG}")

    assert size <= LIGAND_PREPARER_CEILING_BYTES, (
        f"mcp-ligand-preparer is {size} bytes, over the stated ceiling "
        f"{LIGAND_PREPARER_CEILING_BYTES} (baseline {LIGAND_PREPARER_BASELINE_BYTES}, so "
        f"this stage's own growth is {size - LIGAND_PREPARER_BASELINE_BYTES} bytes)"
    )


@pytest.mark.docker
def test_the_ligand_preparer_adds_no_dependency():
    """EC12: "its `pip freeze` is unchanged against `:stage2`" — this stage adds no
    dependency, because Stage 1 already pinned dimorphite-dl.

    "Adds no dependency" means no package added and no version changed. A package
    present at `:stage2` and gone now is allowed: later stages slim the runtime images
    (Stage 18 drops the test tooling from this one), and a removal adds nothing.

    Package sets and versions, not sizes, so the stale `:stage2` build is a sound
    comparison here: `6327331` changed `common/`, not an installed package."""
    before = pip_freeze(f"mcp-ligand-preparer:{BASELINE_TAG}")
    after = pip_freeze(f"mcp-ligand-preparer:{TAG}")

    assert set(after) - set(before) == set(), sorted(set(after) - set(before))
    changed = {
        name: (before[name], after[name])
        for name in set(before) & set(after)
        if after[name] != before[name]
    }
    assert changed == {}, changed


@pytest.mark.docker
@pytest.mark.parametrize("image", sorted(MUST_NOT_GROW))
def test_the_four_other_images_do_not_grow_at_all(image):
    """EC12/CF-5: "`mcp-protein-preparer`, `mcp-rcsb-downloader`, `mcp-moldina-runner` and
    `mcp-docking-ui` do not grow at all; growth of any of those four fails this criterion".

    The baselines are the `stage-2-done` sizes (`stage3_support.py` records how they were
    measured and why they are not the `:stage2` images' sizes). The comparison stays
    `after <= before`: one byte of growth fails. It proves EC12 for images built from the
    stage's end revision (`stage-3-done`); see the module docstring for a later build."""
    before = MUST_NOT_GROW[image]
    after = image_size(f"{image}:{TAG}")

    assert after <= before, (
        f"{image} grew by {after - before} bytes ({before} -> {after}).\n"
        f"Where from: its own layers are "
        f"{own_layer_bytes(image, BASELINE_TAG)} bytes at :{BASELINE_TAG} and "
        f"{own_layer_bytes(image, TAG)} at :{TAG}, and {SHARED_BASE_IMAGE} is "
        f"{image_size(f'{SHARED_BASE_IMAGE}:{BASELINE_TAG}')} -> "
        f"{image_size(f'{SHARED_BASE_IMAGE}:{TAG}')}. A difference that is only in the "
        f"base came in through common/ or requirements/base.txt; the two host-tier checks "
        f"in this module say whether this stage touched either."
    )


@pytest.mark.docker
@pytest.mark.parametrize("image", sorted(MUST_NOT_GROW))
def test_the_four_other_images_own_layers_do_not_grow(image):
    """EC12/CF-5, measured where this stage could reach it: each of the four images adds no
    more to `mcp-docking-base` than it did at the baseline tag.

    Both sides are measured now, from the two tags, so no recorded number can go stale; and
    because the shared base is subtracted from both, a change inherited through the base
    cannot be charged to this stage, nor hidden by it. Measured 2026-12-03: all four are
    byte-identical across `:stage2` and `:stage3` (463 721 714 / 19 562 / 19 018 972 /
    274 576 842), while the absolute sizes differ by the base's 161 bytes."""
    before = own_layer_bytes(image, BASELINE_TAG)
    after = own_layer_bytes(image, TAG)

    assert after <= before, (
        f"{image}'s own layers grew by {after - before} bytes ({before} -> {after}) over "
        f"the {SHARED_BASE_IMAGE} image of the same tag — growth this stage really added, "
        f"not an inherited one"
    )


def test_the_baselines_of_the_four_images_are_a_like_for_like_measurement():
    """What the recorded byte counts rest on, asserted instead of assumed.

    `MUST_NOT_GROW` holds `stage-2-done` sizes taken from a build of the stage's tree,
    which is only sound while every repository path those images copy is the same git
    object at `stage-2-done` as at the stage's end revision (`stage-3-done`, or `HEAD`
    while the stage is open). When one of them changes, these baselines stop being a
    `stage-2-done` measurement and have to be re-measured, which is an amendment — so this
    fails here, naming the path, rather than later as an unplaceable byte count. (That is
    exactly how the `:stage2` baselines went wrong: they were measured five minutes before
    Stage 2's own last commit to `common/`.)"""
    if not _revision_exists(BASELINE_REVISION):
        pytest.skip(f"{BASELINE_REVISION} is not in this clone (shallow checkout?)")

    end = stage_end_revision()
    paths = paths_the_four_images_copy(end)
    assert paths, IMAGE_DOCKERFILES
    moved = {
        path: (git_object_hash(BASELINE_REVISION, path), git_object_hash(end, path))
        for path in paths
        if git_object_hash(BASELINE_REVISION, path) != git_object_hash(end, path)
    }

    assert not moved, (
        "the recorded image baselines are no longer a `stage-2-done` measurement — these "
        f"paths, which those images copy, changed between {BASELINE_REVISION} and {end}: "
        f"{moved}"
    )


def test_no_commit_of_this_stage_touches_what_those_four_images_copy():
    """EC12 read as what it says: **this stage** must grow none of the four.

    None of the paths these images copy is in this stage's Scope (it is
    `services/ligand_preparer/`, `job_comparator.py`, `ui/results.py`, the contract and the
    docs), so no commit of the stage may touch one. A failure here is the first thing to
    read when a byte count moves: it says whether the stage is responsible.

    The range ends at `stage-3-done` once it is tagged (`HEAD` while the stage is open), so
    a later work item's commit is not read as this stage's."""
    if not _revision_exists(STAGE_START_REVISION):
        pytest.skip(f"{STAGE_START_REVISION} not tagged yet (the stage is not approved)")

    end = stage_end_revision()
    paths = paths_the_four_images_copy(end)
    log = git("log", "--format=%h %s", f"{STAGE_START_REVISION}..{end}", "--", *paths)
    assert log.returncode == 0, log.stderr

    assert log.stdout.strip() == "", (
        "this stage changed a path one of the four images copies, so EC12's "
        f"\"do not grow at all\" has to be re-measured:\n{log.stdout}"
        f"\npaths watched: {paths}"
    )


def test_the_stage_file_records_the_image_baselines_these_checks_use():
    """G3, the same reason as A36: the owner must be able to read EC12's promise and this
    check side by side, and a baseline that lives in only one of the two is how this
    amendment's trap stayed invisible until the images were built.

    EC12 has to quote the `stage-2-done` sizes the checks assert, and must not still quote
    the `:stage2` sizes, which are 161 bytes lower and are a baseline no check uses."""
    stage = _digit_groups_joined(read_doc("docs/stages/3/stage.md"))

    missing = [size for size in MUST_NOT_GROW.values() if str(size) not in stage]
    stale = [
        size - INHERITED_BASE_DELTA_BYTES
        for size in MUST_NOT_GROW.values()
        if str(size - INHERITED_BASE_DELTA_BYTES) in stage
    ]

    assert not missing, (
        "EC12 does not record the baselines these checks assert; add them to "
        f"docs/stages/3/stage.md: {missing}"
    )
    assert not stale, (
        "EC12 still records the `:stage2` sizes, which are "
        f"{INHERITED_BASE_DELTA_BYTES} bytes light and are not what any check compares "
        f"against: {stale}"
    )
    assert str(LIGAND_PREPARER_CEILING_BYTES) in stage, LIGAND_PREPARER_CEILING_BYTES
