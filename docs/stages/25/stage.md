# Stage 25 - M4 hardening (the Q6 guards, the ratchet, the installer under WSL, mutation over the image tiers)

Status: DONE (2026-12-27)
Accepted 2026-12-27 (with review R13)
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

### Detailed design (2026-12-25)
Written at the stage's start against the code as it is now (`6c41845`). Three measurements taken
today on this host (CPython 3.12.10, Windows, `ProactorEventLoop`) settle the one fork the batch
design left open:
- `os.system`, `subprocess.Popen` and `socket.sendto` each raise their audit event, so EC1's
  first three routes are reachable from one `sys.addaudithook`.
- The Windows asyncio route still is **not**: `asyncio.open_connection("127.0.0.1", 9)` reaches
  `ConnectionRefusedError` with `socket.socket.connect` patched to raise, and the only
  `socket.connect` audit event it raises carries a *local* ephemeral address — the proactor's own
  self-pipe, not the target. The owner's decision of 2026-12-24 therefore stands as written: the
  route gets its own guard, `asyncio.windows_events.IocpProactor.connect`, **alongside** the hook.
- That self-pipe runs through `socket.socketpair` → `_fallback_socketpair` → `csock.connect`, so
  the existing `in_socketpair` allowance is what keeps a Windows event loop usable at all. It
  stays, and the hook needs the same allowance.

### Build order
Each slice is one commit (footer `Stage: 25`), test-first, with the stage's frozen checks as the
target. The order puts the package move first (every later check imports `tools.<name>`), the
guards next (they decide whether any later run is trustworthy), and the docs last.

1. **`tools/` is a regular package** (EC8; A31, A33). `tools/__init__.py`; every test that loads a
   tool by path switches to `import tools.<name>`. Files: `tools/__init__.py`,
   `tests/test_ratchet.py`, `tests/test_ci_guard.py`, `tests/test_build_status_page.py`,
   `tests/suite_plugin.py:300-306` (`_load_harness`), `tests/validation/test_redocking.py:49`,
   and as rewires (P-1.10, footer `Rewire: 25`) `tests/acceptance/1/stage1_support.py:121-128`,
   `5/stage5_support.py:103`, `21/stage21_support.py:127`. `tools/build_status_page.py` gains an
   `argparse` front (`--help` prints usage and writes nothing). Depends on: nothing.
   Risk: `tools/` on `sys.path` as both a package and a script directory — the modules keep
   working as `python3 tools/<name>.py`, so each keeps its `if __name__ == "__main__"` block and
   its imports stay absolute.
2. **The audit hook and the process routes** (EC1; A1 routes 1-4, A3). One hook installed once per
   process in `tests/suite_plugin.py`, asking the innermost active `_Guards` (a module-level stack
   in place of today's `_SUSPENDED` counter, so the hook can find it); events `os.system`,
   `subprocess.Popen`, `socket.sendto`, `socket.connect`. The `docker` test moves from "the first
   word of the shell string" (`_program`) to "the word `docker` anywhere in the command", which is
   what `echo hi && docker ps` and `sh -c "docker version"` need. The patched
   `socket.socket.connect` stays (Stage 22 reads its `__module__`). Files:
   `tests/suite_plugin.py`, `tests/test_tiers_and_guards.py`. Depends on: 1 (the plugin's
   harness load).
3. **The Windows asyncio route** (EC1; A1 route 5, A2). A patch on
   `asyncio.windows_events.IocpProactor.connect` beside the existing patches, installed only where
   that class exists; the `in_socketpair` allowance covers the proactor's self-pipe, and
   `asyncio.run` of a coroutine that opens nothing stays green. Files: `tests/suite_plugin.py`.
   Depends on: 2.
4. **Repo-write attribution** (EC2; A4-A8). The write guard records new entries per test instead
   of diffing the tree once: `repo_entries` keeps its signature (R1-12's own note), and the plugin
   takes a snapshot per test so a violation names the node id as well as the path; a write a child
   process made is still caught at session end, naming the file only, and the module docstring
   says so. The unit test's probe leaves the live `orchestrator_output/` (A8). Files:
   `tests/suite_plugin.py`, `tests/test_tiers_and_guards.py:216`. Depends on: 2.
   Harness: `guarded_repo(root, files)` — a throwaway git repository whose guards watch *root*, so
   a probe may rewrite and truncate a tracked file without touching this working tree.
5. **The ratchet compares sets** (EC3; A9-A12). `tools/ratchet.py` gains one reader per
   suppression kind (per-file-ignores pairs, `# noqa` codes, `# type: ignore`, `[lint] ignore` /
   `extend-ignore` / `exclude` / `extend-exclude`, the `select` families, `ignore_imports` lines,
   `allow_indirect_imports`, the contract list) and compares the *sets* at the base with those at
   HEAD, naming each kind that grew; a missing `ruff.toml` or `.importlinter` at HEAD is an error,
   not a count of 0. `count` keeps `ruff_baseline=N importlinter_ignores=N` first and adjacent
   (Stage 1's frozen regex). Files: `tools/ratchet.py`, `tests/test_ratchet.py`. Depends on: 1.
6. **The installer host seam and WSL** (EC4, EC5; A13-A22). One `Host` in `installer/install.py`
   holding process, network, clock, platform, environment and temp-dir access; `main(argv=None, *,
   host=None)` and every step function take it, defaulting to the module's current host. Because
   Stage 19's frozen checks call `main([...])` and `install_docker("linux")` with no host inside
   `installer_world`, and A18 forbids the harness to patch, the world registers itself as that
   default from `tests/installer_fakes.World.__init__` (the file whose stated purpose is to hold
   what the harness may not), and an autouse fixture in `tests/conftest.py` resets the default
   after each test. `is_wsl(host)` reads the kernel release (`microsoft`) through the host, so it
   is a seam `installer_world(..., wsl=True)` drives, and it sits outside `detect_os`, which the
   world replaces. The three Docker probes collapse into one, with `docker_problem`'s frozen
   signature on top; `"ProgramFiles"` is read in one place; `--dry-run` prints the same step list
   `main` runs. Files: `installer/install.py`, `tests/installer_fakes.py`,
   `tests/harness/__init__.py`, `tests/conftest.py`, `tests/test_installer_flows.py`,
   `docs/install.md`. Depends on: nothing; Stage 19's checks are the regression net (A22).
   Risk: the biggest slice. If the one-host rewrite threatens Stage 19's green, it splits in two —
   the host object and the probes first, `--dry-run` and the WSL branch second.
7. **The tier manifest** (EC6; A23-A26). `tools/tiers.py` with `TIERS`, `command(tier, tag)` and
   the two CLI verbs; a host-tier check that the CI job, CLAUDE.md's bullet and
   `docs/DOCKER_DEPLOYMENT.md` list the same file set per tier (globs expanded), CI keeping its
   literal paths and job order (Stages 1, 2, 3, 5 and 18 read them). The GUI tier's command gains
   the root `conftest.py`, so the spec gate loads there (issue r12-05). Files: `tools/tiers.py`,
   `tests/test_tiers_manifest.py`, `.github/workflows/tests.yml`, `CLAUDE.md`,
   `docs/DOCKER_DEPLOYMENT.md`. Depends on: 1. The lists to carry are the current ones, including
   the two files Stages 23 and 24 added (Working notes, drift check).
8. **Mutation over the tiers** (EC7; A27-A30, A32). `tools/mutate.sh` gains `--tier` and
   repeatable `--acceptance <id>`, reading both from `tools/tiers.py` (one `python3 tools/tiers.py`
   call, so the manifest stays the one home) and making exactly one `docker run` in that tier's
   `-test` image; with neither option the command stays what Stage 18's frozen check pins. Files:
   `tools/mutate.sh`, `tests/test_mutate_script.py`. Depends on: 7, 1.
9. **The locks** (EC9; A34-A38). `requirements/tools.in` / `.txt` (import-linter, mutmut, uv);
   `ci.yml`'s import-linter step, `mutate.sh`'s mutmut install and `lock_requirements.sh`'s uv
   install all `--require-hashes -r requirements/tools.txt`; `lock_requirements.sh` runs
   `python:3.12-slim` by digest (the one `docker/base.Dockerfile` already pins); the `secrets` job
   sets `GITLEAKS_VERSION` to pre-commit's `rev`; `jsonschema` joins the base test image's lock.
   Files: `requirements/tools.in`, `requirements/tools.txt`, `requirements/test.in`,
   `requirements/test.txt`, `.github/workflows/ci.yml`, `tools/mutate.sh`,
   `tools/lock_requirements.sh`, `tests/test_locks.py`. Depends on: 8 (both touch `mutate.sh`).
10. **The docs sweep** (EC10; A39-A42). History tags out of the contract changelogs,
    `LIGAND_PREPARATION.md`, `PROTEIN_PREPARATION.md`, `docs/benchmarks/redocking.md` and
    `DOCKING_PARAMETERS.md`; `docs/security.md` keeps only its `SEC-NN` rows' stage ids;
    `DOCKING_PARAMETERS.md`'s five headings become `Step 1:` … `Step 5:` with every anchor that
    points at them; a host-tier check resolves every `#anchor` link between the tracked Markdown
    pages. Files: those pages plus `GLOSSARY.md` (the **Step** entry) and
    `tests/test_docs_anchors.py`. Depends on: nothing.

### Seams the checks drive
- `tests/suite_plugin.py`: an inner pytest session over a generated project (A1-A3) or
  `harness.guarded_repo` (A4-A6); the guard report's lines are the observable.
- `tools/ratchet.py`: `main(argv)` and the process exit code, over throwaway git repositories.
- `installer/install.py`: `main(argv, host=world)`, `install.is_wsl(world)` and the world's
  `fetched` / the machine's `calls`.
- `tools/tiers.py`: `TIERS`, `command(tier, tag)`, the CLI's stdout.
- `tools/mutate.sh`: the single `docker run` argv, read through `harness.stub_docker`.
- The locks and the docs: the files' own text.

### Risks
- **Slice 6 is the one that can overrun** (582 lines, 15 call sites, Stage 19 frozen on top). Its
  split is planned above rather than improvised.
- **The audit hook cannot be removed** once installed, so it must be inert when no guard set is
  active: a nested `-m integration` session and the post-session teardown both run with the hook
  in place (A2's nested cases are the check).
- **A lock recompile needs Docker** (`tools/lock_requirements.sh`); a day with no Docker blocks
  slice 9 but nothing before it.
- **The anchor checker (A42) is new and strict**: it may find drift in pages this stage does not
  otherwise touch. Fixing pre-existing drift there is in scope (the close's docs sweep); a page
  whose anchor cannot be fixed without changing a frozen check is a stop.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/25/`
- Characterisation: none. The changed code is tooling whose behaviour these checks pin directly.
- Port contract suite: none (no new port; the installer host is a seam, not a port to an external system).
- Eval set: none (no LLM behaviour).

## Close report (2026-12-26)

**Delivered:** The default tier's guards now see every route R12 demonstrated (UDP, `os.system`,
`docker` anywhere in a shell string, an asyncio connect on Windows through its own guard) and an
in-place rewrite or truncation of a repo file, naming the test that wrote where they can tell; the
plugin's docstring says child processes stay out of reach. The ratchet compares sets for every
suppression kind instead of totals. The installer takes one host object (one injection style, one
Docker probe, the Docker Desktop path built once, a `--dry-run` that prints `main`'s steps) and
refuses to install a second engine inside WSL with advice to turn on Docker Desktop's WSL
integration. `tools/` became a package, `tools/tiers.py` became the one home of the four image
tier commands, and `tools/mutate.sh` gained `--tier` and `--acceptance`, so mutation reaches the
chemistry modules and a stage's spec tests; the tool installs outside the images run from a
hashed `requirements/tools.txt`, the lock script's image is pinned by digest and CI pins gitleaks.
The pages R10 named lost their history tags, and `DOCKING_PARAMETERS.md`'s "Stage N" headings
became GLOSSARY's Steps.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `8909 passed, 179 skipped, 263 deselected` in 21 min 49 s, exit 0, no "test-suite guards" section (at `cf48032`, R13's run) (first run: `1 failed, 8908 passed, 179 skipped, 263 deselected`, the failure a guard report of my own edit to a `.scratch` issue file during the run; that module re-run alone: `25 passed`) · spec tests: `python3 -m pytest tests/acceptance/25` → `112 passed, 5
deselected`; `DOCKING_IMAGE_TAG=s25 python3 -m pytest tests/acceptance/25 -m docker` → the five
Docker rows passed (A26, A30, A32, A38 ×2; re-run after `e8248f8`: `5 passed, 112 deselected`; A30 once `mutate.sh` reported an uncovered run as "no
tests", `eb47d11`); no characterisation, contract or eval set · image tiers through the manifest
at `s25`: GUI `296 passed` (the spec gate loaded), chemistry `250 passed`, receptor `108 passed` ·
lint / types / architecture: `pre-commit run --all-files` all Passed (gitleaks, ruff,
import-linter, mypy); `tools/ratchet.py check --base stage-25-start` all 11 kinds unchanged, exit 0;
`tools/ci_guard.py` clean; `tools/check_contracts.py` all valid · spec files unchanged since
approval: `git diff stage-25-start..HEAD -- tests/acceptance/25 docs/stages/25/acceptance.md` is
empty.
**Rewires:** none · **Harness:** `git diff --stat stage-25-start..HEAD -- tests/harness` →
`tests/harness/__init__.py | 52 +++---` (`installer_world` builds a fake `Host` instead of patching
the installer; its first parameter, which pytest's patcher fills, is `_patcher` and unused) ·
`harness-ok` lines: 24 → 18, none added; the six removed were `installer_world`'s
monkeypatch lines. The 18 that stay belong to the CLI and GUI turn harnesses (`cli_tools`
`tests/harness/__init__.py:102`, `:109`, `:110`; the RDKit stand-in `:148`; `cli_turn` `:646`,
`:653`, `:658`, `:659`, `:665`, `:666`; `gui_turn` `:714`, `:715`, `:718`-`:721`, `:726`), each
with its reason on the line, all from earlier stages.
**Build mode:** in this session (10 slices, no slice agents) · main-session compactions: not
measured.
**Mutation testing:** `tools/mutate.sh --tag s25 tools/ratchet.py tools/tiers.py tools/mutation.py
installer/install.py` (base test image, host tier, run before `68ae922` and `e8248f8`, whose
changes the unit tests cover; the files the stage changed that mutmut can
mutate; `tests/suite_plugin.py` is a pytest plugin that the run itself loads, so its own mutants
cannot be told apart, and `mutate.sh` is shell) → round 1: 1825 mutants, 1133 killed, 527 no
tests, 164 survived, 1 timeout; after `579f329`'s tests, round 2: **1226 killed / 1825 (67.2 %;
96.2 % of the 1298 mutants a test reaches)**, 527 no tests, 70 survived, 2 timeouts. The run does not list the 527 "no tests" by function, so where they sit is not measured here; a likely share (unverified) is the real `Host` methods that call the operating system and the CLI `main`s that the `-m docker` rows drive in a child process, which no host-tier test reaches; R13's mutation pass can list them · triage: 23 survivors in functions the stage changed, the tests of `579f329` took the survivors from 164 to 70 between the rounds, equivalent: 22, removed by a
simplification: 1 (`main_79`, `68ae922` prints the one-line WSL advice directly) · elsewhere: 47
(installer `_env_file_value` 6, `ensure_env_secret` 8, `write_launcher` 1; ratchet
`count_import_ignores` 11, `count_ruff_pairs` 4, `render_table` 1, `replace_table` 16), counts
only.

Equivalent survivors (no behaviour can tell them apart):

| Mutant(s) | Why equivalent |
|---|---|
| `ratchet.linter_suppressions` 2 | `is None` → falsy test: the only falsy text it can receive is `""`, which parses to the same empty set |
| `ratchet.linter_suppressions` 18, 36 | upper-casing an option name: configparser's `optionxform` lower-cases every key before the lookup |
| `ratchet.linter_suppressions` 19, 37 | a changed default for a missing option: the default is filtered out before the set is built |
| `ratchet.linter_suppressions` 25, 26 | a changed comment prefix: configparser drops full-line `#`/`;` comments inside a multi-line value before the code sees it |
| `mutation._settings` 2, 7 | `utf-8` → `UTF-8` / ASCII decode: the codec names are synonyms and `pyproject.toml` is ASCII |
| `mutation._tier_args` 2, 4 | `None` ↔ `False` defaults: both read as "no tier" at the one branch that uses them |
| `mutation._ignores_for` 12, 13 | an extra `--ignore` of a `__pycache__` folder: it holds no test file pytest would collect, so the same tests run either way |
| `mutation.apply` 28, 30 | `count=1` dropped or changed: each key occurs once in `pyproject.toml` |
| `install._desktop_docker_exe` 4 | the host argument passed as `None`: its one caller passes none, so both build the path from the current host |
| `install.docker_problem` 33 | `stderr or ""` → `stderr or "XXXX"`: neither contains "permission denied" |
| `install._download_and_verify` 1, 2 | changed keyword defaults: its one caller, `_fetch`, always passes both |
| `install.install_docker` 125 | `min_size=1024` dropped: 1024 is the default |
| `install.install_docker` 142, 143 | the clean-up loop's `missing_ok`/exception mutants: it unlinks only files that exist, and an `OSError` is swallowed either way |

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| Stage 4's frozen A35 requires "Stage 14" on two contract pages, against the rule that pages carry no history; `6924b7f` put the two words back to keep it green | `tests/acceptance/4/test_stage4_docs_and_contracts.py:57`, `:88`; `docs/contracts/moldina-runner.md`, `rcsb-downloader.md` | full host suite after slice 10: A35 failed twice | **Owner decision at R13**: `/amend-acceptance 4` to drop the clause, then the words come off the pages; a spec test cannot change here (G2) | `.scratch/stage25-findings/issues/01` |
| mutmut 3.9.0 warns that `paths_to_mutate` and `tests_dir` are deprecated; `tools/mutation.py apply` rewrites them with a regex not scoped to `[tool.mutmut]` | `pyproject.toml` `[tool.mutmut]`; `tools/mutation.py::apply` | every `tools/mutate.sh` run prints the two `UserWarning`s | Defer: both work today and each key occurs once; move to `source_paths` with the next mutmut upgrade | plan Future Work |
| pytest-asyncio warns that `asyncio_default_fixture_loop_scope` is unset in every image tier run | the image tiers' pytest config | the GUI, chemistry and receptor runs at `s25` | Already a Future Work row (R12-44) | plan Future Work (existing row) |
| 50 mutants survive (and 1 segfaults) in `services/ligand_preparer/chemistry.py` once the chemistry tier and Stage 3's spec tests reach them | `services/ligand_preparer/chemistry.py` | the real-data run below | Leave for R13's mutation pass and the next stage that changes the module: code this stage did not change | counts only (elsewhere) |
| The WSL row with Docker Desktop's integration **off** was not run | WSL Ubuntu on the owner's machine | integration is on there; turning it off is a Docker Desktop setting | The owner runs it (run sheet below); the refusal path is covered by A14 in the test world | run sheet |

Fixed in this stage and removed from their homes: `.scratch/r12-findings/issues/05` (`0d22b39`),
`.scratch/r9-findings/issues/01` (`e6c4831`), `.scratch/stage19b-findings/issues/02`
(`d3b0d55`); Future Work rows R1-12, R1-19 (ruff half), R10-50, R11-25, R12-23/25, "mutation
testing that attributes `tools/*.py`", "mutation testing of the chemistry modules"; R12-40's half of
the R12-40/41 row (R12-41 stays); the Stage 4 survivors row now points at `--acceptance 4`.

**3. Docs updated:** `CLAUDE.md` (the GUI tier's `--confcutdir`, the tier manifest bullet),
`docs/DOCKER_DEPLOYMENT.md` (the same, and the missing Stage 23 GUI file), `docs/install.md` (the
WSL line), `docs/DOCKING_PARAMETERS.md` (Steps, with every anchor into it in `docs/API.md`,
`docs/MOLDINA_DOCKING.md`, `docs/PROTEIN_PREPARATION.md`), `docs/benchmarks/redocking.md`, the
contract pages' changelogs, `docs/security.md`, `tests/suite_plugin.py`'s docstring ·
pre-existing drift fixed: `docs/DOCKER_DEPLOYMENT.md`'s GUI command (missing a file since Stage
23), the Step links · GLOSSARY: **Step** reworded ("one part of the Workflow", `_Avoid_: stage`).

**4. Acceptance run sheet** (rows from acceptance.md, run by the agent first; the owner repeats them):

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| A22 | all pass; `git diff stage-25-start -- tests/acceptance/19` shows only `Rewire: 25` changes, if any | `56 passed, 3 deselected`; the diff is empty |
| A30 | both runs exit 0; host `no tests` > 0 and chemistry `no tests` < host; chemistry `killed` > 0 | `no tests: host tier 133, chemistry tier 0` (the `-m docker` row); with `--acceptance 3` too, the real-data run below: 0 no tests, 82 killed |
| A43 | exit 0, no "test-suite guards" section | `8909 passed, 179 skipped, 263 deselected` in 21 min 49 s, exit 0, no "test-suite guards" section (at `cf48032`, R13's run) |
| Real data: WSL, integration **on** | carries on as on Linux (`[1/5] Checking Docker...` and onwards) | WSL Ubuntu, kernel `6.18.58.1-microsoft-standard-WSL2`: `is_wsl()` True, `docker` at `/usr/bin/docker`, `is_docker_installed()` True, so `main` takes the Linux path; the installer itself was not run, because it would start a stack |
| Real data: WSL, integration **off** | prints advice naming Docker Desktop's WSL integration, exits non-zero, asks for no sudo password and downloads nothing | not run (integration is on in the only distro); for the owner |

Executable acceptance tests: `python3 -m pytest tests/acceptance/25` → `112 passed, 5
deselected`; `-m docker` → the five Docker rows passed · acceptance files unchanged since
approval: yes. Stages 1, 5 and 21 were amended and re-frozen in this stage's work item (`52e1d19`,
`0b75ded`, `a6168da`, `740c3f4`), construction only, so A31 could pass.

**5. Real-data example:** after `./docker_build.sh --tag s25 --test` (12 images built):
```
$ tools/mutate.sh --tag s25 --tier chemistry --acceptance 3 services/ligand_preparer/chemistry.py
mutants: 133
  82 killed
  1 segfault
  50 survived
(exit 0; then one diff per survivor)

$ tools/mutate.sh --tag s25 services/ligand_preparer/chemistry.py
no test of this selection covers these mutants
mutants: 133
  133 no tests
(exit 0)
```
Both runs print mutmut's two `UserWarning`s about deprecated config names (the Future Work row).
The first run failed at first (exit 1: Stage 3's spec tests ask git about the repository, and
mutmut runs them in its `mutants/` copy); fixed in `e8248f8` after a G8 stop and the owner's
choice of approach (`.scratch/stage25-findings/issues/02`), with a `-m docker` regression test
in `tests/test_mutation_plan.py`.

**6. Secrets scan:** `gitleaks detect --log-opts="stage-25-start..HEAD"` → `30 commits scanned … no leaks found` · the
keyword grep over `git diff stage-25-start..HEAD`: 73 hits, all benign (`tokenize` in the
ratchet, `key` loop variables and `KeyError`, prose naming the shared secret); no value · `.env` and `ui_settings/` are ignored.

**7. Commits in this stage:**
```
e8248f8 fix(25): a mutation run over spec tests gives them the repository and its history
c560602 docs(25): close under way, stopped on the real-data mutation run
68ae922 refactor(25): the WSL advice prints as the one line it is
579f329 test(25): kill the mutants the stage's own code left alive
eb47d11 fix(25): a run no test covers reports its mutants as no tests
bdb2619 fix(25): the docker guard reads a program path on either platform
6924b7f fix(25): the whole suite agrees with the stage's changes
9a2588a docs(25): working notes for slices 8 to 10
e47b97c docs(25): the pages describe what is, not when it was built
e6c4831 feat(25): a hashed lock for the tools that run outside the images
f2e5ab8 fix(25): a tier's mutation run fits an unprivileged image
7d2372b feat(25): mutation over a test tier or a stage's spec tests
19df408 docs(25): working notes for slice 7
0d22b39 feat(25): one manifest of the image test tiers
740c3f4 docs(1,5,21): re-freeze acceptance
6336093 docs(25): slice 6 and the amendment of stages 1, 5 and 21
a6168da test(acceptance): amend stage 21
0b75ded test(acceptance): amend stage 5
52e1d19 test(acceptance): amend stage 1
2de4e79 feat(25): the installer takes its host, and refuses to install in WSL
43e0adc docs(25): how slice 6 meets A17, A18 and the frozen installer calls
56ac37b docs(25): working notes for slice 5
f49df0c fix(m4): only a comment after code suppresses a rule
d72c8b2 feat(m4): the ratchet compares suppressions, not totals
ba3bf0d docs(25): working notes for slices 2 to 4
5a5e0ea feat(m4): the write guard sees a rewrite and names the test that wrote
294489c feat(m4): Windows' asyncio connections meet a guard of their own
67d167c feat(m4): the guards see the routes that walk past a patched socket
8f74c72 docs(25): slice 1, and the amendment the frozen helpers need
d3b0d55 feat(m4): tools/ is a package, and the status page parses its arguments
(and this close's own commit)
```
Status: CLOSED (a stage of a batch)

## Working notes
- 2026-12-25, slice 1 built (`d3b0d55`): `tools/__init__.py`, the suite's five own loaders
  moved to `tools.<name>`, and an argparse front on `tools/build_status_page.py`. **Blocked part,
  needs the owner:** A31 also covers the three frozen spec helpers that load a tool by path
  (`tests/acceptance/1/stage1_support.py:121-128`, `5/stage5_support.py:103`,
  `21/stage21_support.py:127`), and the design called that a rewire. The git-guard hook refuses
  it: its rewire rule (P-1.10) allows changed import *lines* only, and collapsing a
  `spec_from_file_location` block into `importlib.import_module("tools.<name>")` removes five code
  lines ("167 code lines before, 162 after"). The helpers are back as they were. The change those
  three need is exactly that one-line body, with the two docstring phrases that say "tools/ is not
  a package" following it; the owner types `/amend-acceptance 1 5 21`, then `/approve-stage
  1 5 21` to re-freeze (all three are DONE, so nothing opens). Until then A31 and the `tiers` row
  of `test_each_tool_imports_as_tools_dot_name` stay red; nothing else in the stage depends on
  them.
- 2026-12-25, slices 2-4 built (`67d167c`, `294489c`, `5a5e0ea`): EC1 and EC2 are green (16 of
  the stage's acceptance checks), with Stage 1's frozen guard checks green beside them.
  - The audit hook covers `socket.sendto`, `socket.connect`, `os.system`, `subprocess.Popen` and
    `open`; `IocpProactor.connect` is patched for the Windows asyncio route; nested sessions moved
    from a suspend counter to a stack, so the innermost session decides.
  - One bug my first cut introduced, found by Stage 1's frozen checks and fixed with a regression
    test: "`docker` anywhere in the command" also matched an inner pytest session's
    `-m "integration or docker or image"`. The rule is now "a program position": the first word
    of the command and of each segment after a shell operator or a `-c`/`/c`, plus the launch's
    own program argument, which arrives whole and may hold spaces.
  - EC2 needed more than a diff of names, which cannot see a file rewritten in place: the guard
    also snapshots size and modification time, and the hook records which test opened a repository
    file for writing. The mounted folders (`orchestrator_output`, `cache`, `demo_output`) are
    watched for new entries only, or the live stack's writes would redden every host run; the
    guard's own probe moved from `orchestrator_output/` to `test_output/` for the same reason
    (A8).
  - New harness function `guarded_repo` (logic in `tests/guarded_repos.py`, as the harness may not
    branch). Its probes are written dedented: the checks pass indented triple-quoted bodies.
- 2026-12-25, slice 5 built (`d72c8b2`, `f49df0c`): EC3 green (23 checks). The ratchet reads
  eleven kinds as sets. Two things the design did not foresee:
  - Reading `# noqa` from `git grep` lines counted the repository's own prose and fixtures: a note
    about `` `# noqa` `` in a comment, a docstring quoting one, a fixture string. The reader now
    tokenises each candidate file and takes a comment only where code precedes it on the line. A
    bare `# noqa` on a comment line of its own is therefore not counted; no file in the repository
    has one. Real counts: 110 `noqa`, 6 `type: ignore`, 88 ruff pairs, 0 `ignore_imports`, 3
    `allow_indirect_imports`, 6 selected families, 8 contracts.
  - The ratchet caught my own slice 1: the two tool imports in `tests/validation/test_redocking.py`
    had `# noqa: E402`. They moved to the top of the module instead, so no suppression was added.
- 2026-12-26, slice 6 built (`2de4e79`): the installer host seam and WSL. Green together with
  Stage 19's frozen installer set (134 checks). How the three constraints that pull against
  each other are met:
  - A17 wants every process, network, clock, platform, environment and temp-folder access inside
    **one** top-level definition. That is the new `Host` class; every other function takes
    `host=None` and falls back to `current_host()`, so the frozen calls `main([...])` and
    `install_docker("linux")` keep working. `docker_problem` keeps its frozen signature and takes
    its `run`/`which` defaults from the host instead of `subprocess`/`shutil`.
  - A18 forbids the harness to patch, and the frozen checks give `main` no host. A world therefore
    registers itself as the installer's current host from `World.__init__` (`install.use_host`),
    and an autouse fixture in `tests/conftest.py` puts the real host back after each test. The
    harness only builds the world now; its seven `harness-ok` monkeypatch lines are gone (24
    `harness-ok` lines before, 18 after).
  - The `Host` method for a temp folder is `make_temp_dir`, not `temp_dir`: the frozen checks read
    `world.temp_dir` as the folder itself.
  - A19's three overlapping probes collapse into `_docker_probe`, the only place that names
    `docker --version` or `docker info`; A20's `ProgramFiles` is read once, in
    `_desktop_docker_root`.
  - A21: `STEPS` and `PREPARATIONS` are the step list `main` prints and `--dry-run` reads.
  - EC4: `is_wsl(host)` reads the kernel release through the host, outside `detect_os`, and main
    refuses before installing anything when `docker` is missing in a WSL distribution.
  The module stand-ins (`tests/installer_fakes.Proxy`, `World.modules`) are gone with the patching
  they served.
  - Two things the build found. The spec gate's harness lint flags the *name* `monkeypatch`
    anywhere in the harness, the parameter of `installer_world` included, so every pytest run
    aborted before collection until that parameter was renamed (the frozen checks pass it
    positionally, so nothing else changed). And `tests/test_installer_flows.py`, my own unit
    file, pinned the old probe keywords and the old dry-run wording; its two failure-path tests
    patched `install.subprocess.run`, which the host seam no longer routes through, so they now
    refuse the command through the world's own `run`.
- 2026-12-26, slices 8, 9 and 10 built (`7d2372b`, `f2e5ab8`, `e6c4831`, `e47b97c`): EC7, EC9 and
  EC10 green. All 112 host checks of the stage pass (84 were red at its start); the 5 left are its
  `-m docker` rows.
  - Slice 8 took a second module, `tools/mutation.py`: the plan of one run (image, `tests_dir`,
    `pytest_add_cli_args`) is read on the host, where `tools/tiers.py` and the repository's spec
    folders can be seen, and applied to `pyproject.toml` inside the container, where mutmut reads
    its settings. `--acceptance` keeps the other stages out with one `--ignore` each instead of the
    blanket `--ignore=tests/acceptance`, which would have hidden the folders just asked for.
  - Two things the design did not foresee. A service test image runs as its own unprivileged user:
    `mkdir /work` and a plain `pip install` both fail there, so the copy goes into `mktemp -d` and
    a tier run installs mutmut for that user, without the host tier's dev tools. And the harness
    ran `mutate.sh` with a PATH holding the docker stub and the shell's own tools only, where
    `python3` was missing; `tests/docker_stub.py` now adds the running interpreter's folder.
    Verified for real in `mcp-protein-preparer-test:s24`: the receptor tier's 108 tests run there.
  - Slice 9: the tools lock was bootstrapped by compiling `tools.in` once with uv pinned by
    version; from then on `lock_requirements.sh` installs uv from the lock it compiles.
    `pip install --require-hashes -r requirements/tools.txt` was verified in the pinned
    `python:3.12-slim` image: `lint-imports`, `import mutmut` and `uv --version` all work (A38's
    lock half). The base test image must be rebuilt for the other half: `jsonschema` is new in
    `requirements/test.txt`.
  - Slice 10 needed no `tests/test_docs_anchors.py`: the stage's own frozen A42 resolves every
    `#anchor` link between the tracked pages, so a second checker would only repeat it. The sweep
    also reached `GLOSSARY.md`, whose **Step** entry called a Step "one stage of the Workflow".
- 2026-12-26, close (`/close-stage 25`), **G8 stop**. Done so far: the whole suite agreed with
  the stage (`6924b7f`, `bdb2619`, `eb47d11`), mutation round 2 over the stage's four Python
  files (1226 killed of 1825, 70 survived: 47 in unchanged functions, 22 equivalent, one removed
  by `68ae922`), the tests of `579f329`, the unfixed issues recorded (`.scratch/stage25-findings/`,
  plan Future Work) and the resolved rows and issues closed. The close report draft is ready
  (not yet in this file). Then the owner's real-data command failed:
  `tools/mutate.sh --tag s25 --tier chemistry --acceptance 3 services/ligand_preparer/chemistry.py`
  exits 1 at Stage 3's spec tests that ask git about the repository, because mutmut runs every
  test in its `mutants/` copy. Three attempts each moved the failure on (copy `.git` and every
  top-level entry; exclude `mutants/`; export `GIT_DIR`/`GIT_WORK_TREE`, which reaches tests
  that build their own repositories). The tree is back at `68ae922`; the attempt is
  `.scratch/stage25-findings/02-attempt.patch` and the evidence and the one untried approach
  (copy `.git` into `mutants/`) are in `.scratch/stage25-findings/issues/02`. The owner chose
  that approach the same day; built in `e8248f8`, the real-data run then exited 0 (82 killed).
  Stage 25 CLOSED; next: review R13.
- 2026-12-26, slice 7 built (`0d22b39`): EC6 green (12 checks). `tools/tiers.py` carries the
  four image tiers; CI and CLAUDE.md already agreed, `docs/DOCKER_DEPLOYMENT.md` did not (its
  GUI command had been missing `tests/acceptance/23/test_stage23_gui.py` since Stage 23).
  Two things the design did not foresee:
  - The GUI tier loads the root `conftest.py` through `--confcutdir /workspace`, not by
    naming the file: `-c ui_nice/pytest.ini` moves pytest's rootdir, and confcutdir is what
    decides how far up conftest files are read. Verified in `mcp-docking-ui-test:s24`:
    `--collect-only --trace-config` exits 0, registers `playbook_spec_gate` and collects the
    same 296 tests (A26).
  - The GUI tier's files are named one by one instead of `tests/test_nicegui_*.py`:
    `command()` starts docker without a shell, so nothing expands a glob and pytest exits 4
    on the pattern. CI and the docs keep the glob; the checks compare expanded sets.
  The CLI has a third verb, `image <tier> [--tag T]`, which slice 8 needs.
- 2026-12-26, the amendment of Stages 1, 5 and 21 is done (`52e1d19`, `0b75ded`, `a6168da`),
  each written by an acceptance-author subagent and verified on its own stage (114, 56 and 67
  checks passed): the three frozen helpers import the tool with `importlib.import_module`,
  construction only. A31 and EC8 are green. Waiting on the owner's `/approve-stage 1 5 21` to
  re-freeze them; it opens nothing, so slices 7-10 go on meanwhile.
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
