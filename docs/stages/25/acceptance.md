# Stage 25 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 25`, or as a rewire by the
builder (playbook rule P-1.10, commit footer `Rewire: 25`).

Run: `python3 -m pytest tests/acceptance/25 -p no:cacheprovider` (host tier; add
`PLAYBOOK_RUN_ALL_SPECS=1` before the stage starts); the Docker checks:
`DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/25/test_stage25_docker.py -m docker -p no:cacheprovider`
(needs `./docker_build.sh --tag <tag> --test`; the two mutation checks take hours).

Files: `test_stage25_guards.py` (EC1, EC2), `test_stage25_ratchet.py` (EC3),
`test_stage25_installer.py` (EC4, EC5), `test_stage25_tiers_and_mutation.py` (EC6, EC7's command
line, EC8's host part), `test_stage25_locks.py` (EC9's host part), `test_stage25_docs.py` (EC10),
`test_stage25_docker.py` (EC6's GUI image, EC7 and EC8's real runs, EC9's installs); shared pieces
in `stage25_support.py`. Tools are imported as `tools.<name>` inside the checks, so the folder
collects before `tools/tiers.py` exists.

How the guard checks work: each runs a separate inner pytest session and reads its exit code and
its "test-suite guards" report. EC1 uses a generated project that loads this repository's
`pytest.ini` and `tests.conftest` (Stage 1's approach), with a logging `docker` stub first on PATH
so a missed route runs the stub, never the real CLI, and with the repository-write guard off (another
session writing into this working tree must not decide a network check). EC2 runs in a throwaway
git repository from `harness.guarded_repo`, whose guards watch that repository, so a probe can
rewrite and truncate a tracked file without touching this working tree. Every probe swallows the
guard's error and passes (the checks assert `1 passed`), so only the guard can fail the session.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1: each route fails the session even when swallowed, and the report names the node id: UDP `sendto` to 127.0.0.1; `os.system("docker version")`; `subprocess.run("echo hi && docker ps", shell=True)`; `sh -c "docker version"`; `asyncio.open_connection("127.0.0.1", port)` on Windows and on Linux | `test_stage25_guards.py::test_each_route_fails_the_session_and_the_report_names_the_test` (5 routes; runs on both OSes, no skip) | inner session: `1 passed`, exit ≠ 0, `test_probe.py::<test>` after the "test-suite guards" header |
| A2 | EC1: still allowed: `socketpair`, `asyncio.run` with no connection, a Python child, nested in-process sessions; the patched `socket.socket.connect` stays (Stage 22 reads its module) | `::test_what_the_guards_allowed_before_still_passes` | exit 0, `6 passed`: socketpair round trip, `asyncio.run` → 42, child prints 42, a nested `-m integration` session doing UDP + `os.system("docker version")` returns 0, a nested default session swallowing a UDP send returns ≠ 0 (its own violation, not the outer session's), `socket.socket.connect.__module__ == "tests.suite_plugin"` |
| A3 | EC1: the `-m integration` tier still passes | `::test_an_integration_session_may_use_every_route` | all 5 routes marked `integration`, run with `-m integration`: exit 0, `5 passed` |
| A4 | EC2: an in-place rewrite of a tracked file (`ruff.toml`), a truncation, a new file each fail and name the file; an in-process write also names the test | `::test_an_in_process_write_fails_the_session_naming_the_file_and_the_test` (3 cases) | exit ≠ 0, `1 passed`; one guard-report line holds both the file name and `test_probe.py::<test>` |
| A5 | EC2: a write by a child process names the file | `::test_a_child_process_write_fails_the_session_naming_the_file` (child appends to `ruff.toml`; child creates a file) | exit ≠ 0, `1 passed`, the file named in the report |
| A6 | EC2: `tmp_path`, a file created and removed, `.coverage*`, `.git/` still pass | `::test_tmp_path_transient_files_coverage_data_and_dot_git_still_pass`; control `::test_the_guarded_repo_passes_a_clean_session` | exit 0, `4 passed`; an empty session in the guarded repo passes and the repo has a tracked `ruff.toml` |
| A7 | EC2 / scope: "the docstring says so" (child processes out of reach) | `::test_the_plugin_docstring_says_child_processes_are_out_of_reach` | `tests/suite_plugin.py`'s module docstring mentions child processes |
| A8 | EC2: no unit test writes a probe into the live `orchestrator_output/` | `::test_no_unit_test_writes_a_probe_into_the_live_orchestrator_output_folder` (static) | no module under `tests/` outside the spec folders holds a repo-relative `orchestrator_output/...` string or joins `REPO`/`ROOT` with `"orchestrator_output"` (today: `tests/test_tiers_and_guards.py`) |
| A9 | EC3: `check --base` exits 1 and names the kind for: new `# noqa` in a file; new code on an existing `# noqa`; new `# type: ignore`; new `[lint] ignore`, `[lint] extend-ignore`, top-level `exclude`, `extend-exclude`; a family removed from `select`; `ruff.toml` deleted; `.importlinter` deleted; a one-line `ignore_imports = a -> b`; `allow_indirect_imports` turned on; a contract removed; one `(file, rule)` pair swapped for another | `test_stage25_ratchet.py::test_check_exits_1_and_names_the_kind_that_grew` (14 cases) | exit 1; among the lines the run prints that a no-change run against the same base does not, one names the kind (normalised: `noqa`; `type ignore`; `ignore`; `extend ignore`; `exclude`; `extend exclude`; `select`; `ruff toml` or `ruff baseline`; `importlinter`; `ignore imports` or `importlinter ignores`; `allow indirect imports`; `contract`; `ruff baseline` or `per file ignores`) |
| A10 | EC3: a shrink or an unrelated change exits 0 | `::test_a_shrink_or_an_unrelated_change_exits_0` (noqa removed, pair removed, ignore line removed, family added to `select`; README edited, code added above an existing `# noqa`, a new clean module) | exit 0 |
| A11 | Public interface: `check` exits 2 for an unknown ref | `::test_an_unknown_base_ref_exits_2` | exit 2 |
| A12 | EC3: `count`'s first two keys stay `ruff_baseline=N importlinter_ignores=N`, adjacent, in order | `::test_count_keeps_its_first_two_keys_adjacent_and_in_order` | first two `key=N` pairs are `ruff_baseline=3`, `importlinter_ignores=2` (the fixture's counts), whitespace-separated |
| A13 | EC4: the WSL probe is a seam the test world drives | `test_stage25_installer.py::test_is_wsl_follows_the_world` | `is_wsl(world)` is True with `installer_world(..., wsl=True)`, False with `wsl=False` |
| A14 | EC4: WSL, no `docker` on PATH: exits non-zero, names Docker Desktop's WSL integration, no `sudo`, no download, no daemon start | `::test_wsl_without_docker_refuses_with_the_integration_advice_and_installs_nothing` | exit ≠ 0; output has "Docker Desktop" and "WSL integration"; `world.fetched == []`; no process started except `docker` probes |
| A15 | EC4: WSL with `docker` answering carries on as on Linux | `::test_wsl_with_docker_answering_carries_on_as_on_linux` | same exit and the same processes, in the same order, as a plain Linux world (both reach `docker build`); no WSL advice |
| A16 | EC4: `docs/install.md` has a WSL line | `::test_the_install_guide_has_a_wsl_line` | a line with "WSL" and "integration" |
| A17 | EC5: access goes through one host object that `main` takes | `::test_main_takes_the_host_and_uses_the_one_it_is_given`, `::test_process_network_clock_and_platform_access_lives_in_one_host_object` (static) | `main` has keyword-only `host=None`; given one of two worlds, only that world sees the `get.docker.com` fetch and the processes; every `subprocess.run/Popen/...`, `shutil.which`, `urllib.request.urlopen/urlretrieve`, `time.sleep/time`, `platform.system/machine/release`, `os.environ/getenv`, `tempfile.mkdtemp` in `installer/install.py` sits in one top-level definition |
| A18 | EC5: `installer_world` builds a fake host, no `harness-ok` monkeypatch lines | `::test_installer_world_builds_a_host_instead_of_patching_the_installer` (static + signature) | its body calls no `monkeypatch.*`, `setattr` or `delattr`; it keeps `os_name, machine, run, which, downloads` and adds `wsl=False` |
| A19 | EC5: one function answers "is Docker usable"; `docker_problem` keeps its frozen signature and answers | `::test_one_function_answers_whether_docker_is_usable` (static), `::test_docker_problem_keeps_its_frozen_signature_and_answers` | `["docker", "info"/"--version"/"version", …]` lists appear in one top-level function; `docker_problem(os_name, *, run=None, which=None)` returns None when Docker answers |
| A20 | EC5: the Docker Desktop path is built once | `::test_the_docker_desktop_path_is_built_in_one_place` | the constant `"ProgramFiles"` occurs once in `installer/install.py` (twice today) |
| A21 | EC5: `--dry-run` prints `main`'s steps in `main`'s order | `::test_dry_run_prints_mains_steps_in_mains_order_and_does_nothing` | every `[i/N] <step>` of a real run (parenthesised text ignored) appears in the dry run's output in the same order; the dry run exits 0, starts no process, fetches nothing, writes no `.env` |
| A22 | EC5: Stage 19's frozen checks stay green unchanged | Manual: `python3 -m pytest tests/acceptance/19 -p no:cacheprovider` | all pass; `git diff stage-25-start -- tests/acceptance/19` shows only `Rewire: 25` changes, if any |
| A23 | EC6: `tools/tiers.py` holds image, pytest args and files per tier | `test_stage25_tiers_and_mutation.py::test_the_manifest_holds_each_image_tier_with_its_image_arguments_and_files` (4 tiers) | `TIERS[t].name == t`; `image` = `mcp-docking-ui-test` / `mcp-ligand-preparer-test` / `mcp-protein-preparer-test` / `mcp-ligand-preparer-test`, no tag; `pytest_args` and `files` are tuples of strings; every listed file exists |
| A24 | EC6: a host check fails when CI, CLAUDE.md or `docs/DOCKER_DEPLOYMENT.md` lists a different file set | `::test_the_ci_job_runs_the_manifests_file_set_in_the_manifests_image` (4), `::test_claude_mds_tier_bullet_lists_the_manifests_file_set` (4), `::test_docker_deployment_lists_only_manifest_file_sets` | with globs expanded, the job's one `docker run … pytest` step, the CLAUDE.md bullet, and every `mcp-*-test … pytest` command in the deployment page list exactly a tier's file set (the page's commands: a tier whose image they name); the job names the tier's image |
| A25 | Public interface: `command(tier, tag)` and the CLI | `::test_command_is_the_docker_run_of_the_tiers_image_arguments_and_files` (4), `::test_the_cli_prints_the_tiers_files_and_command` (4) | `command("<name>", T)` is a list starting `docker run`, naming `<image>:T`, then pytest with every `pytest_args` entry and file; `tools/tiers.py files <t>` prints the file set, `command <t> --tag T` prints `<image>:T` |
| A26 | EC6: the GUI tier's command loads the root `conftest.py`, so the spec gate | `test_stage25_docker.py::test_the_gui_tier_loads_the_spec_gate` (`-m docker`) | `command("gui", tag) + --collect-only -q --trace-config` exits 0 in `mcp-docking-ui-test:<tag>` and its output names `spec_gate` |
| A27 | EC7: `--tier chemistry|receptor|gui` runs mutmut in that tier's image with its test files | `test_stage25_tiers_and_mutation.py::test_mutate_with_a_tier_runs_once_in_that_tiers_image_with_its_test_files` (3, stubbed docker) | exit 0, exactly one `docker run`, naming only `<tier image>:T`, naming every tier file (globs: the pattern or all its matches) outside `--exclude` operands, keeping the `.env` and `ui_settings` excludes |
| A28 | EC7: `--acceptance <id>` adds the stage's spec folders | `::test_mutate_with_acceptance_adds_that_stages_spec_folders` | with `--acceptance 3 --acceptance 14`: one `docker run` in `mcp-docking-base-test:T` naming `tests/acceptance/3`, `tests/characterization/3`, `tests/acceptance/14`, `tests/contract/14` outside `--exclude` operands |
| A29 | EC7: with neither option, `mcp-docking-base-test:T` | `::test_mutate_with_no_option_keeps_the_base_test_image` | one `docker run`, only `mcp-docking-base-test:T` |
| A30 | EC7: real run, `--tier chemistry` reports fewer "no tests" than the host tier over `services/ligand_preparer/chemistry.py`; both numbers in the close report | `test_stage25_docker.py::test_the_chemistry_tier_reaches_mutants_the_host_tier_reports_as_no_tests` (`-m docker`); Manual: copy the printed `no tests: host tier N, chemistry tier M` line into the close report | both runs exit 0; host `no tests` > 0 and chemistry `no tests` < host; chemistry `killed` > 0 |
| A31 | EC8: `tools/` is a regular package; every test imports `tools.<name>`; frozen helpers rewired | `test_stage25_tiers_and_mutation.py::test_tools_is_a_regular_package`, `::test_each_tool_imports_as_tools_dot_name` (6), `::test_no_test_loads_a_tool_by_file_path` (static) | `tools.__file__` set and `tools.__path__` is the repo's `tools/`; `import tools.<name>` works in a fresh interpreter for ratchet, ci_guard, build_status_page, stack_harness, redocking, tiers; no module under `tests/` both calls `spec_from_file_location`/`SourceFileLoader` and names a `tools/` file |
| A32 | EC8: `mutate.sh --tag T tools/ratchet.py` attributes mutants | `test_stage25_docker.py::test_mutation_over_the_ratchet_is_attributed_to_tests` (`-m docker`) | exit 0; no "trampoline" in the output; no line with both `cmd_check` and `no tests`; `killed` > 0 |
| A33 | EC8: `tools/build_status_page.py --help` prints usage and writes nothing | `test_stage25_tiers_and_mutation.py::test_build_status_page_help_prints_usage_and_writes_nothing` | exit 0, "usage" in stdout, every file under `docs/status/` keeps its size and mtime |
| A34 | EC9: `requirements/tools.in` → hashed `requirements/tools.txt` (import-linter, mutmut, uv) | `test_stage25_locks.py::test_the_tools_lock_pins_import_linter_mutmut_and_uv_with_hashes` | the `.in` names the three; the `.txt` locks them and every entry has a `--hash=sha256:` |
| A35 | EC9: CI's import-linter, `mutate.sh`'s mutmut and `lock_requirements.sh`'s uv installs use `--require-hashes` | `::test_every_pip_install_requires_hashes_and_the_tools_come_from_the_tools_lock` (ci.yml, mutate.sh, lock_requirements.sh) | every `pip install` there has `--require-hashes`, none installs `import-linter==`/`mutmut==`/`uv==`, one installs `tools.txt` |
| A36 | EC9: `lock_requirements.sh` runs in `python:3.12-slim` by digest | `::test_lock_requirements_runs_in_python_312_slim_by_digest`, `::test_lock_requirements_tools_compiles_the_tools_lock_in_the_pinned_image` (stubbed docker) | `python:3.12-slim@sha256:<64 hex>` and no tag-only reference; `lock_requirements.sh tools` makes one `docker run` in that image, compiling `tools.in`, with `--require-hashes` |
| A37 | EC9: the `secrets` job sets `GITLEAKS_VERSION` to pre-commit's gitleaks version | `::test_the_secrets_job_pins_the_gitleaks_version_pre_commit_uses` | job or step `env.GITLEAKS_VERSION` equals pre-commit's `rev` (`v` prefix ignored; `8.18.0` today) |
| A38 | EC9: the base test image has `jsonschema`: `tests/contract/14` and `tools/check_contracts.py` run in it; the locks install in the images | `test_stage25_docker.py::test_the_base_test_image_runs_the_contract_suite_and_the_contract_checker`, `::test_the_tools_lock_installs_with_hashes_in_the_pinned_image` (`-m docker`) | both exit 0 in `mcp-docking-base-test:<tag>`; `pip install --require-hashes -r requirements/tools.txt` in the pinned slim image, then `lint-imports --help`, `import mutmut`, `uv --version` succeed |
| A39 | EC10: no stage id, review id or `.scratch/` pointer in the contract changelogs, `LIGAND_PREPARATION.md`, `PROTEIN_PREPARATION.md`, `docs/benchmarks/redocking.md`, `DOCKING_PARAMETERS.md` | `test_stage25_docs.py::test_the_page_carries_no_stage_id_review_id_or_scratch_pointer` (4), `::test_the_contract_changelog_carries_no_history_tag` (7 contract pages' `## Changelog`) | no match of `Stage(s) N[x]`, `RN` / `RN-M`, `.scratch/` |
| A40 | EC10: `docs/security.md` keeps its SEC rows' "Stage N" and loses the rest | `::test_security_keeps_only_its_sec_rows_stage_numbers` | no line without a `SEC-NN` id carries a history tag; the SEC rows still name stages |
| A41 | EC10: `DOCKING_PARAMETERS.md`'s headings read "Step 1: …" to "Step 5: …" | `::test_docking_parameters_headings_are_steps_1_to_5` | headings `Step 1:` … `Step 5:` in order; no `Stage N` heading |
| A42 | EC10: every `#anchor` link between the repo's Markdown pages resolves | `::test_every_anchor_link_between_the_markdown_pages_resolves`, `::test_the_pages_linking_into_docking_parameters_still_do` (6 pages) | every `](page.md#a)` / `](#a)` between tracked `.md` files, outside code, matches a GitHub heading anchor or `<a id/name>` of its target; API, MOLDINA_DOCKING, PROTEIN_PREPARATION, GETTING_STARTED, GUI_GUIDE and DOCKING_PARAMETERS's own table of contents still link into DOCKING_PARAMETERS and resolve |
| A43 | Quality: the full host suite is green with the new guards | Manual: `python3 -m pytest -q -p no:cacheprovider` (one session in the tree) | exit 0, no "test-suite guards" section |

## Real-data run (performed by the owner)
```
./docker_build.sh --tag s25 --test
tools/mutate.sh --tag s25 --tier chemistry --acceptance 3 services/ligand_preparer/chemistry.py
tools/mutate.sh --tag s25 services/ligand_preparer/chemistry.py
```
Expected: the first mutation run reports killed and survived mutants and a smaller `no tests`
count than the second (host tier); both counts go in the close report.

```
python3 -m pytest -q -p no:cacheprovider
```
Expected: green, with no "test-suite guards" section.

In a WSL distro with Docker Desktop's WSL integration **off** for it: `python3 installer/install.py`
prints advice naming Docker Desktop's WSL integration, exits non-zero, asks for no sudo password and
downloads nothing. With the integration **on**: it carries on as on Linux (`[1/5] Checking Docker...`
and onwards).

## Negative and edge cases
- A route the guard misses runs the logging stub, never the real `docker` (A1).
- A nested default-tier session's violation fails that nested session only; the session around
  it passes (A2).
- With an opt-in tier selected no route is blocked (A3).
- A child process's write is still caught at session end, naming the file (A5).
- A file created and removed, `.coverage*`, `.git/`, `tmp_path` → no failure (A6).
- Moving an existing `# noqa` down the file, adding a clean module, adding a rule family to
  `select` → ratchet exit 0 (A10); the swapped `(file, rule)` pair keeps every total equal and
  still fails (A9).
- `ruff.toml` or `.importlinter` missing at HEAD → exit 1, not a count of 0 (A9).
- WSL with Docker answering → the same processes as plain Linux (A15).
- `--dry-run` starts nothing and writes no `.env` (A21).
- A tier glob (`tests/test_nicegui_*.py`) and its matches count as the same file set (A24, A27).
- An anchor into a missing page counts as broken (A42).

## Harness needed
Functions in `tests/harness/` these checks call that do not exist yet; the builder adds them.
- `guarded_repo(root: Path, files: Mapping[str, str]) -> Path`: at *root* (created), a throwaway
  git repository with one commit holding this suite's `pytest.ini`, a tracked `ruff.toml`, the
  suite plugin exactly as `tests/conftest.py` loads it (copied, so its guards watch *root*: the
  `tests` package files the plugin needs), a root `conftest.py` with
  `pytest_plugins = ["tests.conftest"]`, and *files* (test modules, written as given); returns
  *root*. The checks run `python -m pytest -p no:cacheprovider --basetemp <outside root> <file>`
  with `cwd=root`, `PYTHONPATH=root` and `DOCKING_REPO_WRITE_GUARD=on`.
- `installer_world(monkeypatch, root, *, os_name, machine, run, which, downloads, wsl=False)`:
  today's keywords plus `wsl` (the world's kernel release names `microsoft` when True); returns the
  world, which is a host `installer.install.main(argv, host=world)` and `install.is_wsl(world)`
  accept (`tests/installer_fakes.World` with the host methods). Built without patching module
  attributes (A18).

## Conflicts with frozen checks
- none found. Checked against: Stage 1's guard, ratchet, CI and docs checks
  (`ruff_baseline=(\d+)\s+importlinter_ignores=(\d+)` and "names `ruff_baseline`" are kept by A9 and
  A12; SEC rows keep "Stage N", A40), Stage 16 and 17's `docs/security.md` checks (R0-56/R0-57 may stay
  inside their SEC rows), Stage 18's `mutate.sh` checks (A29 keeps the base test image), Stage 19's
  installer checks (A22), Stage 22's `socket.socket.connect.__module__ == "tests.suite_plugin"` (A2
  pins the same).
- Constraints the builder must respect (not conflicts): the connect patch stays defined in
  `tests/suite_plugin.py` itself (Stage 22 reads `__module__`); Stage 19's checks call `main([...])`
  and `install_docker(...)` without a host inside `installer_world`, so the world must reach `main`
  as its default host without the harness patching the installer (A18).
- Stage 1's frozen `test_repo_write_guard_fails_the_session_on_a_new_repo_entry` still writes a
  probe into the live `orchestrator_output/`; it is an acceptance test, so EC2's "no unit test"
  (A8) does not cover it, and the live-stack interference R1-12 describes remains through that one
  check.

## Not covered
- "used to" history in the R10 pages (EC10): not checked mechanically; the pages use "used to"
  in present-tense prose ("used to exercise a miss"), so a pattern would flag those. The reviewer
  reads the five pages.
- EC10's "the three that are already broken today": at `3e84d03` both
  `#determining-docking-box-parameters` links resolve (`## Determining Docking Box Parameters`,
  `docs/DOCKING_PARAMETERS.md:573`) and no tracked file links to `#docking`; A42 checks every anchor
  link, so whatever the three are, they are covered. Proposed rewording: "… resolves every `#anchor`
  link between the repo's Markdown pages, the ten links into those headings included."
- EC1's asyncio route on the other OS: each run exercises the host it runs on; Linux is shown by
  the CI `test` job's ubuntu leg, Windows by the owner's host and the windows-latest leg.
- EC7's `--tier receptor` and `--tier gui`, and `--acceptance`, are checked at their command line
  (A27, A28), not by a real mutmut run; only the chemistry tier is run for real (A30). A27 and A28
  read the test files and spec folders from the `docker run` command line, so they are passed there
  rather than worked out inside the container.
- The static checks (A8, A17's AST half, A18, A19, A20, A31's path-load half) read source text:
  they show where access and probes live, not that every runtime path uses them; the behavioural
  halves (A14, A15, A17, A21) cover the paths `main` takes.
- Running A33 before the fix rebuilds `docs/status/status.html` (an ignored file) from
  `status.json`, which is what `--help` does today.
