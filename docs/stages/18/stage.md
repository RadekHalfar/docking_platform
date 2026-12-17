# Stage 18 — F3: supply chain and image slimming

Status: IN PROGRESS
Batch: 18 19 19b → review R7
Design approved 2026-12-17 (`/approve-stage 18 19 19b`; no owner notes: each fork in "Forks (owner, at approval)" as recommended)

Kind: **defect** · Module: M4 · Closes: SEC-11, R0-93, R1-32, R1-34, `.scratch/image-reproducibility/issues/01`,
and records the 3Dmol version and checksum (R0-87's remainder stays in Future Work)

## Goal
Make every build reproducible and every runtime image carry only what it runs: digests for base
images, SHA-pinned actions with least privilege, a pinned PyInstaller, and no pytest or compilers
in a runtime image.

## Scope
Planned 2026-12-17 against `98740ab`. Already done before this stage (kept as regression guards,
not rebuilt): hashed per-image locks made by `tools/lock_requirements.sh` and installed with
`--require-hashes` in every Dockerfile (Stage 1, frozen in `tests/acceptance/1`); `Dockerfile.ui`
derives from `mcp-docking-base:${BASE_TAG}`; `requirements/ui.txt` locks NiceGUI's whole set.
- In:
  - `docker/base.Dockerfile`'s `FROM python:3.12-slim` and compose's `ollama/ollama` pinned by
    digest, each with its tag in a comment.
  - Every GitHub Action `uses:` pinned by a 40-hex SHA (version in a comment); `permissions:
    contents: read` at the top of every workflow, and no write scope a job does not use.
  - PyInstaller installed `==` from a hashed lock (`requirements/installer.in`/`.txt`) in
    `installer/build.sh` and `build-installer.yml` (R0-93).
  - Test tooling out of runtime images: pytest and its plugins (and coverage) move from
    `requirements/base.in`/`ui.in` into a new hashed `requirements/test.in`/`.txt`; the root
    `requirements.txt` includes it. Tests that run inside an image run in a *test image*,
    `mcp-<service>-test:<tag>`, built from one overlay `docker/test.Dockerfile` (`ARG IMAGE`,
    `FROM ${IMAGE}`, installs `requirements/test.txt` with `--require-hashes`) by
    `docker_build.sh --test` / `docker_build.ps1 -Test`. The CI image jobs (`gui-tier`,
    `chemistry`, `receptor-chemistry`, `real-docking`), the CLAUDE.md tier commands,
    `tools/mutate.sh` (with an image argument, R1-31) and compose's `script-runner` use test images.
  - Compilers and build tools out of runtime images: the base's apt layer keeps what the runtime
    needs (`curl` for the healthchecks and the harness's `health()`); the preparer images add the
    X libraries their wheels link (`libx11-6 libxext6 libxrender1 libexpat1`, or what `ldd` shows
    at build time); moldina-runner's build-tool layer goes (the binary needs only libstdc++,
    libgcc_s, libm and libc), and its "compiled from source"/"placeholder" comments are corrected.
  - `openbabel-wheel` moves from `requirements/chemistry.in` to `ligand-preparer.in` (R1-32).
  - The vendored `ui/components/mol_viewer/vendor/3Dmol-min.js` gets a record
    (`ui/components/mol_viewer/vendor/VENDOR.json`: name, version, source URL, licence, sha256),
    checked on the host tier; the licence file its header names is vendored beside it.
  - Image attribution (R1-34): an image's inputs are its Dockerfile chain, the lock files it
    installs and the repository paths it copies, so a change to any of them is named at its commit.
  - Line endings (`.scratch/image-reproducibility/issues/01`): `.gitattributes` sets `text eol=lf`
    for the paths images copy, so a Windows checkout builds the same bytes as a Linux one.
- Out: merging the two preparer Dockerfiles (they differ by lock, port and service, and Stage 1's
  frozen `SERVICE_DOCKERFILES` opens both); pinning apt package versions (a digest pins the base
  layer; `apt-get update` stays live); moving 3Dmol under `ui_nice/` (R0-87); pre-commit hook revs;
  rebuilding the owner's live stack (the owner's call).

## Exit criteria
1. Every `FROM` that names an image without a `${…}` argument, and compose's `ollama` image, ends
   in `@sha256:<64 hex>`.
2. Every `uses:` in `.github/workflows/*.yml` ends in `@<40 hex>`; every workflow declares
   top-level `permissions: contents: read`, and no job widens it beyond what it uses.
3. PyInstaller is installed `==` with `--require-hashes` from `requirements/installer.txt` in both
   `installer/build.sh` and `build-installer.yml`.
4. In the base and the five runtime images built at the stage tag: `pip list` shows no `pytest`,
   `pytest-*`, `coverage` or `mutmut`; `which gcc g++ cc make cmake git` finds nothing; `curl`
   exists and each service's compose healthcheck passes in a throwaway stack.
5. Each runtime image is smaller than its `:s17` size; the sizes, before and after, are recorded in
   the close report, and the image-size ceilings that earlier stages set still hold.
6. `docker_build.sh --test --tag <t>` (and `docker_build.ps1 -Test -Tag <t>`) builds
   `mcp-<service>-test:<t>` for each image from `docker/test.Dockerfile`; a test image has pytest
   and the plugins `requirements/test.txt` pins.
7. `gui-tier`, `chemistry`, `receptor-chemistry` and `real-docking` pass on test images built
   from this stage's Dockerfiles, and `tools/mutate.sh --tag <t>` runs on them.
8. `openbabel-wheel` is in `requirements/ligand-preparer.txt` and not in
   `requirements/protein-preparer.txt`; `obabel` runs in the ligand-preparer image.
9. `3Dmol-min.js`'s sha256 equals `VENDOR.json`'s, which also names its version, source and licence.
10. The image-attribution helper names, for every image, its Dockerfile chain, its lock files and
    the paths it copies; changing only `docker/base.Dockerfile` attributes a change to every image.
11. `git ls-files --eol` shows no `w/crlf` for any path an image copies.

## Real-data example
In a clean `git worktree` of the stage's last commit: `./docker_build.sh --tag s18` then
`./docker_build.sh --tag s18 --test`; run the chemistry tier and `tests/test_real_docking.py -m image`
in the `-test` images; `python3 tools/stack_harness.py up --tag s18`, `health`, one 1HSG redock
(`tests/validation`), `down`. Record each image's size against `:s17`.

## Design
Batch contract only (P-2.4): the detailed design (slices, seams, files, risks) is written when the
stage starts, against the code as it then is.

### Public interface (used by the acceptance checks)
- Files: `requirements/test.in`, `requirements/test.txt`, `requirements/installer.in`,
  `requirements/installer.txt`, `docker/test.Dockerfile`,
  `ui/components/mol_viewer/vendor/VENDOR.json` (keys `name`, `version`, `source`, `licence`,
  `sha256`), `.gitattributes`.
- Commands: `docker_build.sh [--tag T] [--service S] [--test]`, `docker_build.ps1 [-Tag T]
  [-Services S] [-Test]`; test images `mcp-docking-base-test:<T>`, `mcp-rcsb-downloader-test:<T>`,
  `mcp-ligand-preparer-test:<T>`, `mcp-protein-preparer-test:<T>`, `mcp-moldina-runner-test:<T>`,
  `mcp-docking-ui-test:<T>`; `tools/mutate.sh --tag T` builds from `mcp-docking-base-test:<T>`.
- Kept for frozen checks: `ARG BASE_TAG=latest` before the first `FROM mcp-docking-base:${BASE_TAG}`;
  every `pip install` is `--require-hashes -r requirements/*.txt` (Stage 1); a `tests.yml` job
  naming `mcp-protein-preparer`, `pytest` and `--fail-on-skip` (Stage 2); the `chemistry:` job
  before `receptor-chemistry:` (Stage 3).
- Harness needed (`tests/harness/images.py`): `image_size(ref) -> int`,
  `run_in_image(ref, *argv) -> CompletedProcess` (`--rm --network none --entrypoint`),
  `installed_packages(ref) -> dict[str, str]`, `which(ref, *programs) -> dict[str, Optional[str]]`,
  `image_inputs(image) -> list[Path]` (generalising `stage3_support.copied_repo_paths` to the
  Dockerfile chain and lock files; test-image names included),
  `stack_of(tag, *services) -> ThrowawayStack` (not started; used with `with`; can include `ui`,
  which the `throwaway_stack` fixture does not start; added by the acceptance-author for EC4).
  Image checks run in the `docker` tier on `DOCKING_IMAGE_TAG`.

### Level check
No A0 trigger: build inputs only.

### Contract changes
None: no interchange contract changes.

### Open defects and triggers
- Fold in: `.scratch/image-reproducibility/issues/01` (line endings; this stage changes every image
  anyway, and criterion 1's reproducibility rests on it); R1-31 (`tools/mutate.sh` image argument:
  it relies on pytest in the base, which leaves); R1-32; R1-34.
- Leave: R1-35 (Stage 3's absolute image-byte checks: the new images will trip them; the close
  report says so); `.scratch/stage16-planning/issues/03` (stale `latest` images: the owner's
  rebuild); `.scratch/r6-findings/issues/07` (Ollama rebinding, a different control); R0-87;
  mutation testing of the chemistry modules (score work, not image work).

### Forks (owner, at approval)
1. Where pytest lives for the image tiers: (a) one overlay `docker/test.Dockerfile` making
   `-test` images — recommended: one file, runtime images stay clean; (b) a `test` target in each
   Dockerfile; (c) pip-install at test time (network, not hermetic).
2. Where the preparers' X libraries go: the two preparer images only (recommended, as CF-5 asks
   each image to carry what it runs), or the base.
3. `gitleaks-action` under `contents: read` may need `pull-requests: read` on pull requests
   (unverified): the detailed design checks it before the permission is frozen.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/18/`
- Characterisation: not needed (build inputs; behaviour is covered by the existing tiers)
- Port contract suite: not needed
- Eval set: not needed

## Working notes

## Close report

## Acceptance findings

## Delivered
