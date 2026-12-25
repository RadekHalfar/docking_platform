# Stage 1 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 1`.

Amended 2026-12-05 (`/amend-acceptance 1`, owner decision): A31 checks that `.importlinter`
carries at most 7 ignored imports instead of exactly 7, matching Q6's "can only shrink", so a
later stage that deletes an exception keeps it green.

Amended 2026-12-16 (`/amend-acceptance 1 6 6b 12b 13`, owner decision): A24 no longer requires
the `types` CI job to be report-only; it still requires the job to exist and run mypy on push
and pull_request, so the check holds both before and after Stage 15 makes the job blocking.

Amended 2026-12-25 (`/amend-acceptance 1 5 21`, owner decision): construction only, no check's
expected result changed. Stage 25's EC8 makes `tools/` a regular package, so
`stage1_support.load_tool(name)` now returns `importlib.import_module(f"tools.{name}")` instead of
building a module spec from the tool's file path; its name, signature and every caller are
unchanged. Stage 25's frozen check A31 (`test_no_test_loads_a_tool_by_file_path`) fails while any
module under `tests/` both calls `spec_from_file_location`/`SourceFileLoader` and names a `tools/`
file, which this helper did.

Executable checks live in `tests/acceptance/1/` (all marked `acceptance`; the ones that drive
Docker also carry `docker`). Run them with:

- hermetic part (in the default host tier): `python3 -m pytest tests/acceptance/1 -p no:cacheprovider`
- Docker part, after `./docker_build.sh --tag stage1`:
  `DOCKING_IMAGE_TAG=stage1 python3 -m pytest tests/acceptance/1 -m docker -p no:cacheprovider`
  (brings up two four-service throwaway stacks and runs one mutmut pass; ~10–20 min)

How the guard checks observe the suite: each starts a separate inner pytest process in a
temporary directory with a copy of the repo's `pytest.ini` and a `conftest.py` that loads
`tests.conftest` as a plugin. So the selection hook, the three guards and `--fail-on-skip` must
be reachable from `tests/conftest.py` (defined there or imported by it), and the repo-write guard
must watch the repository that `tests/conftest.py` lives in, including the inside of ignored
folders (the stage's "Where it lives" interface).

File names below are relative to `tests/acceptance/1/`; `G` = `test_stage1_tiers_and_guards.py`,
`H` = `test_stage1_stack_harness.py`, `I` = `test_stage1_images_and_locks.py`,
`R` = `test_stage1_ratchet_and_lint.py`, `C` = `test_stage1_contracts_guard_ci_docs.py`,
`S` = `test_stage1_smaller_fixes.py`.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 "`python3 -m pytest` with no arguments … opens no socket (asserted by a `socket` guard that fails the test session on connect, even when the code under test swallows the error)" | `G::test_socket_guard_fails_the_session_even_when_the_error_is_swallowed` | Inner session whose three tests swallow a `connect`, `connect_ex` and `urlopen` to 127.0.0.1 exits non-zero; output names each node id and `127.0.0.1` |
| A2 | EC1 "… starts no `docker` process" | `G::test_docker_guard_refuses_a_docker_process_and_fails_the_session` | Inner session that runs (and swallows) `docker version` exits non-zero; output names the node id and the argv |
| A3 | EC1 "… creates no job folder and leaves `git status --porcelain` clean with no new `./orchestrator_output` entry" | `G::test_repo_write_guard_fails_the_session_on_a_new_repo_entry[untracked-file-at-repo-root]`, `[new-job-folder-in-orchestrator_output]` | A test that leaves a new untracked file at the repo root, or a new job folder inside the ignored `orchestrator_output/`, makes the inner session exit non-zero and the new path is named |
| A4 | EC1, whole default run with the owner's stack up | Manual: with the owner's stack running, record `docker ps --no-trunc --format "{{.ID}} {{.RunningFor}}"` and `ls -la orchestrator_output`, then run `python3 -m pytest`, then repeat both | Exit code 0; same container ids, none restarted; no new or modified entry in `orchestrator_output/`; `git status --porcelain` shows the same output as before the run |
| A5 | EC2 "`-m validation`, `-m integration`, `-m docker` and `-m image` each select only their own tier; `-m "not integration"` selects none of the opt-in tiers" | `G::test_each_marker_expression_selects_exactly_its_tier[*]` (11 cases) | Probe with one test per marker: no args and `-m "not integration"` → plain, `slow` and `acceptance` tests only; each tier name → exactly its own tests; `integration or docker` → both; `-k` never opts in |
| A6 | EC2 on the real suite | `G::test_real_suite_default_and_not_integration_runs_select_no_opt_in_test` | The default and `-m "not integration"` selections share no node id with `-m "integration or validation or docker or image"`; `test_docker_integration.py` and `test_docking_stop_integration.py` are in `-m docker`, `test_real_docking.py` in `-m image`, none of them in the default run |
| A7 | EC2 markers registered (`--strict-markers`) | `G::test_opt_in_and_label_markers_are_registered_for_strict_markers` | Collecting tests marked `integration`, `validation`, `docker`, `image`, `acceptance`, `slow` under `--strict-markers` exits 0 |
| A8 | EC3 "The host tier passes on this Windows host and on Linux (CI runs both)" | Manual: `python3 -m pytest` on this host; CI run of the stage's last push. Static: `C::test_host_tier_job_runs_plain_pytest_on_linux_and_windows_from_hashed_locks` | Host run exits 0; the `test` job is green on both its ubuntu and windows legs; the job's matrix holds both OSes, installs with `--require-hashes -r requirements.txt` and runs pytest without a marker expression |
| A9 | EC3 "… with no assertion-free test" | `G::test_no_test_in_the_suite_is_assertion_free` | AST scan of `tests/**/test_*.py`: every test function (fixtures excluded) contains an `assert`, a `pytest.raises/warns/fail`, an `assert*` call (mocks), a NiceGUI `should_see`/`should_not_see`, or a call to a `tests/` helper that does. Today it lists `test_llm_env_wiring_health_smoke` (R0-81) and `test_docking_stop.py::test_clear_without_flag_is_a_noop` |
| A10 | EC3 "the `gui-tier` and `chemistry` CI jobs fail when any test in their tier skips (`--fail-on-skip`)" | `G::test_fail_on_skip_turns_a_skip_into_a_failing_session_and_lists_it`, `G::test_fail_on_skip_catches_a_module_level_importorskip`, `C::test_image_tier_jobs_fail_on_any_skip[gui-tier,chemistry]`, `C::test_chemistry_job_runs_in_a_preparer_image` | A skip makes `--fail-on-skip` exit non-zero and names the test (exit 0 without the flag); a module-level `importorskip` of a missing package fails the session; every pytest command in both jobs carries `--fail-on-skip`; the chemistry job uses a preparer image |
| A11 | EC3, both tiers green with the flag | Manual: CI run of the stage's last push | `gui-tier` and `chemistry` jobs green, their logs show 0 skipped |
| A12 | EC4 "the throwaway-stack harness brings a stack up and down, under its own project name and volume … every docker command it ran named its own project … the owner's containers keep their ids and start times" | `H::test_throwaway_stack_lifecycle_leaves_other_containers_and_output_untouched` (docker) | `up()` starts all four tool services; each `health()` is true; each `url()` is `http://127.0.0.1:<port>` with a port other than 8001–8004 and answers `/health` with 200; no container bind-mounts `orchestrator_output` (it is a volume) and the project owns a volume; `up()` of a second `ThrowawayStack` on the same project raises `RuntimeError` and changes nothing; `down()` leaves no container, network or volume with the project label; every argv in `.commands` (equal to what the runner saw) is `docker` with `-p <project>`; every other running container keeps its id and `StartedAt`; the top-level entries of `orchestrator_output/` are unchanged |
| A13 | EC4 "teardown runs on a failing test too (proven by a deliberately failing inner session)" | `H::test_fixture_tears_the_stack_down_after_a_failing_test` (docker), `H::test_context_manager_tears_down_when_the_body_raises` (docker) | Inner session using `throwaway_stack` fails with exit 1 and the deliberate message; afterwards its project has no container, network or volume; inside the test the four `MCP_*_URL` vars equal the stack's `url()`s on 127.0.0.1; other containers unchanged. Entering `with ThrowawayStack(...)` starts the stack (containers exist, `health` true); a body that raises leaves nothing |
| A14 | EC4 harness rules (hermetic) | `H::test_tool_services_are_the_four_tool_services`, `H::test_default_project_name_is_dockingtest_and_eight_hex_and_unique`, `H::test_a_caller_name_with_the_prefix_is_kept`, `H::test_a_project_name_without_the_prefix_is_refused[*]`, `H::test_down_removes_the_project_with_its_volumes_and_names_only_its_own_project` | `TOOL_SERVICES` is the four services in order; default names match `dockingtest-[0-9a-f]{8}` and differ; names without the `dockingtest-` prefix raise `ValueError`; `down()` runs `docker compose … -p <project> … down -v --remove-orphans` and every command it ran names the project and is in `.commands` |
| A15 | EC4 CLI / real-data example | `H::test_cli_up_health_down_round_trip` (docker) | `stack_harness.py up --project P --tag T --service rcsb-downloader` exits 0 and prints P; `health --project P` exits 0; `down --project P` exits 0 and leaves nothing; `health` on the removed project exits non-zero |
| A16 | EC5 "Every image builds from the split base (tag `stage1`)" | `I::test_every_image_is_built_on_the_stage1_split_base[*]` (docker), `I::test_service_dockerfiles_build_from_the_tagged_split_base[*]`, `I::test_base_dockerfile_installs_only_the_base_lock`; Manual: `./docker_build.sh --tag stage1` | Each of the five `stage1` images' layers start with `mcp-docking-base:stage1`'s layers; each service Dockerfile has `ARG BASE_TAG=latest` before `FROM mcp-docking-base:${BASE_TAG}`; the base installs only `requirements/base.txt`; the build script exits 0 and `docker image ls "mcp-*:stage1"` lists six images |
| A17 | EC5 "`pip install --require-hashes` succeeds per image" | `I::test_every_pip_install_in_a_dockerfile_requires_hashes[*]`, `I::test_every_lock_entry_is_pinned_exactly_with_a_sha256_hash[*]`, `I::test_root_requirements_is_the_host_entry_point_over_base_and_dev`, plus the A16 build | Every `pip install` in the six Dockerfiles carries `--require-hashes -r requirements/<lock>.txt`; every entry of `base`, `ligand-preparer`, `protein-preparer`, `ui`, `dev` `.txt` is `name==version` with ≥1 `--hash=sha256:`, each beside its `.in`; root `requirements.txt` is only `-r requirements/*.txt` lines including base and dev |
| A18 | EC5 sizes "no larger than the recorded `latest` sizes (1 989 096 923, 2 007 084 130 and 2 198 038 204 bytes)" | `I::test_non_chemistry_images_are_no_larger_than_the_recorded_latest[*]` (docker) | `docker image inspect` `.Size` of `mcp-rcsb-downloader:stage1`, `mcp-moldina-runner:stage1`, `mcp-docking-ui:stage1` ≤ the recorded bytes |
| A19 | EC5 "each image's `pip freeze` is a subset of `requirements/base.txt` plus its own lock file" | `I::test_pip_freeze_is_a_subset_of_base_plus_the_image_lock[*]` (docker) | For all six images, every `name==version` from `python -m pip freeze` is pinned at that version in base.txt (plus `ligand-preparer`, `protein-preparer` or `ui` .txt for those images) |
| A20 | EC5 "no chemistry package is in those three" | `I::test_no_chemistry_package_is_installed_in_the_three_lean_images[*]` (docker), `I::test_no_chemistry_package_in_the_base_or_ui_locks[*]` | None of rdkit, meeko, gemmi, pdb2pqr, propka, dimorphite-dl, openbabel(-wheel) in the freeze of the three lean images, nor in `base.txt`/`ui.txt` |
| A21 | EC5 "pdb2pqr and PROPKA import in `protein-preparer`, Dimorphite-DL in `ligand-preparer`" | `I::test_ph_additions_import_in_their_preparer_image[*]` (docker), `I::test_preparer_locks_carry_the_chemistry_stack_and_the_ph_additions` | `import pdb2pqr, propka, rdkit, meeko, gemmi` succeeds in protein-preparer:stage1, `import dimorphite_dl, rdkit, meeko, gemmi` in ligand-preparer:stage1; locks pin pdb2pqr 3.8.0, propka 3.5.1, dimorphite-dl 2.1.0 (design's pins) |
| A22 | EC5 / design: compose keeps `latest` for the owner | `I::test_compose_images_take_the_tag_variable_defaulting_to_latest[*]` | The four tool services and `ui` use `image: mcp-<x>:${DOCKING_IMAGE_TAG:-latest}` |
| A23 | EC6 "`pre-commit run --all-files` passes with `ruff` installed by the hook itself" | `R::test_pre_commit_installs_ruff_itself_pinned_at_0_17_6`, `R::test_ruff_baseline_lives_in_ruff_toml_per_file_ignores`; Manual: `pre-commit run --all-files` on a host without ruff on PATH | Config uses `astral-sh/ruff-pre-commit` at `v0.17.6` and no `language: system` ruff hook; `ruff.toml` has `[lint.per-file-ignores]`; the manual run exits 0 with every hook "Passed" |
| A24 | EC6 "`mypy` reports on the two named packages in CI with its baseline count recorded" | `R::test_mypy_is_scoped_to_common_and_the_llm_orchestrator`, `R::test_mypy_baseline_count_is_recorded_in_pyproject`, `R::test_ci_runs_lint_types_and_the_ratchet_on_every_push_and_pull_request`; Manual: compare with the `types` job log | `[tool.mypy] files` is exactly `common` and `services/llm_orchestrator`; `[tool.stage-baselines] mypy_errors` is a non-negative integer; a `types` job runs mypy on push and pull_request (whether it may fail the run is not pinned: report-only until Stage 15 makes it blocking; amended 2026-12-16); the job log's "Found N errors" equals `mypy_errors` |
| A25 | EC6 "`tools/ratchet.py check` fails when the ruff baseline or `.importlinter`'s `ignore_imports` count grows against a base commit (proven by a deliberate increase in a temporary repository), and CI runs it on every push and pull request" | `R::test_ratchet_count_reports_both_counts`, `R::test_ratchet_check_fails_when_the_ruff_baseline_grows`, `R::test_ratchet_check_fails_when_importlinter_ignores_grow`, `R::test_ratchet_check_passes_when_nothing_grew`, `R::test_ratchet_check_passes_when_both_shrink`, `R::test_ci_runs_lint_types_and_the_ratchet_on_every_push_and_pull_request` | In a temporary git repo with 3 per-file-ignore pairs and 2 `ignore_imports` entries (plus comment lines), `count` prints `ruff_baseline=3 importlinter_ignores=2`; a committed increase of either makes `check --base <base>` exit 1 naming that count; no change or a decrease exits 0; a `ratchet` job runs `tools/ratchet.py check` on push and pull_request; `lint` runs `pre-commit run --all-files` |
| A26 | EC7 "`tools/mutate.sh` runs `mutmut` on a named file and reports surviving mutants (one proven run on `common/http_retry.py`, recorded in the close report)" | `C::test_mutate_runs_mutmut_on_http_retry_without_touching_the_working_tree` (docker), `C::test_mutmut_paths_to_mutate_is_configured`; Manual: close report | Exit 0, results printed, `git status --porcelain --ignored=matching -uall` identical before and after; `[tool.mutmut] paths_to_mutate` set; the close report records killed/survived counts and lists the survivors |
| A27 | EC8 "`tools/check_contracts.py` validates a sample schema and example pair and exits non-zero on a mismatch, naming the file and the failing JSON pointer; the `contracts` CI job runs it" | `C::test_contract_checker_passes_a_valid_schema_and_example`, `C::test_contract_checker_names_the_file_and_json_pointer_of_a_mismatch`, `C::test_contracts_and_ci_guard_jobs_run_their_tool_on_push_and_pull_request[contracts…]` | Valid pair → exit 0; `score: "strong"` where a number is required → exit 1 with a line matching `…example.json: /items/0/score: <message>`; a `contracts` job runs the tool on push and pull_request |
| A28 | EC9 "`tools/ci_guard.py` fails when a workflow configures a paid LLM provider or passes an LLM API key secret, and CI runs it" (Q7) | `C::test_ci_guard_fails_on_a_paid_provider_or_an_llm_key_secret[*]`, `C::test_ci_guard_passes_local_or_no_provider_and_unrelated_secrets[*]`, `C::test_ci_guard_passes_this_repositorys_workflows`, `C::test_contracts_and_ci_guard_jobs_run_their_tool_on_push_and_pull_request[ci-guard…]` | `LLM_PROVIDER` other than `none`/`ollama` at workflow, job or step `env`, or a secret whose name contains `API_KEY`, `OPENAI` or `ANTHROPIC` → exit 1; `none`, `ollama`, `GITHUB_TOKEN` → 0; the repo's workflows → 0; a `ci-guard` job runs it on push and pull_request |
| A29 | EC10 "`docs/install.md` covers the three installer platforms, the compose install and the native-run env vars" | `C::test_install_doc_covers_installers_compose_and_native_env_vars`; Manual: follow docs/install.md's compose install on this host | The doc names Windows, macOS, Linux, `docker compose`, `MCP_SERVER_THREADS`, `MCP_HEALTH_RESERVE_THREADS`, `MOLDINA_WSL_DISTRO`, `MOLDINA_PATH` and the four `MCP_*_URL` vars, with no template placeholder left; the commands in it run as written |
| A30 | EC10 "`docs/security.md` lists every open security surface with the stage that closes it, including SEC-02's unconfined path arguments (open until Stage 17)" | `C::test_security_doc_lists_every_open_finding_with_its_closing_stage` | SEC-01 … SEC-12 each appear on a line that names `Stage <n>`; a SEC-02 line mentions paths and Stage 17; no template placeholder |
| A31 | EC11 "`lint-imports`: 7 kept, 0 broken, 7 ignored (unchanged by this stage)" | `R::test_ratchet_on_this_repository_counts_at_most_seven_importlinter_ignores`; Manual: `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/w:ro" -w /w python:3.12-slim sh -c "pip install -q import-linter==2.15 && lint-imports --no-cache"` | `ratchet.py count` on the repo reports `importlinter_ignores` of at most 7 (exactly 7 when Stage 1 closed; later stages delete exceptions, Q6); lint-imports prints `Contracts: 7 kept, 0 broken.` and no more than 7 ignored imports |
| A34 | EC12 "`build-installer.yml` runs each built binary with `--dry-run` before upload" | `S::test_installer_build_runs_each_binary_with_dry_run_before_upload`; Manual: the next `build-installer` run | The `build` job (ubuntu, windows, macos) has a step running `docking-platform-installer … --dry-run` before `upload-artifact`, unconditional or with per-OS conditions covering all three; the run's logs show the dry-run output on every leg |
| A35 | EC12 "`.coveragerc` exists and `pytest.ini` has no `--disable-warnings`" | `S::test_coveragerc_exists_and_pytest_ini_has_no_disable_warnings` | `.coveragerc` parses with a `[run]` or `[report]` section; `pytest.ini` addopts lack `--disable-warnings` and it has no `[coverage:*]` section |
| A36 | EC12 "`tests/test_http_retry.py` drives one request through urllib3's retry loop per session, and the LLM session's `allowed_methods` contains `POST`" | `S::test_http_retry_tests_drive_the_retry_loop_for_each_session`, `S::test_llm_session_allowed_methods_contain_post`, `S::test_llm_session_retries_a_post_on_transient_failures_only[*]`, `S::test_mcp_session_retries_only_requests_that_never_reached_the_server[*]` | The test file has, per builder, a test that replaces `HTTPConnectionPool._make_request` (directly or via a helper). Independently, with `_make_request` replaced (no socket): LLM POST refused→200 and 503→200 give 200 after 2 attempts, 400 gives 400 after 1; MCP POST refused→200 gives 200 after 2, 503 gives 503 after 1 |
| A37 | EC12 "README's module tree lists every top-level package and `tools/`, and it states no test count" | `S::test_readme_module_tree_lists_every_top_level_package_and_tools_and_no_test_count` | `common/`, `installer/`, `services/`, `ui/`, `ui_nice/`, `tests/` (every root dir with `__init__.py`) and `tools/` appear as tree entries; no "<n> tests/passed" text |
| A38 | EC12 "CLAUDE.md's Commands name the four opt-in tiers and the harness CLI" | `S::test_claude_md_commands_name_the_opt_in_tiers_and_the_harness_cli` | The `## Commands` section contains `-m integration`, `-m validation`, `-m docker`, `-m image` and `tools/stack_harness.py` |
| A39 | EC12 "GLOSSARY.md defines 'Throwaway stack'" | `S::test_glossary_defines_throwaway_stack` | A `**Throwaway stack**:` entry followed by a definition line |
| A32 | Q6 "The default `pytest` invocation opens no socket and writes no repo state; … the ruff baseline and the `.importlinter` exception count can only shrink" | A1–A4, A25, A23 | as above |
| A33 | Q7 "a paid provider's suite … never in CI" | A28 | as above |

## Real-data run (performed by the owner)
```
# 1. With your compose stack running (note its project name: docker compose ls)
docker compose -p <your project> ps --format "{{.ID}} {{.Name}} {{.RunningFor}}"
ls -la orchestrator_output > before.txt
python3 -m pytest -q
docker compose -p <your project> ps --format "{{.ID}} {{.Name}} {{.RunningFor}}"
ls -la orchestrator_output | diff before.txt -
git status --porcelain

# 2. A throwaway stack of its own
./docker_build.sh --tag stage1
python3 tools/stack_harness.py up --tag stage1
python3 tools/stack_harness.py health --project <printed name>
python3 tools/stack_harness.py down --project <printed name>
docker ps -a --filter label=com.docker.compose.project=<printed name>
docker network ls --filter label=com.docker.compose.project=<printed name>
docker volume ls --filter label=com.docker.compose.project=<printed name>
```
Expected: pytest ends green; the two `ps` listings show the same ids and uptimes that only grew;
the `diff` prints nothing and `git status --porcelain` shows only what it showed before the run
(remove `before.txt` afterwards). `up` prints a `dockingtest-xxxxxxxx` name, `health` exits 0,
`down` exits 0, and the three listings after it are empty.

## Negative and edge cases
- A connect that the test catches and ignores → the session still fails (A1).
- `socket.socketpair()` and `asyncio.run(...)` in the default tier → allowed, session passes (`G::test_socket_guard_allows_socketpair_and_the_asyncio_event_loop`).
- A connect under `-m integration` → not blocked; the live tier can work (`G::test_socket_guard_is_off_when_an_opt_in_tier_is_selected`).
- A non-docker subprocess in the default tier → runs normally (`G::test_docker_guard_leaves_other_processes_alone`).
- A file written to `tmp_path`, or created and removed in the repo during a test → not reported (`G::test_repo_write_guard_ignores_files_outside_the_repo_and_removed_files`).
- A new file inside the already-present, ignored `orchestrator_output/` → reported (A3); a guard reading only `git status --porcelain --ignored` would see the collapsed `orchestrator_output/` entry unchanged and miss it.
- `-k` naming opt-in tests without `-m` → nothing selected (A5); `-m acceptance` does not pull in `acceptance`+`docker` tests, `-m "acceptance and docker"` does.
- Deselected opt-in tests under `--fail-on-skip` → not counted as skips (`G::test_fail_on_skip_does_not_count_deselected_opt_in_tests`).
- Harness project names `docking_platform`, `mcp`, `dockingtest`, `test-dockingtest-1`, `` → `ValueError` (A14).
- `up()` on a project that already has containers → refused, running containers unchanged (A12).
- `health` on a removed project → non-zero (A15).
- Ratchet: missing base ref → non-zero (`R::test_ratchet_check_fails_on_a_missing_base_ref`); `baseline` with a pair not in the table → refused and `ruff.toml` byte-identical, accepted with `--initial`; a smaller report shrinks the table (`R::test_ratchet_baseline_*`).
- Contracts: a schema that violates the Draft 2020-12 metaschema → exit 1 naming the schema file; a consumer copy valid for v1 but not v2 passes with `PINNED_VERSION` 1 and fails with 2; an empty `contracts/` and this repo's own tree → exit 0 (`C::test_contract_checker_rejects_an_invalid_schema`, `C::test_consumer_copies_are_checked_against_their_pinned_version`, `C::test_an_empty_contracts_tree_passes`, `C::test_this_repositorys_contracts_pass`).

## Not covered
- A socket opened from a C extension that bypasses `socket.socket`, and docker started through `os.system`, `os.spawn*` or a `shell=True` string: the guards are specified for `socket.socket.connect/connect_ex` and `subprocess.Popen` argv only.
- Whether the guards hold on Linux is shown only by the CI `test` job (A8), not by a local check.
- Whether the lock hashes match PyPI and the images build on arm64: only the amd64 build on this host and in CI is exercised.
- Runtime behaviour of pdb2pqr, PROPKA and Dimorphite-DL (Stages 2–3); A21 proves import only.
- The CI event's base-commit selection for `ratchet` (which ref a pull request compares against) — read in review; A25 proves the tool, not the workflow expression.
- That `mypy_errors` equals the real mypy count is a manual comparison with the CI log (A24); mypy is not installed on the host.
- `docs/install.md` correctness for macOS and Linux installers beyond naming them; whether the README's tree is otherwise accurate (only the listed names and the absence of test counts are checked).
- The installer `--dry-run` step is checked in the workflow file; that it passes is seen only in a `build-installer` run (tag or manual trigger).
- A36's file check recognises tests that name a builder in their own body; a test receiving the session only through a fixture would not count.
- The docker-tier checks are not run in CI (plan deviation 2); they run at close on this host.
