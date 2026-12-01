# Stage 1 — T: tooling and test foundations

Status: NOT STARTED
<!-- NOT STARTED · DESIGNING · AWAITING APPROVAL · IN PROGRESS · AWAITING ACCEPTANCE · BLOCKED (reason) · DONE (YYYY-MM-DD) -->

Kind: **tooling** · Module: M4 · Closes: R0-10, R0-40, R0-42, R0-49, R0-80, R0-81, R0-82, R0-84
(`.scratch/r0-baseline/issues/01-stage-t-tooling-and-test-hygiene.md`) and R0-95
(`.scratch/r0-baseline/issues/07-stage-d-installer-scripts-docs.md`)

## Goal
Make the test suite evidence rather than decoration, and give every later stage the infrastructure
it assumes on day one: tiers and markers, a throwaway stack to run against, a split base image with
pinned per-service extras, lint, types, mutation testing and contract tooling. This stage plays the
playbook's Stage-0 role.

## Scope
- In:
  - **Tiers and markers:** `pytest.ini` selecting no opt-in tier by default; `integration`,
    `validation` and `acceptance` registered; `tests/acceptance/<id>/`,
    `tests/characterization/<id>/` and `tests/contract/<id>/` created with a README each naming the
    acceptance-author as their only writer.
  - **Socket guard:** the default host tier cannot open a socket at all (not merely "the markers are
    deselected"), and no test writes outside `tmp_path`.
  - **Throwaway-stack harness:** a script and fixture that bring up a compose project with its own
    project name and output volume, and tear it down on pass and on failure; used by every
    stack-dependent stage and never pointed at the owner's stack.
  - **Split base (CF-5):** `mcp-docking-base` keeps the shared core; each service Dockerfile
    installs its own extras, every requirement pinned to an exact version with hashes; the chemistry
    stack (rdkit, meeko, gemmi, and the pdb2pqr/PROPKA/Dimorphite-DL additions Stages 2–3 need) only
    in the two preparer images. `docker_build.sh`/`.ps1`, compose and CI follow.
  - **Lint and types:** `ruff` pinned through pre-commit's own repo with a baseline that can only
    shrink; `mypy` on `common/` and `services/llm_orchestrator/`, reporting with its baseline count
    recorded (blocking from Stage 15).
  - **Mutation testing:** `mutmut` installed and `paths_to_mutate` configured, with one proven run,
    since every Full-profile stage close needs it.
  - **Contract tooling:** JSON Schema plus committed examples validated by `jsonschema`, a
    `contracts` CI job, and the rule that each side keeps its pinned copy of the examples — chosen
    here so Stages 2–4 can write their result-field sections against it.
  - **CI:** a `chemistry` job running the chemistry tier in the preparer images; a check that the
    `.importlinter` exception count and the ruff baseline cannot grow; a guard that no paid LLM
    provider is configured in CI (Q7); a per-OS dry-run step for the installer; `.coveragerc`.
  - **Fixes:** the two tests that write `./orchestrator_output`; the Windows CRLF test; the
    assertion-free test; the GUI tier's silent `importorskip` skip; real retry behaviour including
    `allowed_methods`.
  - **Docs:** `docs/install.md` and `docs/security.md` filled; README's structural claims (module
    tree, test counts) corrected.
- Out: every product-code defect (Stages 2 onward); repo-wide mypy; the rest of the docs pass
  (Stage 19b); digest pinning of base images and action SHAs (Stage 18, which builds on this
  stage's per-service pins).

## Exit criteria
- `python3 -m pytest` with no arguments, run with the owner's stack up, opens no socket (asserted
  by a `socket` guard that fails the test session on connect), creates no job folder and leaves
  `git status --porcelain` clean with no `./orchestrator_output`.
- `python3 -m pytest -m validation` and `-m integration` select only their own tiers.
- The host tier passes on this Windows host and on Linux, with no assertion-free test and no
  `importorskip` that can turn a broken UI image green (the `gui-tier` CI job fails if that tier
  skips).
- The throwaway-stack harness brings a stack up and down, under its own project name and volume,
  in a test that asserts the owner's project name is never touched; teardown runs on a failing test
  too (proven by a deliberately failing case).
- Every image builds from the split base; `pip install --require-hashes` succeeds per image;
  `rcsb-downloader`, `moldina-runner` and the UI image do **not** grow (sizes recorded before and
  after, with growth of those three failing the criterion), and each image's installed package list
  contains only its own extras.
- `pre-commit run --all-files` passes with `ruff` installed by the hook itself; `mypy` reports on the
  two named packages in CI with its baseline count recorded; CI fails a pushed increase in the ruff
  baseline or in `.importlinter`'s `ignore_imports` count (proven by a deliberate increase).
- `mutmut` runs on a named file and reports surviving mutants (one proven run recorded).
- The `contracts` CI job validates a sample schema and example pair and fails on a mismatch.
- `docs/install.md` covers the three installer platforms, the compose install and the native-run env
  vars (`MCP_SERVER_THREADS`, `MCP_HEALTH_RESERVE_THREADS`, `MOLDINA_WSL_DISTRO`, `MOLDINA_PATH`,
  the `MCP_*_URL` set); `docs/security.md` lists every open security surface with the stage that
  closes it, including SEC-02's unconfined path arguments (open until Stage 17).
- `lint-imports`: 7 kept, 0 broken, 7 ignored (unchanged by this stage).

## Real-data example
With the owner's compose stack running: `python3 -m pytest -q` finishes green while
`docker compose -p <owner's project> ps` shows unchanged container ids and uptimes and the owner's
`OUTPUT_BASE` has no new or modified entries; then the harness brings up its own stack, runs one
`/health` call against it and tears it down.

## Design
<!-- Written by /plan-stage. Ends with: Design approved YYYY-MM-DD (by /approve-stage). -->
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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/1/`
- Characterisation: not needed (this stage changes no product code)
- Port contract suite: not needed
- Eval set: not needed

## Close report
<!-- Written by /close-stage. -->

## Acceptance findings

## Delivered
