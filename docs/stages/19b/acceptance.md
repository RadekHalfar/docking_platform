# Stage 19b — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 19b`, or as a rewire by the
builder (playbook rule P-1.10, commit footer `Rewire: 19b`).

Spec-test folder: `tests/acceptance/19b/` (27 checks, all host tier; no socket, no Docker, no
file written in the repository). The checks read tracked files (through `git ls-files`) and run
`--help` of the CLI and the four services in a fresh `python -B` from a temp folder. The spec gate
skips them until `stage-19b-start` exists; before that, `PLAYBOOK_RUN_ALL_SPECS=1` runs them.

```
python3 -m pytest tests/acceptance/19b -p no:cacheprovider
```

On 2026-12-17, against the working tree at `1045615`, 18 failed for the stage's reasons and 9
passed (the guards that show each finder reads what its criterion names, the negative cases of
the rules, `Phase <n>` (none left) and "every Revisit pointer names a home" (15 pointers, all
resolve)). What each failing check finds today is in the last column.

| # | Exit criterion / quality attribute | Check | Expected result (today's finding) |
|---|---|---|---|
| A1 | EC1: every relative link and every backticked `*.md` path in tracked Markdown outside `.scratch/`, `docs/reviews/`, `docs/archive/`, `docs/stages/` resolves (allow-list: conditional or stage-folder-relative names) | `test_stage19b_links_and_env.py::test_every_relative_link_and_backticked_md_path_resolves` | No broken target. A Markdown link resolves from its page's folder; a backticked path from its page's folder or the repo root. Allow-list: placeholders and globs (`<id>`, `*`, `{…}`) and the names `GLOSSARY-MAP.md` (conditional), `map.md`, `spec.md` (relative to a `.scratch/` folder), `stage.md`, `acceptance.md` (relative to a stage folder). (Today 2 of ~320: `docs/agents/issue-tracker.md` → `triage-labels.md`, `docs/GETTING_STARTED.md` → `CHANGELOG.md`.) |
| A2 | EC1 (guard) | `…::test_the_link_finder_reads_the_pages_ec1_covers`, `…::test_a_broken_link_is_reported` | The finder reads README.md, `docs/install.md`, GLOSSARY.md, nothing from the excluded folders, at least 50 links; a missing page is reported, a placeholder is not a path. (Pass today.) |
| A3 | EC2: every name the product reads (`os.getenv`, `environ.get`, `environ[…]`, `*_ENV = "…"`, the `MCP_*_URL` table; in `common/`, `services/`, `ui/`, `ui_nice/`, `nlp_orchestrator.py`, `installer/`) appears in `docs/install.md` (allow-list `HTTP_HOST`, `USER`, `ProgramFiles`) | `test_stage19b_links_and_env.py::test_every_environment_variable_the_product_reads_is_in_install_md` | Every name appears in `docs/install.md` as a whole word. The finder also takes the values of `*_ENV_VARS = {…}` tables (the per-service `*_PORT` names, documented today). (Today 10 missing: `CACHE_DIR`, `CLARIFICATION_MODE`, `DOCKING_ALLOWED_HOSTS`, `DOCKING_PLATFORM_SETTINGS_FILE`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_ENDPOINT`, `LLM_MODEL`, `LLM_PROVIDER`, `RCSB_SEARCH_URL`.) |
| A4 | EC2 (guard) | `…::test_the_env_finder_reaches_every_place_the_stage_names` | The finder returns the names the stage file lists as read today (constants in `common/`, `getenv` in `services/`, `ui/` and the CLI, the four `MCP_*_URL`). (Pass today.) |
| A5 | Scope, R0-52 (fork 2): `docs/install.md` says moldina-runner does not read `CACHE_DIR` | `…::test_install_md_says_what_moldina_runner_does_with_cache_dir` | A line of `docs/install.md` naming `CACHE_DIR` mentions moldina(-runner). Fork-neutral: holds whichever way fork 2 goes. (Today `CACHE_DIR` is not named at all.) |
| A6 | EC3: no "known limitation", "design debt" or "NOTE (known" in source comments (`*.py`, `*.sh`, `*.ps1`, `*.yml`, Dockerfiles, `.importlinter`; tests outside the spec folders included) | `test_stage19b_comments.py::test_no_comment_carries_an_open_item_as_known_limitation_or_design_debt` | No such comment (case-insensitive). (Today 7: `nlp_orchestrator.py:195`, `services/llm_orchestrator/llm_adapters.py:385`, `services/llm_orchestrator/workflow_llm_parser.py:742`, `ui/core/form.py:551`, `ui/core/run_control.py:102`, `ui_nice/results_tab.py:401`, `ui_nice/sessions_tab.py:182`.) |
| A7 | EC3: no `Phase <n>` | `…::test_no_comment_names_a_phase` | None. (Pass today: a guard against regressions.) |
| A8 | EC3: `Stage <n>` or `R<n>-<n>` only on a `Revisit (` line or the allow-list (`.importlinter`'s ratchet pointer, eval and spec-folder pointers) | `…::test_stage_and_review_ids_only_on_revisit_pointers` | No comment line names `Stage(s) <n>` or `R<n>-<n>` unless it belongs to a multi-line comment from its `Revisit (` line on, names a spec or eval folder (`tests/acceptance/`, `tests/characterization/`, `tests/contract/`, `evals/`), or is `.importlinter`'s comment above an `ignore_imports` entry. (Today 7: `.github/workflows/build-installer.yml:31` (R0-84), `.github/workflows/tests.yml:37` (R0-82), `tests/test_ligand_preparer.py:265` (R0-76) and `:458` (R0-2), `tests/test_nlp_orchestrator.py:31` (R0-48) and `:2166` (R0-33), `tests/test_ui_core_llm_settings.py:182` (R6-1).) |
| A9 | EC3 (guard and negative case) | `…::test_the_comment_reader_sees_every_kind_of_source_the_criterion_names`, `…::test_a_pointer_outside_a_revisit_comment_is_reported` | Each file kind yields comments, spec folders are not read, non-spec tests are; a stage id in a plain comment is reported, inside a multi-line Revisit comment or beside a spec-folder path it is not. (Pass today.) |
| A10 | Scope, R0-96: each comment-only open item gets a row and the comment becomes a `Revisit (<row>, …)` pointer | `…::test_every_revisit_pointer_names_a_row_that_exists` | Every `Revisit (` in a comment or Python docstring names, inside its parentheses, a file that exists or an id found in `docs/plan.md`, a tracked `.scratch/` file or `docs/reviews/`. (Pass today: 15 pointers; it keeps the new pointers honest.) |
| A11 | Scope, R0-96: `common/file_io.py`'s remaining lock gap | `…::test_the_file_locks_remaining_gap_is_a_pointer_or_gone` | No docstring paragraph or comment of `common/file_io.py` mentions a "gap" unless it is a `Revisit (` pointer. (Today: `FileLock`'s docstring, "The remaining gap: a holder that outlives stale_after …".) |
| A12 | EC4: no `docker-compose ` command outside a file name | `test_stage19b_literals.py::test_no_docker_compose_v1_command` | No line of a tracked text file (outside the history homes, spec folders, `.playbook/`, `.claude/`, vendored code) contains `docker-compose ` (with the space). (Today 12: `docker-compose.yml:8–12`, `docker_build.ps1:211–213`, `docker_build.sh:144–146`, `tests/test_docker_integration.py:105`.) |
| A13 | EC4: no `CHANGELOG.md` reference without `docs/archive/` | `…::test_every_changelog_reference_points_into_the_archive` | Every `CHANGELOG.md` is preceded by `archive/` (`docs/archive/` or, in a relative link from `docs/`, `archive/`); `docs/archive/CHANGELOG.md` exists. (Today 1: `docs/GETTING_STARTED.md:434`.) |
| A14 | EC4: no "compiled from source" for Moldina | `…::test_moldina_is_not_said_to_be_compiled_from_source` | No "compiled from source" in a file named after Moldina or within three lines of a mention of it. (Today 1: `docker/moldina_runner.Dockerfile:2`, a line Stage 18's scope also names.) |
| A15 | EC4: the `formats` bullet names `protein` and `ligand` | `…::test_the_formats_bullet_names_the_download_format_dict` | A `` - `formats` `` bullet of `docs/LLM_ORCHESTRATION.md` names both. (Today the one bullet names only `sdf`, `pdb`, `mol2`.) |
| A16 | EC4: `docs/INSTALLATION.md` names `installer/dist` | `…::test_installation_md_names_where_the_installer_build_leaves_the_binary` | The literal `installer/dist` is in the page. (Today line 71 says `dist/docking-platform-installer[.exe]`.) |
| A17 | EC4: `docs/agents/triage-labels.md` exists and lists every `Status:` value the tracker's issues use | `…::test_triage_labels_lists_every_status_value_the_tracker_uses`, `…::test_the_status_reader_takes_the_leading_term` | The file exists and names, as a whole word, each value: the leading term of each tracked `.scratch/*/issues/*.md` file's first `Status:` line, without its note (a parenthesis, a colon, "in …", "by …", a date). (Today the file is missing; the values are `open`, `fixed`, `ready-for-human`, `resolved`, `closed`, `partly fixed`, `superseded`.) |
| A18 | EC5: the `--llm-endpoint` help names `LLM_ENDPOINT` | `test_stage19b_cli_options.py::test_the_llm_endpoint_help_names_llm_endpoint`, `…::test_the_help_reader_drops_the_metavar` | `nlp_orchestrator.py --help`'s text for `--llm-endpoint`, with the option and its metavar (`LLM_ENDPOINT`) removed, still names `LLM_ENDPOINT`. (Today: "LLM API endpoint URL (default: http://localhost:11434)".) |
| A19 | EC6: every option of the service parsers (`common/mcp_bootstrap.py`, moldina-runner's) appears in `docs/INSTALLATION.md` or `docs/install.md` | `…::test_every_option_of_the_shared_service_parser_is_documented`, `…::test_every_option_of_each_service_is_documented[<4 services>]` | Each option of `build_service_arg_parser` and of each service's `--help` appears in one of the two pages as a whole option. (Today none of `--host`, `--port`, `--cache-dir`, `--moldina-path`, `--wsl-distro` appears in either.) |
| A20 | EC7: the error-string pass | Manual, in the close report: for each message the five pages quote as an error (`docs/LIGAND_PREPARATION.md`, `docs/MOLDINA_DOCKING.md`, `docs/PROTEIN_PREPARATION.md`, `docs/SERVICE_SELECTION_AND_DEPENDENCIES.md`, `docs/INSTALLATION.md`), run `git grep -n -F "<message or its fixed part>" -- '*.py'` | A table with one row per quoted message: the `file:line` that produces it, or "rewritten" with the new text. No quoted message without a row. |
| A21 | EC7: the README tree against the repository | Manual: `git ls-files \| cut -d/ -f1-2 \| sort -u` beside README.md's tree | Every path in the tree exists; every top-level package and folder in the listing appears in the tree or is named in the close report as deliberately left out. (Stage 1's frozen `test_readme_module_tree_lists_every_top_level_package_and_tools_and_no_test_count` checks the packages.) |
| A22 | EC7: the D-number list | Manual, in the close report | One row per docs-auditor D-number R0-94 names (D-05, D-07, D-09–D-14, D-16–D-18, D-20) with what changed and where (commit or "fixed before this stage, guarded by A<n>"). |
| A23 | EC7: the `docs-auditor` run | Manual: run the `docs-auditor` agent over the whole repository after the last docs commit | The close report lists each finding with its triage: fixed (commit), filed (`.scratch/…` issue path) or rejected (reason). |
| A24 | Scope, R0-96: "each gets its row first" for the three comment-only items (`nlp_orchestrator.py`'s design debt, `workflow_llm_parser.py`'s geometry fallback, `common/file_io.py`'s lock gap) | Manual: `git grep -n -i -E "design debt\|geometry\|lock" -- docs/plan.md .scratch` | Each of the three has a Future Work row or a tracker issue, and the close report names it; where the comment became a pointer, A10 checks it names that row. |

## Real-data run (performed by the owner)
From a clean checkout on this host, following `docs/install.md` and `README.md` as written:
```
python3 -m pytest -q -p no:cacheprovider
python3 tools/stack_harness.py up --tag <tag>        # then: health --project <name>, down --project <name>
python3 nlp_orchestrator.py compare; echo "exit=$?"
MCP_SHARED_SECRET=<any> MCP_SERVER_THREADS=2 python3 -m services.rcsb_downloader.server --port <p>   # then, in a second shell: curl http://127.0.0.1:<p>/health
installer/build.sh; ls installer/dist/
```
Expected: each command runs as the docs say; the host tier is green; the throwaway stack is
healthy; `compare` with no arguments prints its usage and exits with the code the docs give; the
native service answers `/health`; `installer/build.sh` leaves `docking-platform-installer` in
`installer/dist/`, the path `docs/INSTALLATION.md` names. Any command that does not run as
written is a finding of this stage.

## Negative and edge cases
- A link to a page that does not exist → reported with its page (A1, A2).
- A placeholder or glob path (`docs/stages/<id>/stage.md`, `{4,6}`) → a pattern, not checked (A1).
- A backticked repo-root path in a page under `docs/` (`` `docs/install.md` ``) → resolves from the root (A1); a Markdown link must resolve from its page's folder.
- The CLI's metavar `LLM_ENDPOINT` alone → does not satisfy EC5 (A18).
- A stage id on the trigger line of a multi-line `Revisit (` comment → allowed; a stage id in a plain comment → reported (A8, A9).
- A `Revisit (` pointer that names nothing that exists → reported (A10).
- `docker-compose.yml` as a file name → allowed; `docker-compose up` → reported (A12).
- A relative link `archive/CHANGELOG.md` from `docs/` → allowed (A13).
- A `Status:` line with a note (`open (needs triage)`, `fixed in Stage 8 (…)`) → its value is the leading term (A17).
- moldina-runner's own options (`--moldina-path`, `--wsl-distro`) and any option a service adds later → covered by the per-service `--help` (A19).

## Harness needed
None from the builder. The stage file asks for a support module inside the spec folder;
`tests/acceptance/19b/stage19b_support.py` is it, written with the checks: `tracked_files(globs)`,
`doc_links()`, `env_names_read()`, `comment_lines(path)`, and the helpers the checks share
(`linked_markdown`, `backticked_md_paths`, `env_files`, `commented_sources`, `python_docstrings`,
`comment_blocks`, `text_files`, `tracker_statuses`). It reads files only and imports no product
module; EC6's in-process check imports `common.mcp_bootstrap.build_service_arg_parser`, the public
interface the stage names.

## Conflicts with frozen checks
- none. Read against the frozen docs checks the stage was pointed at; none contradicts this
  stage's promise. Constraints they put on the docs pass (the builder must keep them green):
  - 17: `test_stage17_docs.py::test_the_relative_defaults_are_gone` reads `docs/INSTALLATION.md`
    (and README.md, `docs/API.md`, …): the documented service options (EC6) must not show a
    `./data` default.
  - 16: `test_stage16_entry_points.py::test_the_docs_name_llm_api_key_and_never_teach_the_flag_as_the_way`:
    any line of a user doc that shows `--llm-api-key` (e.g. a CLI option list added next to EC6's)
    must say it is deprecated.
  - 1: `test_install_doc_covers_installers_compose_and_native_env_vars` keeps its terms in
    `docs/install.md` (`docker compose`, the thread and Moldina variables, the four `MCP_*_URL`);
    `test_readme_module_tree_lists_every_top_level_package_and_tools_and_no_test_count` keeps the
    README tree complete and without test counts.
  - 12b: `test_stage12b_documents.py` keeps `co_dock`/co-dock wording in
    `docs/LLM_ORCHESTRATION.md` (whose `formats` bullet EC4 changes) and `1008` in
    `docs/MOLDINA_DOCKING.md` (in EC7's error-string pass).
  - 4 (not on the list given, found by search): `test_stage4_docs_and_contracts.py` requires the
    text `Stage 14` in `docs/contracts/moldina-runner.md` and `docs/contracts/rcsb-downloader.md`.
    EC3 reads comments only, so no check here asks to remove it; a `docs-auditor` finding that
    calls it history must not be fixed by deleting it without `/amend-acceptance 4`.

## Not covered
- Docstrings (EC3 reads "source comments"). The scope says history wording leaves "comments,
  workflow files and non-spec tests", but these docstrings carry stage or review ids today and no
  check here reads them: `tests/golden/2/regenerate.py`, `tests/golden/3/regenerate.py`,
  `tests/test_job_comparator.py:498`, `tests/test_ligand_chemistry.py:92`,
  `tests/test_ligand_preparer.py:544` and `:746`, `tests/test_ligand_preparer_status.py:75`,
  `tests/test_mcp_client.py` (module), `tests/test_pdb_geometry.py:119`,
  `tests/test_protein_preparer_receptor.py:109`, `tests/test_tool_port.py` (module),
  `tests/test_ui_comparison_warning.py:181`. (A10 and A11 do read docstrings.) Proposed rewording
  of EC3, if the owner wants them in: "in source comments and docstrings".
- Forward pointers in comments ("Stage 14 adds the schema"), which CODING_STANDARDS.md allows and
  fork 3 accepts for R0-96, are reported by A8 as EC3 is written; none exists in a comment today.
  If the owner wants them allowed, EC3 needs the allow-list widened (e.g. "or a forward pointer to
  a stage not yet done").
- Whether the table in `docs/install.md` is right about each variable (default, which service
  reads it): A3 checks the name appears, not what the row says. The reviewer reads the rows.
- The `formats` bullet's account of visualize's pose formats "as they are": A15 checks the
  download dict's keys only.
- History wording in docs outside the history homes (EC1–EC4 do not ask for it); the
  `docs-auditor` run (A23) is where it would surface.
- Whether every quoted error string is right (A20), the README tree (A21) and the auditor's
  findings (A23) are judged by hand from the close report.
- The real-data run's native service start and installer build: the host tier refuses sockets
  and new repository files, so they are the owner's run.
- `services/protein_preparer/receptor.py:205`'s docstring uses the phrase "a known limitation" in
  plain prose (not an open item); A6 reads comments, so it is not flagged.
