# Stage 19b — D: docs pass

Status: DONE (2026-12-18)
Accepted 2026-12-18 (with review R7)
Batch: 18 19 19b → review R7
Design approved 2026-12-17 (`/approve-stage 18 19 19b`; no owner notes: each fork in "Forks (owner, at approval)" as recommended)

Kind: **defect** · Module: M4 · Closes: R0-50, R0-51, R0-52, R0-94, R0-96
(`.scratch/r0-baseline/issues/07-stage-d-installer-scripts-docs.md`)

## Goal
Make every document describe the code as it is after Stages 1–19, and move every open item out of a
code comment into its one proper home (G4).

## Scope
Planned 2026-12-17 against `98740ab`. Already fixed (named in the close report, guarded by the
checks below): R0-52's thread and Moldina variables in `docs/install.md`; stale test counts;
`basicConfig`'s location; script-runner and `SERVICE_HOST`; the "Register the X tool" docstrings;
`compare` usage; the `config.py` history comment; three of the four `CHANGELOG.md` links. R0 kept
only a one-line summary per D-number, so the close report maps each D-number to what changed.
- In:
  - R0-50: `docs/LLM_ORCHESTRATION.md`'s `formats` bullet describes the RCSB download format dict
    (`protein`, `ligand`), and visualize's pose formats as they are.
  - R0-51: the last root-level `CHANGELOG.md` reference (`docs/GETTING_STARTED.md`) points at
    `docs/archive/CHANGELOG.md`.
  - R0-52 and the env-var home: `docs/install.md`'s table lists every environment variable the
    product reads (`CACHE_DIR`, `DOCKING_ALLOWED_HOSTS`, the `LLM_*` set, `CLARIFICATION_MODE`,
    `DOCKING_PLATFORM_SETTINGS_FILE`, `RCSB_SEARCH_URL` are missing today), including that
    moldina-runner does not read `CACHE_DIR` (documented as it is; making it honour the variable is
    a behaviour change, out of scope).
  - R0-94, item by item: `installer/dist/` (D-05); error strings the docs quote that the code never
    produces (`LIGAND_PREPARATION.md`, `MOLDINA_DOCKING.md`, `PROTEIN_PREPARATION.md`,
    `SERVICE_SELECTION_AND_DEPENDENCIES.md`, `INSTALLATION.md`); the README tree; the
    `--llm-endpoint` help (it reads `LLM_ENDPOINT` first); Moldina "compiled from source"; `docker-compose`
    v1 commands in `docker-compose.yml`'s comments and the build scripts' echo lines; the missing
    `docs/agents/triage-labels.md`; the service CLI flags (`--host`, `--port`, `--cache-dir`,
    `--moldina-path`, `--wsl-distro`) documented.
  - R0-96: each open item living only in a code comment gets a tracker issue or a Future Work row
    and the comment becomes a `Revisit (<row>, …)` pointer or goes (`nlp_orchestrator.py`
    "known design debt", `workflow_llm_parser.py`'s geometry fallback, `common/file_io.py`'s
    remaining lock gap); the "NOTE (known limitation)" comments whose rows exist become pointers;
    history wording leaves comments in source, workflow files and non-spec tests (test docstrings
    are cleaned where met, not checked).
  - A `docs-auditor` pass over the whole repo; anything new it finds is triaged into the tracker.
- Out: code behaviour (including moldina-runner and `CACHE_DIR`); the installer's and build
  scripts' logic (Stage 19, which also owns the installer's troubleshooting text); `docs/security.md`'s
  register; frozen spec tests.

## Exit criteria
1. Links: every relative link and every backticked `*.md` path in tracked Markdown outside
   `.scratch/`, `docs/reviews/`, `docs/archive/` and `docs/stages/` resolves (allow-list: names
   that are explicitly conditional or relative to a stage folder).
2. Environment variables: every name the product reads (`os.getenv`, `environ.get`, `environ[…]`,
   `*_ENV = "…"` constants and the `MCP_*_URL` table in `common/`, `services/`, `ui/`, `ui_nice/`,
   `nlp_orchestrator.py`, `installer/`) appears in `docs/install.md` (allow-list: `HTTP_HOST`,
   `USER`, `ProgramFiles`).
3. Comment hygiene: no "known limitation", "design debt" or "NOTE (known" in source comments
   (`*.py`, `*.sh`, `*.ps1`, `*.yml`, Dockerfiles, `.importlinter`; tests outside the spec
   folders included); no `Phase <n>`; `Stage <n>` or `R<n>-<n>` only on a `Revisit (` line or on
   the named allow-list (`.importlinter`'s ratchet pointer, eval and spec-folder pointers).
4. Literals: no `docker-compose ` command outside a file name; no `CHANGELOG.md` reference without
   `docs/archive/`; no "compiled from source" for Moldina; the `formats` bullet names `protein` and
   `ligand`; `docs/INSTALLATION.md` names `installer/dist`; `docs/agents/triage-labels.md` exists and
   lists every `Status:` value the tracker's issues use.
5. The `--llm-endpoint` help names `LLM_ENDPOINT`.
6. Every option of the service parsers (`common/mcp_bootstrap.py`, moldina-runner's) appears in
   `docs/INSTALLATION.md` or `docs/install.md`.
7. Manual, recorded in the close report: the error-string pass (each quoted message found in the
   code or rewritten), the README tree against the repository, the D-number list with what changed,
   and the `docs-auditor` run with each new finding triaged.

## Real-data example
From a clean checkout on this host, follow `docs/install.md` and `README.md` as written: the
documented commands run (host tier, a throwaway stack's health, `nlp_orchestrator.py compare`
with no arguments exiting as documented), one service started natively with
`MCP_SERVER_THREADS=2 --port <p>` answers `/health`, and `installer/build.sh` leaves the binary at
the documented path.

## Design
Batch contract only (P-2.4): the detailed design (slices, seams, files, risks) is written when the
stage starts, against the code as it then is.

### Public interface (used by the acceptance checks)
No product interface changes: the checks read tracked files. The `--llm-endpoint` help is read
through `nlp_orchestrator`'s argument parser; the service options through
`common.mcp_bootstrap.build_service_arg_parser` and moldina-runner's parser.
- Harness needed (a support module in `tests/acceptance/19b/`): `tracked_files(globs) ->
  list[Path]` (from `git ls-files`), `doc_links() -> list[tuple[Path, str]]`, `env_names_read() ->
  set[str]`, `comment_lines(path) -> list[tuple[int, str]]`.

### Level check
No A0 trigger.

### Contract changes
None.

### Open defects and triggers
- Fold in: `.scratch/r0-baseline/issues/07`'s docs items (R0-50/51/52/94/96); the three comment-only
  items above (each gets its row first).
- Leave: `.scratch/stage17-findings/issues/01` (its doc half was fixed in R6, `e52d57e`; the rest
  is a behaviour and spec decision); `.scratch/stage16-findings/issues/02` (owner action);
  `.scratch/stage16-planning/issues/02` (a code defect); Future Work R6-D9 (signature-triggered).

### Forks (owner, at approval)
1. CHANGELOG: relink the last reference to `docs/archive/CHANGELOG.md` (recommended: the only one
   left) or restore a root `CHANGELOG.md`.
2. Moldina-runner and `CACHE_DIR`: document that it does not read it (recommended, in scope) or
   make it honour the variable (a behaviour change, a fix of its own).
3. `Revisit (…)` and forward pointers satisfy R0-96 (recommended, as CODING_STANDARDS allows them).
4. Text vs logic with Stage 19: Stage 19b owns docs text, Stage 19 owns script and installer logic
   and the installer's troubleshooting text (recommended).

### Detailed design (2026-12-17, against `3ff9fa6`)
Drift: see Working notes (absorbed). Baseline: 17 of 27 spec checks fail.

#### Build order
1. **Literals and links** (EC1, EC4): `docker compose` in `docker-compose.yml`'s header comment,
   both build scripts' "Next steps" lines and `tests/test_docker_integration.py`'s skip message;
   `docs/GETTING_STARTED.md`'s `CHANGELOG.md` → `docs/archive/CHANGELOG.md`;
   `docs/LLM_ORCHESTRATION.md`'s `formats` bullet (the download format dict, `protein`/`ligand`;
   visualize writes all pose formats); `docs/INSTALLATION.md` names `installer/dist/`;
   `docs/agents/triage-labels.md` (every `Status:` value the tracker uses, what each means), which
   also makes `issue-tracker.md`'s link resolve. Depends on: none.
2. **Environment variables and CLI options** (EC2, EC5, EC6): `docs/install.md`'s table gains every
   name the product reads (`CACHE_DIR` with moldina-runner not reading it, `CLARIFICATION_MODE`,
   `DOCKING_ALLOWED_HOSTS`, `DOCKING_PLATFORM_SETTINGS_FILE`, the `LLM_*` set, `RCSB_SEARCH_URL`, …,
   each checked in the code that reads it); a "Service options" block for `--host`, `--port`,
   `--cache-dir`, `--moldina-path`, `--wsl-distro`; `nlp_orchestrator.py`'s `--llm-endpoint` help
   names `LLM_ENDPOINT` (its real precedence, read from the code). Depends on: none.
3. **Comment hygiene** (EC3, R0-96): each "NOTE (known limitation)" / "known design debt" comment
   gets its one home first (a Future Work row when one exists or a deferred improvement, a tracker
   issue for a defect) and becomes `Revisit (<row or issue>): …`; `common/file_io.py`'s remaining
   lock gap likewise; `Stage <n>` / `R<n>-<n>` history wording leaves comments in workflows,
   `tests/harness/__init__.py` (Stage 19's own section heading) and non-spec tests. Depends on: none.
4. **Manual pass** (EC7, R0-94): the error strings the docs quote (each found in the code or
   rewritten), the README tree against `git ls-files`, the `docs-auditor` subagent over the repo
   with each new finding triaged (fixed here when it is docs text; otherwise the tracker), and
   the D-number map for the close report. Depends on: 1–3.

#### Seams
None: the checks read tracked files (`tests/acceptance/19b/stage19b_support.py`); the one code
change is a help string.

#### Risks
- A comment's open item may have no home yet: it gets one (row or issue) in the same commit, so no
  item is lost by rewording (G4).
- The env-var finder is literal; a name it finds that the product does not really read (a test
  helper inside `common/`) is still documented or the reading code is checked, never the check
  changed (G2).

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/19b/`
- Characterisation: not needed
- Port contract suite: not needed
- Eval set: not needed

## Working notes
- 2026-12-17: started after Stage 19 closed. Drift since the design commit (`99583ef`), all
  absorbed: `installer/install.py` now reads `ProgramFiles` (EC2's allow-list names it);
  `installer/build.sh` installs PyInstaller from `requirements/installer.txt`, the binary still at
  `installer/dist/`; the 3Dmol licence files under `ui/components/mol_viewer/vendor/`. Baseline:
  17 of 27 spec checks fail, none from a moved interface.
- Slice 1 done: `docker compose` everywhere a command is shown; the last `CHANGELOG.md` link;
  the `formats` bullet (checked: `workflow_definition.py` defaults `{"protein": "pdb", "ligand":
  "sdf"}`, visualize sends `convert_docked_poses` no formats, so the service writes all three);
  `installer/dist/` (`build.sh`'s `--distpath`; CI keeps PyInstaller's default on its runner);
  `docs/agents/triage-labels.md` with the eight values in use (open, ready-for-human, claimed,
  fixed, partly fixed, resolved, superseded, closed).
- Slice 2 done: `docs/install.md` gains the ten names it lacked (each checked where it is read:
  `common/config.py`, `ui/settings.py`, `ui/core/llm_settings.py`, `nlp_orchestrator.py`,
  `services/rcsb_downloader/__init__.py`) and a service-options table; `--llm-endpoint`'s help
  names `LLM_ENDPOINT` (it is the default, `os.getenv("LLM_ENDPOINT", …)`).
- Slice 3 done: seven "NOTE (known …)" comments became `Revisit (docs/plan.md, Future Work
  "<row's opening words>")` pointers; five rows existed, two were added (the CLI's parameter-change
  validation, the geometry intent's LLM fallback). `FileLock`'s remaining gap is a defect, so a
  tracker issue (`.scratch/stage19b-findings/issues/01`). Review and stage ids left eight comments
  in workflows, the harness and non-spec tests. All 27 spec checks pass.
- Slice 4 done (`f35a60b`, `92da2b3`): the first docs-auditor run (27 findings, during the build)
  and a second after the last docs commit (13 findings), each fixed in the docs or filed
  (`.scratch/stage19b-findings/issues/02`, `03`); the error-string pass; the README tree.
- Stage closed 2026-12-17; next: review R7.

## Close report (2026-12-17)

**Delivered:** see "Delivered" below.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` (at `f35a60b`) → `7493 passed, 159 skipped, 232 deselected in 1012.69s` · after the last docs commit, the spec folders whose frozen checks read the docs (`tests/acceptance/{19b,1,4,12b,16,17,19}`) → `955 passed, 23 skipped, 59 deselected` · spec tests: `python3 -m pytest tests/acceptance/19b` → `27 passed` · lint / types / architecture: pre-commit (ruff, mypy, import-linter, gitleaks) passed on every commit; ratchet `ruff_baseline=106 importlinter_ignores=3` (unchanged); `python3 tools/check_contracts.py` → all valid.
**Rewires:** none · **Harness:** `git diff --stat stage-19b-start..HEAD -- tests/harness` → `tests/harness/__init__.py` (one section heading lost "(Stage 19)") · `harness-ok` lines: none added (the 12 existing ones unchanged).
**Build mode:** in this session · main-session compactions: 1 (during slice 4).
**Mutation testing:** not run: no logic changed. The Python changes are comments, docstrings, a skip message and one help literal (`nlp_orchestrator.py` `--llm-endpoint`), which A18 pins.

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| `FileLock`'s stale-break window | `common/file_io.py` `FileLock` | reading the code (was a docstring gap) | leave until a lock is seen broken under a live holder | `.scratch/stage19b-findings/issues/01-filelock-stale-break-window.md` |
| `tools/build_status_page.py` ignores its arguments; `--help` rebuilds the page | `tools/build_status_page.py` | the first docs-auditor run | add argparse | `.scratch/stage19b-findings/issues/02-build-status-page-ignores-help.md` |
| A whole Workflow against native services sends `/app/...` paths | `common/path_utils.to_container_path`, `common/config.py` `DEFAULT_PATH_ROOTS` | the second docs-auditor run, by reading (not run) | documented as unsupported; leave unless wanted | `.scratch/stage19b-findings/issues/03-native-workflow-paths.md` |
| Test docstrings still carrying stage or review ids (A's "Not covered" list) | `tests/golden/*/regenerate.py`, `tests/test_*.py` docstrings | acceptance.md, "Not covered" | EC3 reads comments only; reword when met | not recorded separately (acceptance.md lists them) |

**3. Docs updated:** README.md, QUICK_START.md, CLAUDE.md (requirements line), GLOSSARY.md, `.env.example`, `docs/install.md`, `docs/INSTALLATION.md`, `docs/DOCKER_DEPLOYMENT.md`, `docs/GETTING_STARTED.md`, `docs/LLM_ORCHESTRATION.md`, `docs/VERBOSITY_LEVELS.md`, `docs/LIGAND_PREPARATION.md`, `docs/PROTEIN_PREPARATION.md`, `docs/MOLDINA_DOCKING.md`, `docs/SERVICE_SELECTION_AND_DEPENDENCIES.md`, `docs/STATE_PERSISTENCE_STRATEGY.md`, `docs/GUI_GUIDE.md`, `docs/API.md`, `docs/architecture.md`, `docs/security.md`, `docs/contracts/ligand-preparer.md`, `docs/contracts/mcp-envelope.md`, `docs/agents/triage-labels.md` (new), `docs/plan.md` (two Future Work rows added, R2-48's done row removed) · GLOSSARY: Partial, Opt-in tier.

**4. Acceptance run sheet**

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| A1–A19 | the executable checks | `python3 -m pytest tests/acceptance/19b` → 27 passed |
| A20 | A table with one row per quoted message: the `file:line` that produces it, or "rewritten" with the new text. No quoted message without a row. | Table below. |
| A21 | Every path in the tree exists; every top-level package and folder in the listing appears in the tree or is named in the close report as deliberately left out. | Scripted both ways against `git ls-files`: every tree path exists except `ui_settings/` (git-ignored, created at first start: deliberate). Every top-level entry is in the tree (`.claude/`, `.scratch/`, `evals/`, `.github/`, `.playbook/` and the root files added in this stage). Left out: second-level files under `docs/agents/` and `.claude/` (summary tree). |
| A22 | One row per docs-auditor D-number R0-94 names (…) with what changed and where | Table below. R0 kept one summary line for the eleven D-numbers, so the rows follow that line's subjects. |
| A23 | The close report lists each finding with its triage | Table below (second run, after the last docs commit before it; the first run's 27 findings were all fixed in `ee70c30`–`f35a60b`, the `--help` one filed as issue 02). |
| A24 | Each of the three has a Future Work row or a tracker issue, and the close report names it | `nlp_orchestrator.py`'s design debt → Future Work "The CLI's parameter-change path …"; `workflow_llm_parser.py`'s geometry fallback → Future Work "Box-centring commands (`set_protein_geometry`) …"; the lock gap → `.scratch/stage19b-findings/issues/01`. Each comment is now a `Revisit (…)` pointer (A10 passes). |

A20, error strings (`git grep -n -F` over `*.py` outside tests):

| Page | Quoted message | Produced by / rewritten |
|---|---|---|
| LIGAND_PREPARATION | "RDKit could not generate 3D coordinates for the ligand" | rewritten (was "Failed to embed molecule"); `services/ligand_preparer/__init__.py:325` |
| LIGAND_PREPARATION | "RDKit cannot sanitize the ligand: …" / "Failed to read molecule from …" | rewritten (was "No rotatable bonds detected"); `__init__.py:278`, `:210` |
| LIGAND_PREPARATION | "the ligand is N fragments. Must have 1: …" | rewritten (was "Gasteiger charges failed"); `__init__.py:295` |
| LIGAND_PREPARATION | "Meeko refused the ligand: …" / "Meeko could not write a PDBQT: …" | rewritten (was "PDBQT missing hydrogen atoms"); `__init__.py:443`, `:452` |
| MOLDINA_DOCKING | "WSL not found" | `services/moldina_runner/__init__.py:541` |
| MOLDINA_DOCKING | "Moldina not found" | `services/moldina_runner/__init__.py:547` |
| MOLDINA_DOCKING | "no poses produced (…)" | rewritten (was "No poses found" / "Docking failed with error"); `services/moldina_runner/__init__.py:783` |
| MOLDINA_DOCKING | "docking timed out (>1 hour)" | added; `services/moldina_runner/__init__.py:741` |
| PROTEIN_PREPARATION | "Unsupported file format" | `services/protein_preparer/__init__.py:227` |
| PROTEIN_PREPARATION | "Failed to read mmCIF" | `services/protein_preparer/__init__.py:155` |
| PROTEIN_PREPARATION | "Failed to read protein from …" | rewritten (was "No molecule found"); `services/protein_preparer/__init__.py:157`, `:231` |
| PROTEIN_PREPARATION | "Meeko could not build a receptor Polymer: …" | rewritten (was "All atoms removed"); `services/protein_preparer/receptor.py:176` |
| PROTEIN_PREPARATION | `manual_rigid` | `services/protein_preparer/__init__.py:74` |
| SERVICE_SELECTION | "Required parameters needing clarification:" and the four per-parameter prompts | rewritten (were "Missing required parameters" and invented questions); `services/llm_orchestrator/workflow_parser.py:201`–`235` |
| INSTALLATION | "RDKit is required but not installed" | rewritten (was "RDKit not found" or "Meeko not found"); `services/ligand_preparer/__init__.py:154`, `services/protein_preparer/__init__.py:192` |
| INSTALLATION | "docker-compose.yml not found" / "Add your user to the docker group" / "Restart your shell so docker is on PATH" / "Installing Docker failed: <step>: <reason>" | `installer/install.py:424`, `:42`, `:47`, `main` |
| INSTALLATION | "ModuleNotFoundError: No module named 'common'", "Address already in use", "pytest: command not found" | Python, the OS and the shell, not this code (kept as environment messages) |

A22, R0-94's subjects:

| R0-94 subject | What changed, where |
|---|---|
| stale test counts | fixed before this stage; guarded by Stage 1's `test_readme_module_tree_lists_every_top_level_package_and_tools_and_no_test_count` |
| `installer/dist/` vs `dist/` (D-05) | `ee70c30`, `docs/INSTALLATION.md`; A16 |
| error strings that don't exist | `f35a60b`, `92da2b3`; A20 above |
| `basicConfig` location | fixed before this stage (`docs/VERBOSITY_LEVELS.md` names `common/mcp_bootstrap.py`'s call) |
| README tree missing modules | `f35a60b`, `92da2b3`; A21 above |
| `script-runner` starts the stack despite "no services" | fixed before this stage for README and DOCKER_DEPLOYMENT (`--no-deps`); the last two (`QUICK_START.md`, `docs/STATE_PERSISTENCE_STRATEGY.md`) in `92da2b3` |
| `SERVICE_HOST` ignored by script-runner URLs | fixed before this stage (no `SERVICE_HOST` left; `SERVICE_HOST_NAMES` is the Host check's table) |
| `--llm-endpoint` default | `7c5fe23`; A18 |
| "Register the X tool" | fixed before this stage (each server's docstring names its tools) |
| Moldina "compiled from source" | Stage 18 (`docker/moldina_runner.Dockerfile`); A14 |
| `config.py:31` history comment | fixed before this stage |
| `docker-compose` v1 | `ee70c30`; A12 |
| `compare` usage | fixed before this stage; observed: no arguments → usage line, exit 1; `--help` → exit 0, as `docs/STATE_PERSISTENCE_STRATEGY.md` says |
| missing `triage-labels.md` | `ee70c30`; A17 |
| `CACHE_DIR` ignored by the Moldina runner | `7c5fe23`, `docs/install.md`; A5 |
| undocumented service CLI flags | `7c5fe23`; A19 |

A23, second docs-auditor run (at `f35a60b`):

| # | Finding | Triage |
|---|---|---|
| 1 | CLAUDE.md requirements line | already fixed in `f35a60b` (the auditor read the pre-edit line) |
| 2 | `.env.example` lists `MCP_PATH_ROOTS`, `MCP_MAX_REQUEST_BODY_BYTES`, `DOCKING_LIGAND_FOLDER_ROOTS` as native-only | fixed, `92da2b3` |
| 3 | ligand-preparer contract: the id of a multi-molecule SDF | fixed, `92da2b3` |
| 4 | API.md / mcp-envelope.md: the order of the params checks | fixed, `92da2b3` |
| 5 | architecture.md: tools also import `batch_status`, `config` | fixed, `92da2b3` |
| 6 | architecture.md: ui_nice uses starlette | fixed, `92da2b3` |
| 7 | VERBOSITY_LEVELS.md normal sample | fixed, `92da2b3` |
| 8 | GETTING_STARTED.md quotes the `.sh` build output on the Windows path | fixed, `92da2b3` |
| 9 | GETTING_STARTED.md generates the secret with `python3` | fixed, `92da2b3`: a PowerShell line writing ASCII, `openssl` for macOS/Linux |
| 10 | plan Future Work R2-48 done by Stage 14 | row removed, `92da2b3` |
| 11 | install.md: launchers pass `--remove-orphans` | fixed, `92da2b3` |
| 12 | native services and `MCP_PATH_ROOTS` | documented, `92da2b3`; filed `.scratch/stage19b-findings/issues/03` |
| 13 | STATE_PERSISTENCE_STRATEGY.md without `--no-deps` | fixed, `92da2b3` |

Executable acceptance tests: `python3 -m pytest tests/acceptance/19b -p no:cacheprovider` → `27 passed` · acceptance files unchanged since approval: yes (`git diff stage-19b-start..HEAD -- tests/acceptance/19b docs/stages/19b/acceptance.md` empty).

**5. Real-data example:** the commands of acceptance.md's real-data run, on this host:
```
$ python3 -m pytest -q -p no:cacheprovider
7493 passed, 159 skipped, 232 deselected in 1012.69s (0:16:52)
$ python3 tools/stack_harness.py up --tag s19      -> dockingtest-51bd6136
$ python3 tools/stack_harness.py health --project dockingtest-51bd6136
ligand-preparer: healthy
moldina-runner: healthy
protein-preparer: healthy
rcsb-downloader: healthy
$ python3 tools/stack_harness.py down --project dockingtest-51bd6136    (0 containers left)
$ python3 nlp_orchestrator.py compare; echo "exit=$?"
Usage: python nlp_orchestrator.py compare JOB_DIR [JOB_DIR ...]
exit=1
$ MCP_SHARED_SECRET=<random 64 hex> MCP_SERVER_THREADS=2 python3 -m services.rcsb_downloader.server --port 18931
[rcsb_downloader] ... Serving on http://0.0.0.0:18931
$ curl http://127.0.0.1:18931/health
{"service":"rcsb_downloader","status":"ok"}
$ git archive HEAD | docker run -i python:3.12-slim sh -c '… bash installer/build.sh; ls -la installer/dist/'
  (a clean tree in a container: build.sh's `pip install` stays off the host Python)
Built: installer/dist/docking-platform-installer
-rwxr-xr-x 1 root root 8827024 Dec 17 21:32 docking-platform-installer
```

**6. Secrets scan:** gitleaks 8.18 `detect --log-opts="stage-19b-start..HEAD"` → no leaks found; the diff grep finds only the words "token"/"secret" in prose (the lock's token, the shared secret's name).

**7. Commits in this stage:**
```
<this close commit>
92da2b3 docs: second audit pass, error-string headings and native path roots
f35a60b docs: audit fixes for compose settings, mounts, messages and the tree
23c5708 refactor: open items leave code comments for their homes
7c5fe23 docs(install): every environment variable and service option
ee70c30 docs: docker compose v2 commands, the formats bullet, triage labels
a42d0e6 docs(19b): detailed design
```
Status: CLOSED

## Acceptance findings

## Delivered
The docs describe the code as it is after Stage 19. Every environment variable the product reads
and every service option is in `docs/install.md`. Every quoted error message is one the code
produces. The README tree matches the repository, and the R0-94 subjects are each closed. Open
items left code comments for Future Work rows or tracker issues, behind `Revisit (…)` pointers,
and review and stage ids left non-spec comments. Two docs-auditor runs (27 and 13 findings) were
fixed or filed. The only code change is `--llm-endpoint`'s help text.
