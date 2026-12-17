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

### Detailed design (2026-12-17, against `99583ef`)
Drift since the design commit: none in the build inputs. The Stage 2/3 amendments (`0b1dd80`,
`43d7392`) let their "adds no dependency" checks accept removed packages, which this stage needs.

#### Build order
1. **Image harness**: `tests/harness/images.py` with `image_size`, `run_in_image`,
   `installed_packages`, `which`, `image_inputs`, `stack_of`. `image_inputs` reads the
   Dockerfile chain (following `FROM mcp-docking-base:${BASE_TAG}`; a `-test` name adds
   `docker/test.Dockerfile`), every `COPY` source (`requirements/*.txt` sources are the locks)
   and returns repository-relative paths. Unit tests (host tier) for `image_inputs` and the
   `docker` argv of the others (runner injected). Files: `tests/harness/images.py`,
   `tests/test_harness_images.py`. Depends on: nothing.
2. **Line endings**: `.gitattributes` gets `text eol=lf` for `common/**`, `services/**`,
   `requirements/**`, `ui/**`, `ui_nice/**` and the other paths `image_inputs` names (binary
   `Moldina/moldina` stays `-text`); renormalise, then re-check out the 31 CRLF working-tree
   files (all clean). Files: `.gitattributes`. Depends on: 1 (A36/A37 read `image_inputs`).
3. **3Dmol record**: identify the version from the bundle, fetch the upstream licence file named
   in the header, write `VENDOR.json`; the sha256 is the file's. Files:
   `ui/components/mol_viewer/vendor/{VENDOR.json,3Dmol-min.js.LICENSE.txt}`. Depends on: nothing.
4. **Pins**: `python:3.12-slim` and `ollama/ollama` by digest (resolved with
   `docker buildx imagetools inspect`, tag in a comment); every action by SHA (`gh api`
   `repos/<o>/<r>/commits/<tag>`, version comment); top-level `permissions: contents: read` in
   all three workflows; the `secrets` job gets `pull-requests: read` only if gitleaks-action's
   docs say it reads PR commits through the API (Fork 3, checked here). PyInstaller:
   `requirements/installer.in`/`.txt` (added to `tools/lock_requirements.sh`'s list),
   `installer/build.sh` and `build-installer.yml` install with `--require-hashes`.
   Depends on: nothing.
5. **Test tooling out**: pytest, pytest-mock, pytest-cov out of `base.in`, pytest-asyncio out of
   `ui.in`, into `requirements/test.in` (`-c base.txt`, constrained against the image locks so
   the overlay never changes a runtime package's version); `openbabel-wheel` from
   `chemistry.in` to `ligand-preparer.in`; relock (uv keeps existing pins as preferences, so no
   unrelated version moves); `requirements.txt` adds `-r requirements/test.txt`;
   `docker/test.Dockerfile`; `docker_build.sh --test` and `docker_build.ps1 -Test` (each built
   runtime image, then its `-test` image); consumers: the four CI image jobs, CLAUDE.md's tier
   commands, compose's `script-runner`, `tools/mutate.sh` (test base; R1-31: paths passed as
   container argv, not interpolated), docs that quote the tier commands. Depends on: 4 (lock
   script edited there).
6. **Slim layers**: base apt keeps `curl` only; both preparers add the X libraries their wheels
   link (checked with `ldd` on RDKit's and Open Babel's `.so` in a probe build); moldina-runner's
   apt layer goes and its comments say it copies the prebuilt binary (`ldd` checked).
   Files: the five service Dockerfiles. Depends on: 5.
7. **Build and verify**: `./docker_build.sh --tag s18` and `--test`; docker tier of
   `tests/acceptance/18`, the chemistry, receptor, GUI and real-dock tiers in the `-test` images,
   Stage 1/2/3 image checks; sizes against `:s17`. A9 and A25 need CI on a pushed commit, which
   comes after `/accept-stage`: the close report records them as pending.

#### Seams
- `tests/harness/images.py` functions take an injectable `runner` (default `subprocess.run`) so
  their argv is unit-tested on the host without Docker.
- The build scripts decide what to build from their arguments only (the host-tier checks run
  them against a stand-in `docker` that prints nothing).

#### Risks
- A runtime library the build layers supplied by accident (RDKit `Draw`, Open Babel, pdb2pqr's
  compiled parts, moldina's libstdc++) goes missing: `ldd` in the probe build and A14 catch it.
- Relocking moves an unrelated version (Stage 2/3 "adds no dependency" refuses a changed
  version): relock with the existing `.txt` in place and diff the locks; any version move
  outside pytest's set is undone.
- `requirements/test.txt` pinning a shared transitive (`packaging`, `pygments`) at a version an
  image already has differently: the overlay would replace it. Constrain the test lock with
  every image lock; A23 checks every pin installed.
- Stage 3's own-layer growth check (R1-35) may trip on the protein-preparer: reported, not
  worked around (stage scope).
- Stage 1's `test_mutate_runs_mutmut_on_http_retry_without_touching_the_working_tree` and the
  docker-tier `script-runner` users need `mcp-docking-base-test:<tag>` built; the close report
  names the build step.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/18/`
- Characterisation: not needed (build inputs; behaviour is covered by the existing tiers)
- Port contract suite: not needed
- Eval set: not needed

## Working notes
- 2026-12-17: batch approved with no owner notes; every fork as recommended (overlay
  `docker/test.Dockerfile`; X libraries in the two preparer images; Fork 3 checked in slice 4).
- Slice 1 done: the Dockerfile parsing lives in `tools/image_inputs.py` (a CLI usable as
  `git log -- $(python3 tools/image_inputs.py <image>)`), because the harness may not branch
  (spec gate); `tests/harness/images.py` wraps it and Docker with an injectable `runner`.
- Slice 2 done: `common/**`, `services/**`, `requirements/**` at `text eol=lf`; the 30 CRLF
  working-tree files re-checked out (68 copied files now `i/lf w/lf`). A36/A37 also read the
  test images, so they pass once slice 5 adds `docker/test.Dockerfile`.
- Slice 3 done: the bundle's sha256 equals npm `3dmol@2.5.5` `build/3Dmol-min.js` (jsDelivr file
  hashes; 3.0.0 and 2.5.4 differ). Vendored the header's banner file and the package's
  `LICENSE` (BSD-3-Clause wants the text); the vendor folder is `-text` so a CRLF checkout
  keeps the recorded bytes.
- Slice 4 done: `python:3.12-slim@sha256:5b5fe805…`, `ollama/ollama:0.40.23@sha256:fd07cd63…`
  (index digests, 2026-12-17); checkout v4.4.0, setup-python v5.6.0, upload-artifact v4.6.2,
  gitleaks-action v2.3.9 by SHA. Fork 3 checked in gitleaks-action v2.3.9's source: on a pull
  request it lists the PR's commits (`pull-requests: read`) and posts review comments (write);
  decided: the `secrets` job gets `pull-requests: read` and `GITLEAKS_ENABLE_COMMENTS: "false"`
  (a leak still fails the job; no write scope). The action installs gitleaks 8.24.3 by default
  (pinned in its code, not `latest`). PyInstaller 6.22.3 from `requirements/installer.txt`;
  checked on this Windows host: the lock installs, the build and `--dry-run` pass.
- Slice 5 done: relocked with the old locks in place; per image only removals (pytest's set;
  Open Babel from protein-preparer), no addition and no version move. `test.in` is constrained
  by base, dev and the three image locks. Decided: the overlay takes `RUN_AS` (root for the
  base, whose script-runner and mutate.sh install into it; appuser for the services, so the
  tiers run as the runtime user and root-only skips do not appear). `script-runner`'s compose
  `build:` now builds the overlay. `docker_build.sh`'s loop counts a failed build inside an `if`
  (no `set -e` exit at the bare call): Stage 19's EC8 drift check should note it.
  `tools/mutate.sh` passes the paths as container argv (R1-31). Host acceptance tiers: 4573
  passed (Stage 6's lock flake passed alone).
- Slice 6: base apt keeps `curl` only; moldina-runner's apt layer gone (its build now fails when
  `ldd` finds a missing library). Probe (`ldd` over site-packages on the curl-only base): new
  misses were exactly libX11, libXext, libXrender, libexpat; the wheel-bundled `lib*-<hash>.so`
  misses are the same at `:s17` (resolved through the parent's RPATH at load). Both preparers
  install `libx11-6 libxext6 libxrender1 libexpat1` and import their native extensions at build.
  First docker run at `s18`: two fixes. (a) The test lock pinned `colorama` only on win32 and
  A23 reads every pin without markers: decided to pin it on every platform (pure Python, tiny).
  (b) `tools/mutate.sh` failed one host test (`test_ratchet` calls `git`, which left the base):
  the overlay installs `git` (test images only; EC4 bars it from runtime images).
  At `s18`: Stage 18 docker tier 45 passed; chemistry 233, receptor 108, GUI 289, real dock 2
  passed in the `-test` images.
- Sizes (bytes, `:s17` → `:s18`): base 1 484 482 091 → 154 616 379; rcsb-downloader
  1 484 511 269 → 154 644 994; ligand-preparer 1 946 218 421 → 621 041 242; protein-preparer
  1 948 208 756 → 574 753 602; moldina-runner 1 503 520 030 → 158 402 104; docking-ui
  1 759 058 933 → 438 680 962 (before the git/colorama fix; runtime images unchanged by it).
- Stages 1-3 docker tier at `s18` (with `mcp-docking-base-test:stage1` built from the overlay on
  the existing `:stage1` base; no existing image rebuilt): 31 passed, 8 failed. Stage 3's
  own-layer growth for rcsb-downloader (+9 053 B: service code grown since Stage 2) and ui (its
  layer now installs pygments/packaging, which it inherited from the base before) is R1-35, left
  by design. Stage 1's `test_pip_freeze_is_a_subset_of_base_plus_the_image_lock` (6 cases) reads
  the fixed `:stage1` images against today's locks: a frozen-check conflict acceptance.md did not
  list; filed `.scratch/stage18-findings/issues/01`, needs `/amend-acceptance 1` (owner, at the stop).
- Current slice: 7 (verify). Next action: real-data run in a clean worktree, close report.

## Close report

## Acceptance findings

## Delivered
