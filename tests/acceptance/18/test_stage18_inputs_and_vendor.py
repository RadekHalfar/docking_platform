"""Stage 18 acceptance — what an image is made of (EC10 attribution, EC11 line endings), the
vendored 3Dmol record (EC9) and the size record in the close report (EC5's record).

Host tier. `image_inputs` is the harness function the stage names (`tests/harness/images.py`);
until the builder adds it, these checks fail on its import.

    python3 -m pytest tests/acceptance/18 -p no:cacheprovider
"""

from __future__ import annotations

import hashlib
import json
import re

import pytest
from stage18_support import (
    ALL_IMAGES,
    COPIED_CODE,
    DOCKERFILE_CHAIN,
    LOCK_FILES,
    REPO,
    RUNTIME_IMAGES,
    TEST_DOCKERFILE,
    TEST_IMAGES,
    TEST_LOCK,
    git,
    input_set,
    read,
    section,
    tracked_files,
)

pytestmark = pytest.mark.acceptance

EVERY_IMAGE = (*ALL_IMAGES, *TEST_IMAGES.values())


def _runtime_of(image: str) -> str:
    return image[: -len("-test")] if image.endswith("-test") else image


def _expected_minimum(image: str) -> set[str]:
    runtime = _runtime_of(image)
    expected = {*DOCKERFILE_CHAIN[runtime], *LOCK_FILES[runtime], *COPIED_CODE[runtime]}
    if image.endswith("-test"):
        expected |= {TEST_DOCKERFILE, TEST_LOCK}
    return expected


# ---------------------------------------------------------------------------
# EC10 — image attribution
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("image", EVERY_IMAGE)
def test_image_inputs_name_the_dockerfile_chain_the_locks_and_the_copied_paths(image):
    """EC10: "The image-attribution helper names, for every image, its Dockerfile chain, its
    lock files and the paths it copies"."""
    inputs = input_set(image)

    missing = sorted(_expected_minimum(image) - inputs)
    assert not missing, f"{image}: image_inputs leaves out {missing} (got {sorted(inputs)})"


@pytest.mark.parametrize("image", EVERY_IMAGE)
def test_every_input_is_a_tracked_repository_path(image):
    """EC10: the inputs are repository paths a commit can change, so `git log -- <inputs>`
    names the commits that changed the image."""
    untracked = [path for path in sorted(input_set(image)) if not tracked_files(path)]

    assert not untracked, f"{image}: inputs git does not track: {untracked}"


@pytest.mark.parametrize("image", ALL_IMAGES)
def test_a_runtime_image_is_not_attributed_another_images_or_the_test_overlays_inputs(image):
    """EC10's negative side: attribution is per image. A runtime image does not install the
    test lock or build from the test overlay, nor use another service's Dockerfile, lock or
    code."""
    inputs = input_set(image)
    foreign = set()
    for other in ALL_IMAGES:
        if other in (image, "mcp-docking-base"):
            continue
        foreign |= (set(DOCKERFILE_CHAIN[other]) | set(LOCK_FILES[other]) | set(COPIED_CODE[other])) - (
            set(DOCKERFILE_CHAIN[image]) | set(LOCK_FILES[image]) | set(COPIED_CODE[image])
        )
    foreign |= {TEST_DOCKERFILE, TEST_LOCK}

    assert not (inputs & foreign), f"{image} is attributed {sorted(inputs & foreign)}"


@pytest.mark.parametrize("image", EVERY_IMAGE)
def test_a_change_to_only_the_base_dockerfile_is_attributed_to_every_image(image):
    """EC10: "changing only `docker/base.Dockerfile` attributes a change to every image": the
    last commit that touched `docker/base.Dockerfile` is in `git log -- <image_inputs(image)>`."""
    last_base_change = git("log", "-1", "--format=%H", "--", "docker/base.Dockerfile").stdout.strip()
    assert last_base_change, "docker/base.Dockerfile has no history"

    attributed = git("log", "--format=%H", "--", *sorted(input_set(image)))

    assert attributed.returncode == 0, attributed.stderr
    assert last_base_change in attributed.stdout.split(), (
        f"{image}: the commit {last_base_change[:10]} that changed docker/base.Dockerfile is not "
        "attributed to it"
    )


# ---------------------------------------------------------------------------
# EC11 — line endings of what an image copies
# ---------------------------------------------------------------------------


def _copied_files() -> list[str]:
    """Every tracked file an image copies: the inputs of every image, Dockerfiles left out (they
    are read by the build, not copied into it)."""
    paths = {
        path
        for image in EVERY_IMAGE
        for path in input_set(image)
        if not re.search(r"(^|/)(Dockerfile[^/]*|[^/]*\.Dockerfile)$", path)
    }
    return tracked_files(*sorted(paths))


def _eol_listing() -> list[str]:
    files = _copied_files()
    assert files, "no copied file found"
    listing = git("ls-files", "--eol", "--", *files)
    assert listing.returncode == 0, listing.stderr
    return listing.stdout.splitlines()


def test_no_path_an_image_copies_is_checked_out_with_crlf():
    """EC11: "`git ls-files --eol` shows no `w/crlf` for any path an image copies"."""
    crlf = [line for line in _eol_listing() if "w/crlf" in line]

    assert not crlf, "copied paths with CRLF in the working tree:\n" + "\n".join(crlf)


def test_gitattributes_keeps_every_copied_text_file_at_lf():
    """Scope: "`.gitattributes` sets `text eol=lf` for the paths images copy, so a Windows
    checkout builds the same bytes as a Linux one" — checked through the attribute, so it holds
    on a Linux checkout too, where `w/crlf` never shows. Binary files (`i/-text`) and empty
    ones (`i/none`) need no rule."""
    unruled = [
        line for line in _eol_listing()
        if "eol=lf" not in line and "i/-text" not in line and "i/none" not in line
    ]

    assert not unruled, "copied text files with no `eol=lf` rule:\n" + "\n".join(unruled)


# ---------------------------------------------------------------------------
# EC9 — the vendored 3Dmol record
# ---------------------------------------------------------------------------

VENDOR_DIR = REPO / "ui" / "components" / "mol_viewer" / "vendor"
VENDORED = VENDOR_DIR / "3Dmol-min.js"
RECORD = VENDOR_DIR / "VENDOR.json"


def _record() -> dict:
    return json.loads(RECORD.read_text(encoding="utf-8"))


def test_the_vendor_record_names_name_version_source_licence_and_sha256():
    """EC9 / public interface: `VENDOR.json` keys `name`, `version`, `source`, `licence`,
    `sha256`, each filled in."""
    record = _record()

    for key in ("name", "version", "source", "licence", "sha256"):
        assert isinstance(record.get(key), str) and record[key].strip(), f"VENDOR.json: {key}"
    assert "3dmol" in record["name"].lower(), record["name"]
    assert re.search(r"\d+\.\d+", record["version"]), record["version"]
    assert record["source"].startswith("https://"), record["source"]
    assert re.fullmatch(r"[0-9a-f]{64}", record["sha256"]), record["sha256"]


def test_the_vendored_file_matches_its_recorded_sha256():
    """EC9: "`3Dmol-min.js`'s sha256 equals `VENDOR.json`'s"."""
    actual = hashlib.sha256(VENDORED.read_bytes()).hexdigest()

    assert actual == _record()["sha256"].lower(), (
        f"3Dmol-min.js hashes to {actual}, VENDOR.json records {_record()['sha256']}"
    )


def test_the_licence_file_the_header_names_is_vendored_beside_it():
    """Scope: "the licence file its header names is vendored beside it" (and committed)."""
    header = VENDORED.read_bytes()[:400].decode("utf-8", errors="replace")
    named = re.search(r"see\s+(\S+?\.txt)", header, re.IGNORECASE)

    assert named, f"3Dmol-min.js's header names no licence file: {header[:120]!r}"
    licence = VENDOR_DIR / named.group(1)
    assert licence.is_file(), f"{named.group(1)} is not beside 3Dmol-min.js"
    assert licence.read_text(encoding="utf-8", errors="replace").strip(), "the licence file is empty"
    assert tracked_files(licence.relative_to(REPO).as_posix()), "the licence file is not committed"


# ---------------------------------------------------------------------------
# EC5 (the record) — sizes before and after in the close report
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("image", RUNTIME_IMAGES)
def test_the_close_report_records_each_runtime_images_size_before_and_after(image):
    """EC5: "the sizes, before and after, are recorded in the close report" — each runtime image
    is named on a line of the stage file's Close report with two sizes, against `:s17`.

    Fails until `/close-stage` writes the report."""
    report = section(read("docs/stages/18/stage.md"), "Close report")
    lines = [line for line in report.splitlines() if image in line]

    assert "s17" in report, "the close report does not name the :s17 baseline"
    assert lines, f"the close report does not name {image}"
    without_tags = re.sub(r"\bs1[78]\b|\bstage-?1[78]\b|\bEC\s*\d+\b", " ", lines[0])
    sizes = re.findall(r"\d[\d  ,._]*\d|\d", without_tags)
    assert len(sizes) >= 2, f"{image}: no before and after size on {lines[0]!r}"
