# Stage 19b — D: docs pass

Status: IN PROGRESS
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
- Current slice: 4 (manual pass: error strings, README tree, docs-auditor, D-number map).

## Close report

## Acceptance findings

## Delivered
