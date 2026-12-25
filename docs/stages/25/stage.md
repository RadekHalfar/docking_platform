# Stage 25 - M4 hardening (the Q6 guards, the ratchet, the installer under WSL, mutation over the image tiers)

Status: IN PROGRESS (2026-12-25)
Batch: 23 24 25 → review R13
Design approved 2026-12-24 (`/approve-stage 23 24 25 [stop-after=23]`; no owner notes beyond the stop: the forks as settled 2026-12-24 in Working notes)

Kind: **tooling** · Module: M4 · Closes: R12-18, R12-19, R12-20, R12-21, R12-23, R12-25, R12-40,
R10-19 (carried), R1-12, R1-19, R10-50, R11-25; issues `.scratch/r12-findings/issues/05`,
`.scratch/r9-findings/issues/01`, `.scratch/stage19b-findings/issues/02`

## Goal
Close the gaps review R12 found in M4 (entry points and tooling) that need a planned stage, so
that M4 can be declared done (`docs/reviews/R12-2026-12-24.md`, verdict): Q6's guards and ratchet
hold for every route R12 demonstrated, the installer refuses to install a second Docker engine
under WSL, and mutation testing can reach the image tiers and the spec tests.

## Scope
- In (owner decisions of 2026-12-24, each as R12 recommended):
  - R12-18 with R1-12: the default tier's guards see every in-process route R12 demonstrated (UDP,
    `os.system`, `docker` anywhere in a shell string, an asyncio connect on Windows) and an in-place
    rewrite or truncation of a repo file. The guard names the test that wrote, where it can tell.
    Child processes stay out of reach of any in-process guard, and `tests/suite_plugin.py` says so.
  - R12-19 with R1-19: the ratchet counts every suppression kind and compares sets, not totals.
  - R12-20: the installer detects WSL. With no `docker` on PATH there, it refuses with advice to
    turn on Docker Desktop's WSL integration, and installs nothing.
  - R12-40 (folded in): one host seam in the installer: one injection style, one Docker probe,
    the Docker Desktop path built once, and a `--dry-run` that prints the steps `main` runs.
  - R12-21 with R10-50, R11-25 and the Future Work rows "mutation testing that attributes
    `tools/*.py`", "mutation testing of the chemistry modules" and `--acceptance <id>`: one tier
    manifest read by the docs/CI check and `tools/mutate.sh`, so mutation can run in an image
    tier's test image and over a stage's spec tests; and one import style for `tools/`.
  - R12-23, R12-25 (folded in): the tool installs outside the hashed locks get a hashed lock
    (`requirements/tools.in`), the lock script's image is pinned by digest, and the CI `secrets`
    job pins its gitleaks version.
  - R10-19 (folded in): history tags (stage ids, review ids, "used to" history) stripped from the
    pages R10 named, except `docs/security.md`'s SEC traceability rows. `DOCKING_PARAMETERS.md`'s
    "Stage 1…5" headings become GLOSSARY's **Steps**, with every anchor that points at them.
  - Issues folded in, each small and in this stage's files: the GUI tier loads the spec gate
    (`.scratch/r12-findings/issues/05`, the tier manifest owns that command); the base test image
    gets `jsonschema` (`.scratch/r9-findings/issues/01`, needed so `--acceptance` can run spec
    tests there); `tools/build_status_page.py` parses its arguments (`.scratch/stage19b-findings/issues/02`,
    with the `tools/` import style).
- Out:
  - product code in M1, M2 and M3 (Stages 23 and 24)
  - the compose hardening (R12-22, R11-20, R10-20's resource half, r6-08), which stays a Future Work row
  - pinning pre-commit hook repos by SHA: Stage 1's frozen check requires `rev == "v0.17.6"`
  - R12-41 (`tools/redocking_run.py`'s own URL table)
  - the installer's Docker Desktop signature and the Mac re-download (`.scratch/r12-findings/issues/01`, `02`)

## Exit criteria
1. **Network guard (R12-18).** In a default-tier session, each of these fails the session even
   when the test swallows the error, and the report names the test's node id:
   - a UDP `sendto` to `127.0.0.1`
   - `os.system("docker version")`
   - `subprocess.run("echo hi && docker ps", shell=True)`
   - `sh -c "docker version"`
   - `asyncio.open_connection("127.0.0.1", <port>)`, on Windows and on Linux

   Everything Stage 1's guard checks already allow still passes: `socketpair`, `asyncio.run` of a
   coroutine that opens no connection, a Python child process, the `-m integration` tier, and nested
   in-process pytest sessions. The patched `socket.socket.connect` stays in place, because Stage 22's
   frozen check reads its module.
2. **Repo-write guard (R12-18, R1-12).** Each of these fails the session and names the file:
   - rewriting a tracked file in place with the same name (for example `ruff.toml`)
   - truncating a tracked file
   - creating a new file

   An in-process write also names the test that made it. A write by a child process names the
   file only, and the docstring says so. Files under `tmp_path`, a file created and removed in the
   same session, `.coverage*` and `.git/` still pass. No unit test writes a probe into the live
   `orchestrator_output/` folder.
3. **Ratchet (R12-19, R1-19).** `tools/ratchet.py check --base <ref>` exits 1 and names the kind
   for each of these changes against the base:
   - a new `# noqa` in a file, or a new code on an existing `# noqa`
   - a new `# type: ignore`
   - a `[lint] ignore`, `extend-ignore`, `exclude` or `extend-exclude` entry that is new
   - a rule family removed from `select`
   - `ruff.toml` or `.importlinter` deleted
   - a one-line `ignore_imports = a -> b`
   - `allow_indirect_imports` turned on
   - an import-linter contract removed
   - one `(file, rule)` pair swapped for another: the totals stay the same, but the set grew

   A shrink or an unrelated change exits 0. `count`'s first two keys stay
   `ruff_baseline=N importlinter_ignores=N`, adjacent and in that order; new keys follow them.
4. **WSL (R12-20).**
   - On a WSL host (the kernel release names `microsoft`) with no `docker` on PATH, `installer/install.py`:
     - exits non-zero
     - names Docker Desktop's WSL integration in its message
     - runs no `sudo`, downloads nothing and starts no daemon
   - On a WSL host where `docker` answers, it carries on as on Linux.
   - `docs/install.md` has a WSL line.
   - The probe is a seam the installer test world can drive.
5. **Installer seam (R12-40).**
   - Process, network, clock and platform access in `installer/install.py` goes through one host
     object that `main` takes.
   - `tests/harness.installer_world` builds a fake host instead of patching module attributes:
     none of its `harness-ok` monkeypatch lines is left.
   - One function answers "is Docker usable, and if not why". `docker_problem(os_name, *, run=None, which=None)`
     keeps its frozen signature and answers.
   - The Docker Desktop path is built in one place.
   - `--dry-run` prints the steps in the order `main` runs them, derived from the same step list.
   - Stage 19's frozen checks stay green unchanged.
6. **Tier manifest (R12-21).**
   - `tools/tiers.py` holds, for each image tier (`gui`, `chemistry`, `receptor`, `real-dock`), its
     test image, its pytest arguments and its file list.
   - A host-tier check fails when CI `tests.yml`'s job, CLAUDE.md's tier bullet or
     `docs/DOCKER_DEPLOYMENT.md` lists a different file set for a tier.
   - CI and the docs keep literal paths and the job order (gui-tier, chemistry, receptor-chemistry):
     Stages 1, 2, 3, 5 and 18's frozen checks read them.
   - The GUI tier's command loads the root `conftest.py`, and so the spec gate (issue r12-05).
7. **Mutation over the tiers (R12-21).**
   - `tools/mutate.sh --tag T --tier chemistry <file>` runs mutmut in `mcp-ligand-preparer-test:T`
     with that tier's test files. `--tier receptor` and `--tier gui` work the same way, each in its
     own image.
   - `--acceptance <id>` adds that stage's spec folders (acceptance, characterization, contract).
   - With neither option, the command and image stay what Stage 18's frozen check pins:
     `mcp-docking-base-test:T`, host tier, no spec tests.
   - Real run: `--tier chemistry` over `services/ligand_preparer/chemistry.py` reports fewer "no
     tests" mutants than the host-tier run over the same file, and both numbers go in the close
     report.
8. **One import style for `tools/` (R12-21).**
   - `tools/` is a regular package, and every test imports its modules as `tools.<name>`.
   - Frozen spec helpers that load a tool by path are rewired (P-1.10, footer `Rewire: 25`).
   - `tools/mutate.sh --tag T tools/ratchet.py` finishes with mutants attributed to tests: no
     "trampoline hits but none match" stop, and no mutant of `cmd_check` reported as "no tests".
   - `tools/build_status_page.py --help` prints usage and writes nothing.
9. **Locks (R12-23, R12-25).**
   - `requirements/tools.in` is compiled into a hashed `requirements/tools.txt` (import-linter,
     mutmut, uv).
   - CI's import-linter install, `mutate.sh`'s mutmut install and `lock_requirements.sh`'s uv
     install all use `--require-hashes`.
   - `lock_requirements.sh` runs in `python:3.12-slim` by digest.
   - The CI `secrets` job sets `GITLEAKS_VERSION` to the version pre-commit pins.
   - The base test image has `jsonschema`, so `tests/contract/14` and `tools/check_contracts.py`
     run in it.
10. **Docs (R10-19).**
    - None of these pages carries a stage id, review id or `.scratch/` pointer: the contract
      changelogs, `LIGAND_PREPARATION.md`, `PROTEIN_PREPARATION.md`, `docs/benchmarks/redocking.md`
      and `DOCKING_PARAMETERS.md`. `docs/security.md` keeps its SEC rows' "Stage N", which Stages 1,
      16 and 17's frozen checks pin; it loses the rest. The owner settled what "the rest" covers
      (2026-12-24): the intro's pointer to the R0 baseline report and the `R7 S-1` row both lose
      their review ids, so only `SEC-NN` rows carry a stage id.
    - `DOCKING_PARAMETERS.md`'s headings read "Step 1: …" to "Step 5: …".
    - A host-tier check resolves every `#anchor` link between the repo's Markdown pages, the ten
      links into those headings included. The research's "three already broken" did not hold:
      the acceptance-author's checker finds none broken at `3e84d03`.

## Real-data example
On the owner's Windows host, from a fresh `./docker_build.sh --tag s25 --test`:
`tools/mutate.sh --tag s25 --tier chemistry --acceptance 3 services/ligand_preparer/chemistry.py`
reports killed and survived mutants where the host tier reported "no tests". The full host suite is
green with the new guards. In a WSL distro with Docker Desktop's integration off,
`python3 installer/install.py` prints the advice and installs nothing; with integration on, it
carries on.

## Design
Batch contract only (P-2.4): the detailed design (slices, seams, files, risks) is written when the
stage starts, against the code as it then is. Researched 2026-12-24 against `3e84d03`.

### What the code does today
- **Guards** (`tests/suite_plugin.py`):
  - `_Guards.install` (:171-210) patches `socket.socket.connect`, `connect_ex`, `socketpair` and
    `subprocess.Popen._execute_child`.
  - The docker test reads only the first word of a shell string (`_program`, `shlex.split`, :150).
  - The repo-write guard compares path names only (`repo_entries`, :131-147) and skips `.git`.
  - Guards run only when no tier is selected; nested in-process sessions increment `_SUSPENDED`.
- **Audit events** (checked in the Python 3.12.1 binaries):
  - `_socket` raises `socket.connect`, `socket.sendto`, `socket.bind`, `socket.__new__` and
    `socket.getaddrinfo`.
  - `_overlapped` raises none of them, so the Proactor `ConnectEx` route is **not** seen by
    `socket.connect`. R12's "the audit hook catches the asyncio route" does not hold. The owner
    settled this (2026-12-24): the Windows asyncio route gets its own guard **alongside** the audit
    hook, rather than the hook being trusted to cover it. Which one - a `socket.getaddrinfo` event,
    or a patch on the proactor's connect - the detailed design picks, against whichever covers the
    route without reddening the allowed calls of EC1's second half.
  - An audit hook cannot be removed, so it is installed once per process and asks the innermost
    active guard set.
- **Ratchet** (`tools/ratchet.py`):
  - `count_ruff_pairs` (:34) and `count_import_ignores` (indented lines only, :41-55).
  - `cmd_check` compares totals (:91-111).
  - Stage 1's frozen check parses `ruff_baseline=(\d+)\s+importlinter_ignores=(\d+)`. Its fixture
    repos hold no `.py` files.
- **Installer** (`installer/install.py`):
  - `detect_os` (:62-69) maps WSL to `linux`.
  - There are three Docker probes: `is_docker_installed` (:72), `docker_problem` (:87-114) and
    `is_docker_running` (:117).
  - The Docker Desktop path is built at :81 and again at :261-267.
  - `_print_dry_run` (:480-486) has drifted from `main` (:489-578).
  - `harness.installer_world` (`tests/harness/__init__.py:375-402`) patches six modules,
    `detect_os`, the temp dirs and `ProgramFiles` (7 `harness-ok` lines). Because it replaces
    `detect_os`, a WSL probe placed inside `detect_os` would be invisible to the tests; it must be
    its own seam.
- **Mutation** (`tools/mutate.sh`):
  - It takes only `--tag` and the files.
  - It runs in `mcp-docking-base-test:${TAG}` with `--ignore=tests/acceptance` from `pyproject.toml`.
  - Tools loaded with `spec_from_file_location` cannot be attributed:
    - `tests/test_ratchet.py`, `test_ci_guard.py` and `test_build_status_page.py`
    - `tests/suite_plugin.py:303`
    - `tests/validation/test_redocking.py:49`
    - frozen: `tests/acceptance/1/stage1_support.py:121-128`, `5/stage5_support.py:103` and
      `21/stage21_support.py:127`
  - `tools/` has no `__init__.py`.
- **Tier lists** are written out by hand in `.github/workflows/tests.yml` (`gui-tier` :43-66,
  `chemistry` :69-92, `receptor-chemistry` :97-116, `real-docking` :120-135), in CLAUDE.md's tier
  bullets and in `docs/DOCKER_DEPLOYMENT.md` (~:432-447, :641, :742-752).
- **Locks:**
  - `ci.yml:25` runs `pip install import-linter==2.15` with no hashes.
  - `mutate.sh:39` installs mutmut the same way.
  - `lock_requirements.sh` uses `python:3.12-slim` by tag plus `uv==0.13.10`.
  - The `secrets` job (`ci.yml:96-110`) sets no `GITLEAKS_VERSION`.
  - `docker/base.Dockerfile:8` already pins `python:3.12-slim@sha256:5b5fe805…`.

### Public interface (used by the acceptance checks)
- **`tests/suite_plugin.py`:**
  - Unchanged: the `pytest_*` hooks that `tests/conftest.py` imports, `--fail-on-skip`,
    `DOCKING_REPO_WRITE_GUARD=off`, the "test-suite guards" terminal section, and `GuardViolation`.
  - New behaviour per exit criteria 1-2. The checks drive it as Stage 1's do: an inner pytest
    process over a generated project (`stage1_support.run_inner` / `make_inner_project`, or the
    acceptance-author's own helper in the spec folder).
- **`tools/ratchet.py`:**
  - `count`, `check --base <ref>` and `baseline [--initial]` (stdin: ruff JSON).
  - `count` prints `ruff_baseline=N importlinter_ignores=N`, then further `key=N` pairs.
  - `check` exit codes: 0 when no kind grew; 1 when a kind grew, naming it; 2 for an unknown ref.
- **`installer/install.py`:**
  - `main(argv=None, *, host=None)`.
  - The host object provides `run`, `which`, `popen`, `urlopen`/`urlretrieve`, `sleep`/`time`,
    `system`/`machine`, `environ`, `read_text` (for the WSL probe) and `temp_dir`.
  - `docker_problem(os_name, *, run=None, which=None) -> str | None` is unchanged.
  - New: `is_wsl(host) -> bool`.
  - Harness:
    - `tests/harness.installer_world(monkeypatch, root, *, os_name, machine, run, which, downloads, wsl=False)`
      keeps today's keywords and adds `wsl`.
    - `tests/installer_fakes.World` gains the host methods.
- **`tools/tiers.py`:**
  - `TIERS: dict[str, Tier]`, where `Tier` has `name`, `image` (the `mcp-*-test` name without a
    tag), `pytest_args` (a tuple) and `files` (a tuple).
  - `command(tier, tag) -> list[str]`, the `docker run` argv.
  - CLI: `python3 tools/tiers.py files <tier>` and `python3 tools/tiers.py command <tier> --tag T`.
- **`tools/mutate.sh`:**
  - `tools/mutate.sh --tag T [--tier gui|chemistry|receptor] [--acceptance <id>]... <file>...`
  - It makes exactly one `docker run`, which names the tier's `-test` image (or
    `mcp-docking-base-test:T` with no tier). It keeps the `.env` and `ui_settings` excludes.
  - Its `docker` calls can be checked with `harness.stub_docker` and `harness.run_build_script`.
- **`tools/` is a regular package:** `import tools.ratchet`, `tools.ci_guard`,
  `tools.build_status_page`, `tools.stack_harness`, `tools.redocking`, `tools.tiers`.
- **New lock:** `requirements/tools.in` / `requirements/tools.txt`, compiled by
  `tools/lock_requirements.sh tools`.

### Exit criteria checked where
- Host tier: 1-6, 8 (except the real mutmut run) and 10.
- `-m docker`:
  - 7, and 8's mutmut run (a real `mutate.sh` in a test image, as Stage 18's)
  - 9's lock installs in the images
- Windows-only rows (the asyncio route) run on the owner's host and the CI `test` job's
  windows-latest leg.

### Open defects and triggers
- **Folded in:** `.scratch/r12-findings/issues/05` (GUI tier skips the spec gate: the tier
  manifest owns that command); `.scratch/r9-findings/issues/01` (no `jsonschema` in the base test
  image: `--acceptance` needs it); `.scratch/stage19b-findings/issues/02` (`build_status_page.py`
  ignores `--help`: touched by the import-style move). Future Work rows: R1-12, R1-19, R10-50,
  R11-25, R12-23/25, R12-40, mutation that attributes `tools/*.py`, chemistry-module mutation,
  `--acceptance <id>`.
- **Left:**
  - `.scratch/r7-findings/issues/02` (installer test image left on the host): a named cache,
    not a defect in these files' behaviour.
  - `.scratch/stage18-findings/issues/02` (pin check ignores environment markers): it is in a
    frozen spec helper and worked around.
  - `.scratch/r12-findings/issues/01`, `02`, `03`, `04`: the installer's download integrity,
    the Mac re-run, Linux cache permissions and the example scripts. The R12-40 seam makes each
    cheaper later; none is in this stage's promise.
  - R12-41: `redocking_run`'s URL table.
  - Pinning pre-commit hooks by SHA: Stage 1's frozen check pins the `rev` text.

### Conflicts with frozen checks (known before the acceptance-author ran)
None by design:
- The guard keeps the patched `socket.socket.connect`, which `tests/acceptance/22/test_stage22_downloader_offline.py:62` reads.
- `docs/security.md` keeps its SEC rows' "Stage N" (`tests/acceptance/1/test_stage1_contracts_guard_ci_docs.py:295-310`, acceptance 16 and 17's docs checks).
- CI and the docs keep literal tier paths and job order.
- Moving the frozen helpers' path loads to package imports is a rewire (P-1.10).

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/25/`
- Characterisation: none. The changed code is tooling whose behaviour these checks pin directly.
- Port contract suite: none (no new port; the installer host is a seam, not a port to an external system).
- Eval set: none (no LLM behaviour).

## Working notes
- 2026-12-25, drift check at the stage's start (design researched against `3e84d03`, committed
  `f523f4e`; Stages 23 and 24 landed since). Three differences, all absorbed, none touching a
  seam, an exit criterion or a spec test:
  - `.github/workflows/tests.yml`: the `gui-tier` job's file list gained
    `tests/acceptance/23/test_stage23_gui.py` and the `chemistry` job's gained
    `tests/acceptance/24/test_stage24_sdf_records_chemistry.py`; CLAUDE.md's tier bullets carry
    both already, so the three-way lists still agree. EC6's manifest carries the current lists;
    the design's line ranges (`gui-tier` :43-66, `chemistry` :69-92) each shift by one.
  - `.importlinter` gained five `services.llm_orchestrator.*` modules in two contracts'
    `source_modules`. EC3 counts `ignore_imports`, `allow_indirect_imports` and removed
    contracts, none of which this touches.
  - `tests/harness/__init__.py` gained seven functions (+133 lines) and no `harness-ok` line, so
    EC5's "none of `installer_world`'s `harness-ok` monkeypatch lines is left" still measures the
    same 24 lines, of which `installer_world` holds 7.
  `tests/suite_plugin.py`, `tools/ratchet.py`, `installer/install.py`, `tools/mutate.sh` and
  `requirements/` are untouched since the design, so every line reference in it still holds.
- 2026-12-24, owner: R12-18, R12-19, R12-20 and R12-21 as recommended; fold in R12-40, R10-19
  and R12-23/25; leave R12-22.
- 2026-12-24, owner: the Windows asyncio route gets its own guard alongside the audit hook (R12-18's
  "the hook catches it" does not hold); in `docs/security.md`, the intro's R0 report pointer and the
  `R7 S-1` row lose their review ids, and only the `SEC-NN` rows keep a stage id.
