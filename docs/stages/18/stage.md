# Stage 18 — F3: supply chain and image slimming

Status: NOT STARTED

Kind: **defect** · Module: M4 · Closes: SEC-11, R0-93, and records the 3Dmol version and checksum
(R0-87's remainder stays in Future Work)

## Goal
Make every build reproducible and every runtime image carry only what it runs: digests for base
images, a lock with hashes for Python dependencies, SHA-pinned actions with least privilege, and
no pytest or compilers in a runtime image.

## Scope
- In: base images and `ollama/ollama` pinned by digest; the per-service requirement files Stage 1
  split given full transitive locks with hashes (plus the dev set), using the tool the Stage 1
  design chose; GitHub Actions pinned by SHA with `permissions: contents: read`; PyInstaller pinned
  in `build.sh` and `build-installer.yml`; `Dockerfile.ui` base pinned and the NiceGUI transitive
  set constrained; test tooling and compilers out of runtime images; the two preparer Dockerfiles
  reduced to one shared file plus their own extras (they differ only in name once Stage 1's split
  lands); the vendored 3Dmol asset given a version and a sha256; the Moldina Dockerfile comments
  corrected; `openbabel-wheel` moved from the shared `requirements/chemistry.in` to
  `ligand-preparer.in`, since no protein-preparer code uses it (R1-32).
- Out: moving 3Dmol under `ui_nice/` (Future Work); image rebuild of the owner's live stack (the
  owner's call).

## Exit criteria
- Every `FROM` and the Ollama image are digest-pinned; a fresh build from the lock reproduces the
  same resolved versions (recorded in the close report).
- `pip install --require-hashes` succeeds for the runtime set in each image.
- No workflow has write permissions it does not use; every action is SHA-pinned.
- No runtime image contains pytest, pytest-asyncio or a compiler (asserted by a test that runs
  `pip list` and `which gcc` in each built image); the size delta per image is recorded, including
  Stage 2 and 3's chemistry additions (CF-5).
- Any image-budget check that attributes a size change to a stage watches the Dockerfiles
  themselves (`docker/*.Dockerfile`, `docker/base.Dockerfile`, `Dockerfile.ui`) as well as the
  repository paths they copy, so an added apt package or build step is named at its commit
  rather than surfacing only as a byte count (R1-34).
- The two preparer Dockerfiles become one shared file plus per-service extras; `3Dmol` carries its
  version and sha256, checked in the test suite.
- The `chemistry` job (added in Stage 1), `gui-tier` and `real-docking` pass on the rebuilt images.

## Real-data example
Build every image from the pinned files in a clean checkout, then run the chemistry tier and one
real dock in a throwaway stack: both pass on images that contain no test tooling.

## Design
### Approach
### Public interface (used by the acceptance checks)
### Slices, ports and adapters touched (A4 category for each dependency)
### Level check (does this stage fire an A0 trigger?)
### Data shapes and contract changes
### Files
### Test seams (unit, contract/integration, live, evals)
### Dependencies added (with reasons)
### Risks and open questions

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/18/`
- Characterisation: not needed (build inputs; behaviour is covered by the existing tiers)
- Port contract suite: not needed
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
