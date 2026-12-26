# Stage 1 — T: tooling and test foundations

Status: DONE (2026-12-02)
Accepted 2026-12-02 (owner: /accept-stage 1 accepted, after F1 was fixed and the real-data check rerun on 33721cb)
Acceptance amended 2026-12-05: the ratchet count check (A31) asserts at most 7 import-linter exceptions, not exactly 7 (Q6 "can only shrink"; Stage 6b deleted one; owner decision).
Design re-approved 2026-12-05 (owner: /approve-stage 1 after the amendment; nothing to build, the amended check passes, so the stage returns to DONE).
<!-- NOT STARTED · DESIGNING · AWAITING APPROVAL · IN PROGRESS · AWAITING ACCEPTANCE · BLOCKED (reason) · DONE (YYYY-MM-DD) -->
Acceptance amended 2026-12-16: the CI `types` job is no longer required to be report-only, since Stage 15 makes mypy blocking (`/amend-acceptance 1 6 6b 12b 13`)
Acceptance re-frozen 2026-12-16 (`/approve-stage 1 6 6b 12b 13`)
Acceptance amended 2026-12-26: `stage1_support.load_tool(name)` imports the tool as `tools.<name>` (`importlib.import_module`) instead of building a module spec from its file path, now that Stage 25 makes `tools/` a regular package so mutation testing reaches the tools; construction only, no assertion, case or expected result changed (owner, `/amend-acceptance 1 5 21`). Status stays DONE.
Acceptance re-frozen 2026-12-26 (`/approve-stage 1 5 21`); the frozen set is the amended one.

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
  - **Tiers and markers:** `pytest.ini` selecting no opt-in tier by default; the opt-in tiers
    `integration`, `validation`, `docker` and `image` and the label `acceptance` registered;
    `tests/acceptance/<id>/`, `tests/characterization/<id>/` and `tests/contract/<id>/` created
    with a README each naming the acceptance-author as their only writer.
  - **Guards:** the default host tier cannot open a socket at all (not merely "the markers are
    deselected"), cannot start a `docker` process, and fails if it leaves a new file in the repo.
  - **Throwaway-stack harness:** a script and fixture that bring up a compose project with its own
    project name and output volume, and tear it down on pass and on failure; used by every
    stack-dependent stage and never pointed at the owner's stack. The two test files that today
    send work to whatever listens on `localhost:8001-8004` move onto it.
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
    provider is configured in CI (Q7); a per-OS dry-run step for the installer; `.coveragerc`; the
    host tier on Windows as well as Linux.
  - **Fixes:** the two tests that write `./orchestrator_output`; the Windows CRLF test; the
    assertion-free test; the GUI tier's silent `importorskip` skip; real retry behaviour including
    `allowed_methods`.
  - **Docs:** `docs/install.md` and `docs/security.md` filled; README's structural claims (module
    tree, test counts) corrected; CLAUDE.md's Commands section follows the new tiers.
- Out: every product-code defect (Stages 2 onward); repo-wide mypy; the rest of the docs pass
  (Stage 19b); digest pinning of base images and action SHAs, and removing compilers and pytest
  from the runtime images (Stage 18, which builds on this stage's per-service pins).

## Exit criteria
- `python3 -m pytest` with no arguments, run with the owner's stack up, opens no socket (asserted
  by a `socket` guard that fails the test session on connect, even when the code under test
  swallows the error), starts no `docker` process, creates no job folder and leaves
  `git status --porcelain` clean with no new `./orchestrator_output` entry.
- `python3 -m pytest -m validation`, `-m integration`, `-m docker` and `-m image` each select only
  their own tier; `-m "not integration"` selects none of the opt-in tiers.
- The host tier passes on this Windows host and on Linux (CI runs both), with no assertion-free
  test; the `gui-tier` and `chemistry` CI jobs fail when any test in their tier skips
  (`--fail-on-skip`), so a broken image cannot turn a tier green.
- The throwaway-stack harness brings a stack up and down, under its own project name and volume,
  in a test that asserts every docker command it ran named its own project and that the owner's
  containers keep their ids and start times; teardown runs on a failing test too (proven by a
  deliberately failing inner session).
- Every image builds from the split base (tag `stage1`); `pip install --require-hashes` succeeds
  per image; `rcsb-downloader`, `moldina-runner` and the UI image are no larger than the recorded
  `latest` sizes (1 989 096 923, 2 007 084 130 and 2 198 038 204 bytes); each image's `pip freeze`
  is a subset of `requirements/base.txt` plus its own lock file; no chemistry package is in those
  three; pdb2pqr and PROPKA import in `protein-preparer`, Dimorphite-DL in `ligand-preparer`.
- `pre-commit run --all-files` passes with `ruff` installed by the hook itself; `mypy` reports on
  the two named packages in CI, and its baseline count is recorded in `pyproject.toml` as
  `[tool.stage-baselines] mypy_errors = <n>`; `tools/ratchet.py check` fails
  when the ruff baseline or `.importlinter`'s `ignore_imports` count grows against a base commit
  (proven by a deliberate increase in a temporary repository), and CI runs it on every push and
  pull request.
- `tools/mutate.sh` runs `mutmut` on a named file and reports surviving mutants (one proven run
  on `common/http_retry.py`, recorded in the close report).
- `tools/check_contracts.py` validates a sample schema and example pair and exits non-zero on a
  mismatch, naming the file and the failing JSON pointer; the `contracts` CI job runs it.
- `tools/ci_guard.py` fails when a workflow configures a paid LLM provider or passes an LLM API
  key secret, and CI runs it.
- `docs/install.md` covers the three installer platforms, the compose install and the native-run env
  vars (`MCP_SERVER_THREADS`, `MCP_HEALTH_RESERVE_THREADS`, `MOLDINA_WSL_DISTRO`, `MOLDINA_PATH`,
  the `MCP_*_URL` set); `docs/security.md` lists every open security surface with the stage that
  closes it, including SEC-02's unconfined path arguments (open until Stage 17).
- `lint-imports`: 7 kept, 0 broken, at most 7 ignored (none added by this stage).
- Smaller fixes: `build-installer.yml` runs each built binary with `--dry-run` before upload;
  `.coveragerc` exists and `pytest.ini` has no `--disable-warnings`; `tests/test_http_retry.py`
  drives one request through urllib3's retry loop per session, and the LLM session's
  `allowed_methods` contains `POST`; README's module tree lists every top-level package and
  `tools/`, and it states no test count; CLAUDE.md's Commands name the four opt-in tiers and the
  harness CLI; GLOSSARY.md defines "Throwaway stack".

## Real-data example
With the owner's compose stack running: `python3 -m pytest -q` finishes green while
`docker compose -p <owner's project> ps` shows unchanged container ids and uptimes and the owner's
`OUTPUT_BASE` has no new or modified entries; then
`python3 tools/stack_harness.py up --tag stage1` brings up its own stack,
`python3 tools/stack_harness.py health --project <printed name>` reports all four tool services
healthy, and `python3 tools/stack_harness.py down --project <printed name>` leaves no container,
network or volume of that project behind.

## Design
<!-- Written by /plan-stage. Ends with: Design approved YYYY-MM-DD (by /approve-stage). -->
### Approach
Facts checked on 2026-12-01 (G3): host tier `1 failed (R0-80), 1394 passed, 95 skipped,
11 deselected`; GUI tier in `mcp-docking-ui:latest` 214 passed, 0 skipped; chemistry files in
`mcp-ligand-preparer:latest` 102 passed, 1 skipped (`test_mcp_contract.py:234`, a parametrised
case for a tool with no required parameters). `test_real_docking.py` is marked `integration`, so
plain deselection would also drop it from the `real-docking` CI job. `docker-compose.yml` hard-codes
`container_name` and host ports, so a second project from the same file collides with the owner's
stack unless an override resets both. Every image today is ~2 GB because the base installs the
whole `requirements.txt`, chemistry included; nothing outside the two preparers imports rdkit,
meeko or gemmi, and only `ligand_preparer` calls `obabel`. ruff 0.17.6 with
`E4,E7,E9,F,B,I` finds 168 violations in 115 (file, rule) pairs across 73 files; mypy 2.4.1 finds
73 errors in 8 of the 30 files in `common/` and `services/llm_orchestrator/`. pdb2pqr 3.8.0,
PROPKA 3.5.1 and Dimorphite-DL 2.1.0 resolve together with rdkit 2026.9.1, meeko 0.8.0 and
gemmi 0.7.5 (uv dry resolve). Docker 29.9.2, Compose v5.6.1 on this host.

Slices, in build order; each is one test-first commit (`Stage: 1`):
1. **Tiers and selection.** `pytest.ini` registers the markers; a conftest hook deselects any test
   carrying an opt-in marker unless that marker's name appears in the `-m` expression. (A `-m` in
   `addopts` would not do: a later `-m "not integration"` replaces it and would let `validation`
   in.) `test_real_docking.py` moves from `integration` to `image`; the CI job adds `-m image`.
   `--disable-warnings` goes; the `[coverage:*]` sections move to `.coveragerc`.
2. **Guards** (active only when no opt-in tier is selected): the socket guard wraps
   `socket.socket.connect`/`connect_ex` and records every attempt, raising at the call and
   failing the session at `pytest_sessionfinish` even if the code under test caught the error;
   `socket.socketpair` stays allowed (asyncio's Windows event loop builds its self-pipe with a
   loopback socketpair). The docker guard wraps `subprocess.Popen` and refuses an argv whose
   program is `docker`/`docker.exe`. The repo-write guard snapshots untracked and ignored paths
   (a walk of the repo containing `tests/conftest.py`, including the inside of ignored folders such
   as `orchestrator_output/`, skipping `.git/` and `__pycache__/`) at session start and fails the
   session on any new entry. `--fail-on-skip` makes a session with any skip exit 1, listing them.
3. **Test fixes:** R0-40 (`output_base=str(tmp_path)`), R0-80 (`write_bytes`), R0-81 (the LLM
   smoke test asserts `check_health()` is true and fails, not skips, when configured but
   unreachable; it skips a paid provider unless `ALLOW_PAID_LLM=1`, Q7), R0-42 (assert
   `allowed_methods` contains `POST` for the LLM session, and one behavioural test per session
   that drives a request through urllib3's retry loop with `HTTPConnectionPool._make_request`
   patched to fail then succeed — no socket, so it runs under the guard), the
   `test_mcp_contract.py` parametrisation stops generating a case for tools with no required
   parameters (the skip carried no assertion; nothing is weakened); the second assertion-free
   test the spec scan finds, `test_docking_stop.py::test_clear_without_flag_is_a_noop`, gains a
   real assertion.
4. **Spec-test layout:** the three directories with their READMEs; `pytester` enabled in
   `tests/conftest.py` for the plugin tests.
5. **Harness:** `tools/stack_harness.py` (library + CLI) and the `throwaway_stack` fixture;
   `docker/compose.harness.yml` resets `container_name`, publishes each service on an ephemeral
   `127.0.0.1` port, and replaces the `./cache`, `./demo_output` and `./orchestrator_output` bind
   mounts with project-scoped named volumes. Images come from `DOCKING_IMAGE_TAG` (compose now
   reads `mcp-*:${DOCKING_IMAGE_TAG:-latest}`); the harness never builds, so it never retags an
   image the owner's stack uses. `test_docker_integration.py` and
   `test_docking_stop_integration.py` move to the `docker` tier and take their service URLs from
   the fixture.
6. **Split base and locks:** `requirements/*.in` → `requirements/*.txt` compiled with hashes by
   `tools/lock_requirements.sh` (uv in a throwaway `python:3.12-slim` container). Base installs
   `base.txt`; each service Dockerfile installs its own lock with `--require-hashes`; Dockerfiles
   take `ARG BASE_TAG=latest`. Preparer images keep every package they have today (no product
   behaviour change) and gain the three additions; the three other images lose the chemistry.
   The base's unhashed `pip install --upgrade pip setuptools wheel` goes; every `pip install` in a
   Dockerfile reads a hashed lock with `--require-hashes`.
   `docker_build.sh`/`.ps1` gain `--tag`. Root `requirements.txt` becomes the host development
   entry point (`-r requirements/base.txt -r requirements/dev.txt`).
7. **Lint and types:** `ruff.toml` (rule set `E4,E7,E9,F,B,I`; the baseline is its
   `[lint.per-file-ignores]` table, generated from today's violations by
   `tools/ratchet.py baseline`); pre-commit's `ruff` hook switches to `astral-sh/ruff-pre-commit`
   at `v0.17.6`; `pyproject.toml` carries `[tool.mypy]` (files: `common`,
   `services/llm_orchestrator`) and records the baseline count.
8. **Ratchet:** `tools/ratchet.py count|check --base <ref>` counts ruff per-file-ignore pairs and
   `.importlinter` `ignore_imports` lines at HEAD and at `<ref>` (via `git show`) and exits 1 when
   either grew.
9. **Contracts:** `tools/check_contracts.py [root]` following `docs/contracts/_template.md`'s
   layout: `contracts/<name>/<name>.v<N>.schema.json` (checked against the Draft 2020-12
   metaschema), producer examples `contracts/<name>/examples/*.json` validated against the highest
   version, consumer copies `tests/fixtures/contracts/<name>/*.json` validated against the version
   in `tests/fixtures/contracts/<name>/PINNED_VERSION`. An empty `contracts/` passes.
   `docs/contracts/_template.md`'s compatibility-policy line is updated to this pin location
   (consumer pins live with the consumer's fixtures, since both sides share one repository).
10. **Mutation:** `pyproject.toml` `[tool.mutmut]`; `tools/mutate.sh <file>...` copies the repo
    into a throwaway container from `mcp-docking-base:<tag>`, runs mutmut 3.9.0 there (mutmut 3
    needs `fork`, so not on the Windows host) and prints the survivors; nothing is written to the
    working tree.
11. **CI:** see Public interface.
12. **Docs:** `docs/install.md`, `docs/security.md`, README tree and counts, CLAUDE.md Commands,
    GLOSSARY entry "Throwaway stack", the stale `docs/reviews/` comment in `.gitignore`.

Decided here (delegated, reasons recorded): the opt-in selection is a conftest hook rather than
`addopts -m` (reason above); the harness never builds and images carry a tag variable, so building
this stage's images never retags the owner's `latest`; base apt packages stay as they are
(slimming is Stage 18); the two tests that target the owner's stack move to the harness now,
because the plan's live-validation decision forbids that target and the fixture exists in this
stage; uv over pip-tools for locking (one static binary in a throwaway container, hashes for every
published artifact of a pinned version, so Linux/amd64 and arm64 builds both verify).

### Public interface (used by the acceptance checks)
- **Markers** (`pytest.ini`, `--strict-markers`): `integration` (live: RCSB or an LLM),
  `validation` (redocking, Stage 5), `docker` (drives Docker from the host; throwaway stack and
  image checks), `image` (runs inside a service image), `acceptance` (label only), `slow`. An item
  with an opt-in marker (`integration`, `validation`, `docker`, `image`) is deselected unless the
  marker's name occurs in the `-m` expression.
- **Where it lives:** the selection hook, the three guards, `--fail-on-skip` and the
  `throwaway_stack` fixture are all reachable by loading `tests/conftest.py` as a plugin (defined
  there or imported by it); the repo-write guard watches the repository that `tests/conftest.py`
  sits in.
- **pytest options** (registered in `tests/conftest.py`): `--fail-on-skip`.
- **Retry tests:** each behavioural test in `tests/test_http_retry.py` calls
  `build_llm_retry_session` or `build_mcp_retry_session` in its own body (or through a helper in
  that file), not through a fixture.
- **Guard failures:** the session exits non-zero and the terminal summary names, per attempt, the
  test node id and the address (socket), the argv (docker) or the new path (repo write).
- **Harness, library** (`tools/stack_harness.py`):
  `ThrowawayStack(project: str | None = None, tag: str = "latest", services: Sequence[str] = TOOL_SERVICES, runner=subprocess.run)`
  with `.project` (always `dockingtest-<8 hex>` or a caller name with that prefix, else
  `ValueError`), `.up()` (raises `RuntimeError` when the project already has containers; waits for health),
  `.down()` (`docker compose -p <project> down -v --remove-orphans`), `.health(service) -> bool`
  (`curl -sf http://localhost:<port>/health` through `docker compose exec`),
  `.url(service) -> str` (`http://127.0.0.1:<published port>`), `.commands: list[list[str]]` (every
  argv run), and use as a context manager (entering it starts the stack; leaving it runs `down()`
  in `finally`). `TOOL_SERVICES =
  ("rcsb-downloader", "ligand-preparer", "protein-preparer", "moldina-runner")`.
- **Harness, CLI:** `python3 tools/stack_harness.py up [--project NAME] [--tag TAG] [--service S ...]`
  (prints the project name), `health --project NAME` (exit 0 only if every service is healthy),
  `down --project NAME`.
- **Harness, fixture:** `throwaway_stack` (session scope, `docker` tier; image tag from
  `DOCKING_IMAGE_TAG`, default `latest`) yields a started `ThrowawayStack` and sets the
  `MCP_*_URL` env vars to its `.url()`s for the session.
- **Compose:** `image: mcp-<service>:${DOCKING_IMAGE_TAG:-latest}`; `docker/compose.harness.yml`
  as the override.
- **Requirements:** `requirements/{base,ligand-preparer,protein-preparer,ui,dev}.in` and the
  compiled `.txt` beside each; every non-comment line of a `.txt` is `name==version` followed by at
  least one `--hash=sha256:`; `tools/lock_requirements.sh` regenerates them.
- **Build:** `./docker_build.sh [--tag TAG] [--service S] [--no-cache]` and
  `.\docker_build.ps1 -Tag TAG …`; every Dockerfile has `ARG BASE_TAG=latest`.
- **Ratchet** (works on the git repository of its current directory): `python3 tools/ratchet.py count` prints `ruff_baseline=<n> importlinter_ignores=<n>`;
  `check --base <ref>` exits 1 naming the count that grew; `baseline` rewrites `ruff.toml`'s
  per-file-ignores from a `ruff check --output-format json` report on stdin and refuses to add a
  pair that is not in the current table unless `--initial` is given.
- **Contracts:** `python3 tools/check_contracts.py [ROOT]` (ROOT default: repo root; reads
  `ROOT/contracts/` and `ROOT/tests/fixtures/contracts/`); exit 0 when all valid, 1 with one line
  per failure `<file>: <json pointer>: <message>`.
- **Mutation:** `tools/mutate.sh [--tag TAG] <file> ...` prints mutmut's results; exit 0 when it ran.
- **CI guard:** `python3 tools/ci_guard.py [WORKFLOW_DIR]` exits 1 when any workflow sets
  `LLM_PROVIDER` to anything other than `none` or `ollama`, or references a secret whose name
  contains `API_KEY`, `OPENAI` or `ANTHROPIC`.
- **CI jobs** (`.github/workflows/tests.yml`, `ci.yml`): `test` (matrix ubuntu + windows,
  `pip install --require-hashes -r requirements.txt`, plain `python -m pytest`), `gui-tier` and
  `chemistry` (built images, `--fail-on-skip`), `real-docking` (`-m image`), `lint`
  (`pre-commit run --all-files`), `types` (mypy, reporting, never fails the run), `ratchet`,
  `contracts`, `ci-guard`, plus the existing `architecture`, `secrets`, `accepted-push`;
  `build-installer.yml` runs each built binary with `--dry-run` before upload.

### Slices, ports and adapters touched (A4 category for each dependency)
No product port or adapter changes. Dependencies touched: Docker Engine and Compose (local
stand-in, used directly by the harness through a `runner` seam so the unit tests fake it); PyPI
(true external, reached only by the lock script and image builds, never by tests); GitHub Actions
(true external, configuration only).

### Level check (does this stage fire an A0 trigger?)
No. It adds no runtime, deployable or inbound adapter; `tools/` is development tooling outside the
import-linter root packages.

### Data shapes and contract changes
No interchange contract changes. New file formats owned by M4: the lock files, `ruff.toml`'s
baseline table, the contracts directory layout above (first used by Stage 2) and the
`PINNED_VERSION` file (one line, an integer). The compose `image:` change keeps `latest` as the
default, so the owner's `docker compose up` is unchanged.

### Files
- New: `requirements/*.in`, `requirements/*.txt`, `ruff.toml`, `pyproject.toml`, `.coveragerc`,
  `docker/compose.harness.yml`, `tools/stack_harness.py`, `tools/ratchet.py`,
  `tools/check_contracts.py`, `tools/ci_guard.py`, `tools/lock_requirements.sh`,
  `tools/mutate.sh`, `contracts/README.md`, `tests/acceptance/README.md`,
  `tests/characterization/README.md`, `tests/contract/README.md`, `tests/test_tiers_and_guards.py`,
  `tests/test_stack_harness.py`, `tests/test_ratchet.py`, `tests/test_check_contracts.py`,
  `tests/test_ci_guard.py`, `tests/test_requirements_locks.py`.
- Changed: `pytest.ini`, `ui_nice/pytest.ini` (markers), `tests/conftest.py`,
  `tests/test_llm_orchestrator.py`, `tests/test_ui_core_results_view.py`,
  `tests/test_llm_adapters.py`, `tests/test_http_retry.py`, `tests/test_mcp_contract.py`,
  `tests/test_real_docking.py`, `tests/test_docker_integration.py`,
  `tests/test_docking_stop_integration.py`, `requirements.txt`, `docker/*.Dockerfile`,
  `Dockerfile.ui`, `docker-compose.yml`, `docker_build.sh`, `docker_build.ps1`,
  `.pre-commit-config.yaml`, `.github/workflows/{tests,ci,build-installer}.yml`, `.gitignore`,
  `docs/install.md`, `docs/security.md`, `README.md`, `CLAUDE.md`, `GLOSSARY.md`,
  `docs/architecture.md` (M4 file list), `docs/contracts/_template.md` (pin location),
  `tests/test_docking_stop.py` (one assertion).

### Test seams (unit, contract/integration, live, evals)
- **Selection and guards — `pytester` inner sessions (host unit).** Catches: wrong deselection
  for each `-m` form, a connect that the code swallows, a socketpair wrongly blocked (real
  Windows event loop on this host), a docker argv slipping through, a new repo file, a skip under
  `--fail-on-skip`. Misses: a socket opened from a C extension that bypasses `socket.socket`
  (none in the host tier today).
- **Harness — fake `runner` (host unit).** Catches: a docker argv without `-p <own project>`, a
  missing `down` after an exception, a project name without the prefix, refusing an occupied
  project. Misses: whether Compose honours the `!reset`/`!override` tags — covered by the next seam.
- **Harness — real Docker (`docker` tier).** Up, health, down against `DOCKING_IMAGE_TAG`
  images, owner containers' ids and `StartedAt` compared before and after, and an inner failing
  session proving teardown. Misses: nothing in scope; costs ~1–2 min per run.
- **Locks — file parsing (host unit).** Catches an unpinned or unhashed line, a chemistry package
  in `base.in`/`ui.in`. Misses: whether the hashes match PyPI — the image builds catch that.
- **Images — `docker` tier.** `docker image inspect` sizes and `docker run --rm <image> pip
  freeze` against the locks; import checks for the additions. Misses: runtime behaviour of the
  added packages (Stages 2–3).
- **Ratchet — temporary git repository (host unit).** Catches growth in either count against a
  base commit, a missing base ref. Misses: the CI event's base selection — read in review.
- **Contracts and CI guard — temporary trees (host unit).** Catch a mismatching example, an
  invalid schema, a consumer copy against the wrong pinned version, a paid provider in a workflow.
- **Mutation — one real run (`docker` tier, at close).** Proves the wiring; its numbers go in the
  close report.
- No live LLM or eval tier is touched.

### Dependencies added (with reasons)
Pinned exactly; licences checked from PyPI metadata when the lock slice lands.
- Runtime, preparer images only: `pdb2pqr==3.8.0` and `propka==3.5.1` (protein-preparer),
  `dimorphite-dl==2.1.0` (ligand-preparer) — the owner's receptor and ligand pH decision; installed
  here so the size and packaging cost is known before Stage 2 (CF-12). Not imported until
  Stages 2–3.
- Development only (`requirements/dev.txt` or a container): `ruff==0.17.6` (via pre-commit repo),
  `mypy==2.4.1` with `types-requests` and `types-PyYAML`, `mutmut==3.9.0` (container only),
  `jsonschema==4.26.0` (contract checker; was in `requirements.txt` with no importer),
  `uv==0.13.10` (lock script, container only), `PyYAML` (already in the old `requirements.txt`;
  the host tier's CI-workflow checks read YAML). `pre-commit` 4.6.2 is already on the host.

### Risks and open questions
- Compose's `!reset`/`!override` tags need Compose ≥ 2.24; this host has v5.6.1, the CI runner's
  version is checked when the `docker`-tier job is first wired (it is not run in CI in this stage).
- A Windows CI runner may surface POSIX assumptions beyond R0-80; each one found is fixed in this
  stage if it is a test bug, or filed as an issue if it is a product bug.
- Building six `stage1` images adds ~8 GB on the host; the owner removes them after acceptance
  and rebuilds `latest` with `./docker_build.sh` when they choose (the owner's stack is never
  rebuilt or restarted by this stage).
- mypy and ruff numbers above are for the pinned versions; a version bump re-baselines in its own
  commit.
- Open questions: none.

Design approved 2026-12-01 (owner, /approve-stage 1; no requested changes).

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/1/`
- Characterisation: not needed (this stage changes no product code)
- Port contract suite: not needed
- Eval set: not needed

## Close report
<!-- Written by /close-stage. -->
## Close report (2026-12-01)

**Delivered:** see "Delivered" below. In short: opt-in test tiers with three default-tier guards,
a throwaway-stack harness the live tests now run in, a split base with hashed per-image locks
(lean images ~0.5 GB smaller), ruff with a 106-pair baseline, scoped mypy (71), a lint ratchet,
a contract checker, a CI guard, containerised mutation testing, and CI on Linux and Windows.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `1586 passed, 95 skipped, 37 deselected` (host; the 95 skips are the chemistry and GUI files, which run in their images) ·
GUI tier in `mcp-docking-ui:stage1` with `--fail-on-skip` → `214 passed` · chemistry tier in
`mcp-ligand-preparer:stage1` with `--fail-on-skip` → `103 passed` · real dock (`-m image`, ligand-preparer image) → `2 passed` ·
spec tests: hermetic acceptance checks run inside the host tier above (114 of 138, all passed);
`DOCKING_IMAGE_TAG=stage1 python3 -m pytest tests/acceptance/1 -m docker` → `24 passed`;
no characterisation, contract or eval sets (not needed) · spec files unchanged since approval:
`git diff stage-1-start..HEAD -- tests/acceptance/1 … docs/stages/1/acceptance.md` is empty ·
lint: `pre-commit run --all-files` → every hook Passed (ruff 0.17.6 from its own repo) ·
types: mypy 2.4.1 (`requirements.txt` installed in a container) → `Found 71 errors in 8 files
(checked 30 source files)`, equal to `[tool.stage-baselines] mypy_errors = 71` ·
architecture: `lint-imports --no-cache` → `Contracts: 7 kept, 0 broken.` (1 + 6 ignored imports).

**Mutation testing:**
- Proven run: `tools/mutate.sh --tag stage1 common/http_retry.py` → 63/69 killed (91%) after three
  tests added for the first run's real gaps (13 survivors → 6). The 6 left are equivalent:
  `x_build_llm_retry_session__mutmut_5`, `_9` (`status=None` or dropped: `total` caps the count),
  `_13` (`raise_on_status=None`, falsy like `False`), `x_build_mcp_retry_session__mutmut_7`, `_13`,
  `_16` (`raise_on_status` variants: with `status=0` no status retry is ever exhausted).
- Changed files of the stage (`tools/ratchet.py`, `check_contracts.py`, `ci_guard.py`,
  `stack_harness.py`, `tests/suite_plugin.py`): 1181 mutants, 183 killed, 54 survived, 21
  suspicious, 923 "no tests". **Not a valid score**, so none is claimed: mutmut 3 does not attribute
  the tools (driven by subprocess or loaded by file path) or the plugin's configure-time guard
  code. Checked by hand: the survivor `if allowed():` (inverted socket guard) fails two of my guard
  tests. The run's survivors are listed in [mutation-close.txt](mutation-close.txt); a runner that
  attributes them is a Future Work row.

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| HEM cannot be prepared: RDKit rejects the RCSB ideal SDF (`Explicit valence for atom # 13 O, 2`); reported as `failed`, no false success. Stage 3's real-data example assumes HEM prepares | `services/ligand_preparer` (SDF read with sanitization) | The live Stop test docked 7 of 8 ligands; reproduced in a throwaway stack and in `mcp-ligand-preparer:latest` (same result, so not a Stage 1 regression) | Defer to Stage 3's design: support metal-containing ligands, or reject them with a clear error and change the example | `.scratch/stage1-findings/issues/01-hem-fails-rdkit-sanitization.md` |
| mutmut 3 cannot score `tools/` or the pytest plugin | `tools/mutate.sh`, `pyproject.toml [tool.mutmut]` | 923 "no tests"; a survivor shown killed by hand | Defer: only needed when a stage changes those files | Future Work row "Mutation testing that attributes `tools/*.py` …" |
| `paths_to_mutate` and `tests_dir` are deprecated names in mutmut 3.9.0 (`source_paths`, `pytest_add_cli_args_test_selection`) | `pyproject.toml` | mutmut's UserWarning on every run | Leave: the frozen check A26 reads `paths_to_mutate`, and the old names still work; rename with an `/amend-acceptance` when mutmut drops them | This report |
| PROPKA is LGPL-2.1 (the other additions are BSD, Apache-2.0, MIT or CC0) | `requirements/protein-preparer.in` | Package metadata in `mcp-protein-preparer:stage1` | Leave: installed unmodified from PyPI and imported; the owner may want it noted for distribution | This report |
| The host's own Python has pytest 8.4.2, the lock pins 9.2.0 | host | `python3 -m pytest` header | Leave: CI and every image use the lock; `pip install --require-hashes -r requirements.txt` aligns the host (verified with `--dry-run`, every hash checked on Windows) | This report |
| CI has not run on this stage's commits | `.github/workflows/*` | Pushing waits for acceptance (G1) | Owner: check the first CI run after `/accept-stage` (rows A8, A11, A24, A34) | Run sheet |

**3. Docs updated:** `docs/install.md`, `docs/security.md` (both from templates), `README.md`
(tree, test section, step 6), `CLAUDE.md` (Stack, Commands, notes), `docs/DOCKER_DEPLOYMENT.md`
(test, GUI, real-dock, CI and troubleshooting sections), `docs/architecture.md` (tools/ row,
ratchet), `docs/contracts/_template.md` (pin location), `contracts/README.md`, the three spec-folder
READMEs · pre-existing drift fixed: `docs/INSTALLATION.md` and `QUICK_START.md` (marker behaviour),
`Moldina/README.md` (real-dock command), `.gitignore` (stale `docs/reviews/` comment), README's
`SERVICE_HOST` step · GLOSSARY: **Throwaway stack**.

Decisions taken during the build (delegated; reasons here):
- The real-dock test runs in the ligand-preparer image with `MOLDINA_PATH=/workspace/Moldina/moldina`:
  it converts poses with RDKit, which the lean moldina-runner image no longer has (the exit
  criterion), and the binary is the same file on the same base (verified: `--help` runs, no
  missing libraries).
- The two live test files run inside the throwaway stack's `script-runner` (they need the stack's
  volumes, not just its ports); outside it they skip, so they can no longer reach the owner's ports.
- The base image creates `/app/orchestrator_output` and `/app/demo_output` owned by `appuser`, so a
  fresh named volume there is writable; bind mounts are unaffected.
- `DOCKING_REPO_WRITE_GUARD=off` switches off the repo-write guard only, for mutmut's own copy;
  coverage output (`.coverage`, `.coverage.*`, `htmlcov/`) is not counted as a leftover.
- The root READMEs of the three spec folders were written by the builder with the file tool: the
  acceptance-author's hook allows it only inside `<id>/` folders, and the READMEs are not spec tests.

**4. Acceptance run sheet** (manual rows; the agent ran each first):

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| A4 | Exit code 0; same container ids, none restarted; no new or modified entry in `orchestrator_output/`; `git status --porcelain` shows the same output as before the run | Exit 0 (`1585 passed`). The six `mcp-*` containers: identical ids and `StartedAt` (08:07:05Z). `orchestrator_output/` entries identical; only the folder's own mtime changed, because frozen check A3 creates and removes a probe job folder there. `git status --porcelain` identical. One unrelated container (`ai-knowledge-pipeline` project) was replaced by its own project during the run |
| A8 | Host run exits 0; the `test` job is green on both its ubuntu and windows legs; … | Host (Windows) exit 0. CI not run yet (push follows acceptance): **owner, check both legs** |
| A11 | `gui-tier` and `chemistry` jobs green, their logs show 0 skipped | Same commands run locally in the `stage1` images: 214 passed and 103 passed, 0 skipped. CI: **owner, check** |
| A16 | … the build script exits 0 and `docker image ls "mcp-*:stage1"` lists six images | `./docker_build.sh --tag stage1` → `Successful: 6`, `Failed: 0`; six `stage1` images listed |
| A23 | the manual run exits 0 with every hook "Passed" | `pre-commit run --all-files` → every hook Passed; ruff was installed by the hook (the host's own ruff is not used by it) |
| A24 | … the job log's "Found N errors" equals `mypy_errors` | Locally in a container with the locks: `Found 71 errors in 8 files`, equals 71. CI log: **owner, check** |
| A26 | … the close report records killed/survived counts and lists the survivors | Recorded above (63/69; 6 equivalent, listed) |
| A29 | … the commands in it run as written | `./docker_build.sh --tag stage1`, `python installer/install.py --dry-run`, the harness CLI and `pip install --dry-run --require-hashes -r requirements.txt` ran as written. Not run: `docker compose up -d` from this checkout, because the fixed container names would collide with the owner's running stack (the owner's own stack is that install) |
| A31 | `ratchet.py count` … `importlinter_ignores=7`; lint-imports prints `Contracts: 7 kept, 0 broken.` and 7 ignored imports | `ruff_baseline=106 importlinter_ignores=7`; `Contracts: 7 kept, 0 broken.` with 1 + 6 ignored imports (needs `--no-cache` on the read-only mount) |
| A34 | … the run's logs show the dry-run output on every leg | Workflow step present; locally `python installer/install.py --dry-run` prints the four `[DRY RUN]` lines. The `build-installer` workflow runs on a tag or a manual trigger: **owner, check on the next run** |

Executable acceptance tests: hermetic within the host run above (all passed) and
`DOCKING_IMAGE_TAG=stage1 python3 -m pytest tests/acceptance/1 -m docker` → `24 passed, 114 deselected` ·
acceptance files unchanged since approval: yes.

**5. Real-data example:** `python3 -m pytest -q` with the owner's stack up (A4 above), then:
```
$ python3 tools/stack_harness.py up --tag stage1
dockingtest-185e445c
$ python3 tools/stack_harness.py health --project dockingtest-185e445c
ligand-preparer: healthy
moldina-runner: healthy
protein-preparer: healthy
rcsb-downloader: healthy
$ docker compose -p dockingtest-185e445c ps --format '{{.Service}} {{.Ports}} {{.Status}}'
ligand-preparer 127.0.0.1:61817->8002/tcp Up 53 seconds (healthy)
moldina-runner 127.0.0.1:61783->8004/tcp Up 56 seconds (healthy)
protein-preparer 127.0.0.1:61780->8003/tcp Up 57 seconds (healthy)
rcsb-downloader 127.0.0.1:61792->8001/tcp Up 54 seconds (healthy)
$ python3 tools/stack_harness.py down --project dockingtest-185e445c
left: 0 containers, 0 volumes, 0 networks
owner's mcp-* containers: StartedAt 2026-12-01T08:07:05Z (unchanged)
```
The live tests inside a throwaway stack: `-m docker` on `test_docker_integration.py` and
`test_docking_stop_integration.py` → `2 passed` (inside: 8 passed, a real dock and Stop after 0.4 s).

**6. Secrets scan:** gitleaks (pre-commit's binary) `detect --log-opts="stage-1-start..HEAD"` →
`18 commits scanned … no leaks found`; the diff grep finds prose and identifiers only;
`.gitignore` covers `.env`, `.env.*`, `*.pem`, `*.key` → clean.

**7. Commits in this stage:** see the list in the hand-over (`git log --oneline stage-1-start..HEAD`).

### Re-close after acceptance findings (2026-12-01)
- **F1 (needs Python ≥ 3.12):** fixed test-first in `17211ed`. `pytest_configure` checks the
  interpreter before anything else and stops with a usage error (exit 4). Regression tests:
  `tests/test_tiers_and_guards.py::TestPythonVersion` (the message, the passing versions, and a
  whole session on a simulated 3.10 stopping before collection). Real check on a genuine Python 3.10:
  ```
  $ docker run --rm -v "$PWD:/w:ro" -w /w python:3.10-slim sh -c "pip install -q pytest==8.4.1; python -m pytest -q -p no:cacheprovider"
  ERROR: This test suite needs Python 3.12 or newer; this is Python 3.10.22. Use a 3.12 environment with the locked packages: `python3.12 -m venv .venv && . .venv/bin/activate && pip install --require-hashes -r requirements.txt` (docs/install.md).
  exit=4
  ```
  `docs/install.md` states the requirement and the virtual environment.
- Full suite: `python3 -m pytest -q -p no:cacheprovider` → `1589 passed, 95 skipped, 37 deselected`;
  Docker-tier harness checks (they start inner sessions through the changed plugin):
  `4 passed`; spec files unchanged since approval; `pre-commit run --all-files` → every hook Passed;
  gitleaks over `stage-1-start..HEAD` → no leaks. Mutation: the changed file is
  `tests/suite_plugin.py`, which mutmut cannot score (see above); not rerun.
- Unfixed issues: none new.

Status: DONE (2026-12-02), accepted 2026-12-02

## Acceptance findings

### Acceptance findings (2026-12-01)
- F1 — needs Python ≥ 3.12 (owner). Run from WSL with Python 3.10.12, `python3 -m pytest -q` stopped
  with six import errors during collection (`tomllib` missing, an old system `jsonschema`, a
  `typing_extensions`/pydantic mismatch) instead of saying what is wrong. Expected: a run on an
  interpreter older than 3.12 stops at once with one clear message naming the version found, the
  version needed and how to get the locked environment.
  Fixed in `17211ed` (see the re-close note in the close report).

## Delivered
Stage 1 made the suite evidence and laid the infrastructure later stages assume. A plain `pytest`
now selects only the host tier (`integration`, `validation`, `docker` and `image` run only when
`-m` names them) and fails on any socket connect, `docker` process or new file in the repository,
even when the code swallows the error; `--fail-on-skip` keeps the image tiers honest. A
throwaway-stack harness (`tools/stack_harness.py`, compose project `dockingtest-<id>`) gives
stack-dependent tests their own containers, ports and volumes, and the two live test files moved
onto it. The base image was split: every image installs only its own hashed lock, the chemistry
stack (with pdb2pqr, PROPKA and Dimorphite-DL for Stages 2–3) lives only in the preparers, and the
other three images shrank by about 0.5 GB each; images carry a tag so a build never replaces the
running stack's. ruff (baseline of 106 pairs), scoped mypy (71 errors, reporting), the lint
ratchet, a contract checker, a CI guard against paid LLM providers and containerised mutation
testing landed with their CI jobs, and the host tier now runs on Linux and Windows. The R0 test
findings (R0-10, R0-40, R0-42, R0-49, R0-80, R0-81, R0-82, R0-84) and R0-95 are closed;
`docs/install.md` and `docs/security.md` are written.
