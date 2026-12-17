# Stage 18 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 18`, or as a rewire by the
builder (playbook rule P-1.10, commit footer `Rewire: 18`).

Folder: `tests/acceptance/18/` (`stage18_support.py` holds the stated targets and helpers).
Host tier: `python3 -m pytest tests/acceptance/18 -p no:cacheprovider`. Docker tier, after
`./docker_build.sh --tag <t>` and `./docker_build.sh --tag <t> --test`:
`DOCKING_IMAGE_TAG=<t> python3 -m pytest tests/acceptance/18 -m docker -p no:cacheprovider`
(EC5's "before" is `:s17`; `DOCKING_BASELINE_TAG` overrides it).

The build scripts and `tools/mutate.sh` are checked on the host tier by running them with a
stand-in `docker` first on `PATH` that records its arguments and exits 0 printing nothing
(`stage18_support.fake_docker`: a POSIX `docker` script, and `docker.cmd` for PowerShell on
Windows). A script must therefore not need output from `docker` to decide what to build.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1: every `FROM` naming an image without `${…}` ends in `@sha256:<64 hex>` | `test_stage18_pins.py::test_every_literal_from_ends_in_a_sha256_digest`, `::test_the_repository_has_the_dockerfiles_this_check_reads` | Every tracked Dockerfile and `docker/test.Dockerfile` read; each literal `FROM` (not `scratch`, not an earlier build stage) carries a digest |
| A2 | EC1 / Scope: the base keeps `python:3.12-slim`, tag named | `test_stage18_pins.py::test_the_base_still_builds_from_python_3_12_slim_and_says_so` | `FROM python…@sha256:…`; `3.12-slim` appears in the reference or a comment |
| A3 | EC1: compose's `ollama` image ends in a digest; Scope: tag in a comment | `test_stage18_pins.py::test_composes_ollama_image_ends_in_a_digest_with_its_tag_in_a_comment` | `ollama/ollama…@sha256:<64 hex>`, with `ollama/ollama:<tag>` in the reference or a comment in its block |
| A4 | EC2: every `uses:` ends in `@<40 hex>`; Scope: version in a comment | `test_stage18_pins.py::test_every_action_is_pinned_by_a_40_hex_sha`, `::test_every_pinned_action_names_its_version_in_a_comment` | No tag-pinned action in any workflow; each `uses:` line carries a `# v…` comment |
| A5 | EC2: top-level `permissions: contents: read` in every workflow | `test_stage18_pins.py::test_every_workflow_declares_top_level_contents_read` (one per workflow) | `permissions == {"contents": "read"}` in `build-installer.yml`, `ci.yml`, `tests.yml` (and any workflow added later) |
| A6 | EC2: no job widens it beyond what it uses | `test_stage18_pins.py::test_no_job_widens_the_permissions_to_a_write_scope` | A job-level `permissions:` names only `read`/`none` scopes; no `write`, `write-all` or `read-all` |
| A7 | EC3: PyInstaller `==` from a hashed `requirements/installer.txt` | `test_stage18_pins.py::test_pyinstaller_is_pinned_exactly_with_hashes_in_its_own_lock` | `installer.in` pins `pyinstaller==V`; `installer.txt` locks the same V; every entry hashed |
| A8 | EC3: installed with `--require-hashes` in `installer/build.sh` and `build-installer.yml` | `test_stage18_pins.py::test_the_installer_build_script_installs_pyinstaller_from_the_hashed_lock`, `::test_the_installer_workflow_installs_pyinstaller_from_the_hashed_lock` | Every `pip install` there has `--require-hashes -r requirements/installer.txt` and names no package outside a lock |
| A9 | EC3 on every OS leg | Manual: `gh workflow run build-installer.yml --ref <branch>`, then `gh run watch` | All three legs (ubuntu, windows, macos) green: the hashed lock installs on each platform and the `--dry-run` step passes |
| A10 | EC4 (locks): no runtime lock pins test tooling | `test_stage18_test_tooling.py::test_no_runtime_lock_pins_test_tooling` (base, ligand-preparer, protein-preparer, ui; `.in` and `.txt`) | None pins `pytest`, `pytest-*`, `coverage` or `mutmut` |
| A11 | EC4: `pip list` in the base and five runtime images shows no test tooling | `test_stage18_images.py::test_no_test_tooling_is_installed_in_the_image` (docker, 6 images) | `installed_packages(<image>:<t>)` is non-empty and holds none of them |
| A12 | EC4: `which gcc g++ cc make cmake git` finds nothing; `curl` exists | `test_stage18_images.py::test_no_compiler_or_build_tool_is_on_the_path_and_curl_is` (docker, 6 images) | Every compiler/build tool `None`; `curl` has a path |
| A13 | EC4: each service's compose healthcheck passes in a throwaway stack | `test_stage18_images.py::test_every_services_compose_healthcheck_passes_in_a_throwaway_stack` (docker) | Four tool services and `ui` started from `:<t>` in a `dockingtest-*` project: docker reports each `healthy`, and `stack.health()` (curl inside the container) answers for each |
| A14 | Scope (CF-5): what each image runs still loads without the build layers | `test_stage18_images.py::test_the_libraries_the_service_runs_still_load` (docker, 5 images), `::test_the_moldina_binary_finds_every_library_it_links` | Each service's imports (RDKit with `Draw`, Meeko, gemmi, Open Babel, pdb2pqr, PROPKA, NiceGUI…) exit 0; `moldina --help` prints its usage, no "error while loading shared libraries" |
| A15 | EC5: each runtime image smaller than its `:s17` size | `test_stage18_images.py::test_each_runtime_image_is_smaller_than_at_s17` (docker, 5 images) | `image_size(<image>:<t>) < image_size(<image>:s17)` |
| A16 | EC5: earlier stages' image-size ceilings still hold | `test_stage18_images.py::test_the_image_size_ceilings_earlier_stages_set_still_hold` (docker) | rcsb-downloader ≤ 1 989 096 923, moldina-runner ≤ 2 007 084 130, docking-ui ≤ 2 198 038 204 (Stage 1 EC5); protein-preparer ≤ 1 960 000 000 (Stage 2 EC8); ligand-preparer ≤ 1 958 000 000 (Stage 3 EC12) |
| A17 | EC5: sizes before and after recorded in the close report | `test_stage18_inputs_and_vendor.py::test_the_close_report_records_each_runtime_images_size_before_and_after` (5 images) | The stage file's `## Close report` names `s17` and, on a line naming each runtime image, two sizes. Fails until `/close-stage` |
| A18 | EC6: `docker/test.Dockerfile` is the overlay | `test_stage18_test_tooling.py::test_the_test_overlay_builds_on_the_image_it_is_given_and_installs_the_hashed_test_lock` | `ARG IMAGE` before `FROM ${IMAGE}`; installs `requirements/test.txt` with `--require-hashes` |
| A19 | EC6: `requirements/test.in`/`.txt` hold pytest and its plugins; root `requirements.txt` includes it | `test_stage18_test_tooling.py::test_the_test_lock_pins_pytest_and_its_plugins_with_hashes`, `::test_the_host_entry_point_includes_the_test_lock` | pytest, pytest-mock, pytest-cov, pytest-asyncio pinned in both at the same versions, all hashed; `-r requirements/test.txt` in `requirements.txt` |
| A20 | EC6: `docker_build.sh --test --tag <t>` builds `mcp-<service>-test:<t>` for each image | `test_stage18_test_tooling.py::test_docker_build_sh_with_test_builds_a_test_image_of_every_image` | Exit 0; for each of the six images a `docker build` with `docker/test.Dockerfile`, `-t mcp-<x>-test:<t>` and `IMAGE=mcp-<x>:<t>`, after that image's own build if the run builds it |
| A21 | EC6: `docker_build.ps1 -Test -Tag <t>` likewise | `test_stage18_test_tooling.py::test_docker_build_ps1_with_test_builds_a_test_image_of_every_image` | As A20 (skips only where neither `pwsh` nor `powershell` exists) |
| A22 | EC6 edge: a plain build makes no test image | `test_stage18_test_tooling.py::test_docker_build_sh_without_test_builds_no_test_image` | `--tag <t>` alone builds the six runtime images and never uses the overlay |
| A23 | EC6: a test image is built on its runtime image and has pytest and the plugins `test.txt` pins | `test_stage18_images.py::test_the_test_image_is_built_on_its_runtime_image`, `::test_the_test_image_has_pytest_and_every_plugin_the_test_lock_pins`, `::test_pytest_runs_in_the_base_test_image` (docker) | Test image layers start with the runtime image's; every `test.txt` pin installed at its version; `python -m pytest --version` exits 0 |
| A24 | EC7: the four CI image jobs run on test images built from this stage's Dockerfiles | `test_stage18_test_tooling.py::test_each_image_tier_job_runs_pytest_in_a_test_image_it_builds` (4 jobs) | Every `docker run … pytest` names only `mcp-*-test` images; the job runs `docker_build.sh … --test` |
| A25 | EC7: those jobs pass | Manual: `gh run list --workflow tests.yml --commit $(git rev-parse HEAD)`, then `gh run view <id>` | `gui-tier`, `chemistry`, `receptor-chemistry`, `real-docking` all green on the stage's last commit, none skipped (`--fail-on-skip`) |
| A26 | EC7 / Scope: CLAUDE.md tier commands and compose's `script-runner` use test images | `test_stage18_test_tooling.py::test_the_claude_md_tier_commands_name_test_images` (GUI, Chemistry, Receptor, Real dock), `::test_composes_script_runner_uses_the_base_test_image` | Each bullet names only `mcp-*-test` images; `script-runner` image is `mcp-docking-base-test:${DOCKING_IMAGE_TAG:-latest}` |
| A27 | EC7: `tools/mutate.sh --tag <t>` uses the test base | `test_stage18_test_tooling.py::test_mutate_sh_runs_mutmut_in_the_base_test_image_of_its_tag` | Exit 0; its docker call names `mcp-docking-base-test:<t>`, never `mcp-docking-base:<t>` |
| A28 | EC7: `tools/mutate.sh --tag <t>` runs on the test images | `test_stage18_images.py::test_mutate_sh_runs_on_the_stage_test_images_without_touching_the_tree` (docker) | `tools/mutate.sh --tag <t> common/http_retry.py` exits 0, prints results, working tree unchanged |
| A29 | EC8: `openbabel-wheel` locked for ligand-preparer, not protein-preparer | `test_stage18_test_tooling.py::test_openbabel_is_locked_for_the_ligand_preparer_only` | In `ligand-preparer.in`/`.txt`; not in `protein-preparer.txt` nor `chemistry.in` |
| A30 | EC8: `obabel` runs in the ligand-preparer image (and not installed in protein-preparer) | `test_stage18_images.py::test_obabel_runs_in_the_ligand_preparer_image`, `::test_openbabel_is_not_installed_in_the_protein_preparer_image` (docker) | `obabel -V` exits 0 printing "Open Babel"; protein-preparer's packages lack `openbabel-wheel` |
| A31 | EC9: sha256 equals `VENDOR.json`'s, which names version, source, licence | `test_stage18_inputs_and_vendor.py::test_the_vendor_record_names_name_version_source_licence_and_sha256`, `::test_the_vendored_file_matches_its_recorded_sha256` | All five keys filled; `source` is https; `sha256` (64 hex) equals the file's hash |
| A32 | Scope (EC9): the licence file the header names is vendored beside it | `test_stage18_inputs_and_vendor.py::test_the_licence_file_the_header_names_is_vendored_beside_it` | `3Dmol-min.js.LICENSE.txt` (the name the header gives) exists beside it, non-empty, committed |
| A33 | EC10: the helper names each image's Dockerfile chain, locks and copied paths | `test_stage18_inputs_and_vendor.py::test_image_inputs_name_the_dockerfile_chain_the_locks_and_the_copied_paths` (6 images and 6 test images), `::test_every_input_is_a_tracked_repository_path` | Each contains at least the hand-derived chain, locks and code in `stage18_support` (test images also `docker/test.Dockerfile`, `requirements/test.txt`); every input is tracked |
| A34 | EC10 negative: attribution is per image | `test_stage18_inputs_and_vendor.py::test_a_runtime_image_is_not_attributed_another_images_or_the_test_overlays_inputs` (6 images) | No runtime image's inputs include another service's Dockerfile, lock or code, nor the test overlay or test lock |
| A35 | EC10: changing only `docker/base.Dockerfile` attributes a change to every image | `test_stage18_inputs_and_vendor.py::test_a_change_to_only_the_base_dockerfile_is_attributed_to_every_image` (12 images) | The last commit touching `docker/base.Dockerfile` is in `git log -- <image_inputs(image)>` for each |
| A36 | EC11: no `w/crlf` for any path an image copies | `test_stage18_inputs_and_vendor.py::test_no_path_an_image_copies_is_checked_out_with_crlf` | `git ls-files --eol` over every copied file (inputs minus Dockerfiles) shows no `w/crlf` |
| A37 | Scope (EC11): `.gitattributes` keeps them at LF on any platform | `test_stage18_inputs_and_vendor.py::test_gitattributes_keeps_every_copied_text_file_at_lf` | Every copied text file has `eol=lf` in its attributes (binary `i/-text` and empty `i/none` exempt) |
| A38 | Scope: moldina-runner comments corrected | `test_stage18_test_tooling.py::test_moldina_runner_dockerfile_no_longer_claims_to_compile_moldina` | No "compiled from source", "placeholder", "build moldina from source" in the Dockerfile |
| A39 | Q5 (every base image and action pinned) | A1–A6 | as above |
| A40 | Q6 (suite trustworthiness): host-tier checks open no socket, start no real `docker`, write nothing to the repo | the host tier itself | `python3 -m pytest tests/acceptance/18 -p no:cacheprovider` passes with the suite guards active |

## Real-data run (performed by the owner)
```
git worktree add ../dp-s18 <stage's last commit> && cd ../dp-s18
./docker_build.sh --tag s18
./docker_build.sh --tag s18 --test
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace mcp-ligand-preparer-test:s18 python -m pytest <the chemistry-tier files from CLAUDE.md> -p no:cacheprovider --fail-on-skip
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace -e MOLDINA_PATH=/workspace/Moldina/moldina mcp-ligand-preparer-test:s18 python -m pytest tests/test_real_docking.py -m image -p no:cacheprovider
python3 tools/stack_harness.py up --tag s18        # prints dockingtest-<id>
python3 tools/stack_harness.py health --project dockingtest-<id>
DOCKING_IMAGE_TAG=s18 python3 -m pytest tests/validation -m validation -p no:cacheprovider   # the three complexes, 1HSG among them (~6 min)
python3 tools/stack_harness.py down --project dockingtest-<id>
for i in mcp-docking-base mcp-rcsb-downloader mcp-ligand-preparer mcp-protein-preparer mcp-moldina-runner mcp-docking-ui; do echo "$i $(docker image inspect -f '{{.Size}}' $i:s17) $(docker image inspect -f '{{.Size}}' $i:s18)"; done
DOCKING_IMAGE_TAG=s18 python3 -m pytest tests/acceptance/18 -m docker -p no:cacheprovider
```
Expected: both builds succeed in a fresh worktree (the CRLF trap of a Windows worktree is gone);
the chemistry tier and the real dock pass in the `-test` images with no skip; `health` reports all
four services healthy; the redocking tier (1HSG included) passes its gates; each runtime image's `:s18` size is below
its `:s17` size (recorded in the close report); the Docker-tier checks of this folder pass.

## Negative and edge cases
- A `FROM` naming an earlier build stage, `scratch` or a `${…}` argument → exempt from the digest
  rule (A1); `FROM ${IMAGE}` in the overlay is the documented case.
- A local action (`uses: ./…`) → exempt from the SHA rule (A4); none exists today.
- A job-level `permissions:` that names a write scope, `write-all` or `read-all` → fails (A6).
- A `pip install pyinstaller` next to the lock install → fails (A8: no package outside a lock).
- `pytest-asyncio` left in `ui.in`, or `coverage` left in `base.txt` as a transitive pin → fails
  (A10).
- `docker_build.sh --tag <t>` without `--test` → no overlay build (A22).
- A test image built before the runtime image it layers on → fails (A20).
- `tools/mutate.sh --tag <t>` still running in the runtime base → fails (A27).
- A runtime image attributed the test lock or another service's lock → fails (A34).
- A copied text file without an `eol=lf` rule on a Linux checkout (where `w/crlf` never shows) →
  fails through the attribute (A37).
- A vendored file edited without updating `VENDOR.json` → hash mismatch (A31).

## Harness needed
Functions in `tests/harness/images.py` these checks call that do not exist yet; the builder adds
them. Images are named `<repository>:<tag>`; nothing builds an image.
- `image_size(ref: str) -> int`: `docker image inspect` `.Size` of *ref*, in bytes.
- `run_in_image(ref: str, *argv: str) -> subprocess.CompletedProcess`: `docker run --rm --network
  none --entrypoint argv[0] ref argv[1:]`, text output captured, not raising on a non-zero exit.
- `installed_packages(ref: str) -> dict[str, str]`: `{distribution name: version}` of what pip has
  installed in *ref* (`pip list`/`pip freeze` in the image).
- `which(ref: str, *programs: str) -> dict[str, Optional[str]]`: each program's path on the
  image's `PATH`, `None` when absent (one container for all programs).
- `image_inputs(image: str) -> list[Path]`: for an image name without tag (`mcp-ligand-preparer`,
  also the test images `mcp-<x>-test`), every repository path that is an input of the image:
  its Dockerfile chain (through `mcp-docking-base`, and `docker/test.Dockerfile` for a test
  image), the lock files it installs and the paths it copies; paths relative to the repository
  root (absolute paths under it are accepted too), directories as directories.
- `stack_of(tag: str, *services: str) -> ThrowawayStack`: a `tools/stack_harness.ThrowawayStack`
  of *services* (compose names, `ui` allowed) at image tag *tag*, not yet started; `with` starts
  it (`up --wait`) and tears it down. Needed because the `throwaway_stack` fixture starts the
  four tool services only, and EC4 asks for every service's healthcheck, the GUI's included.

## Conflicts with frozen checks
The owner decides each at approval (amend the earlier stage, or change this design).
- Stage 2: `tests/acceptance/2/test_stage2_images.py::test_the_protein_preparer_adds_no_dependency`
  (docker tier, `DOCKING_IMAGE_TAG` against `:stage1`). Its second assertion reads
  `after[name]` for every package of the `:stage1` image whose version differs; this stage
  removes pytest, pytest-mock, pytest-cov and their dependencies (coverage, iniconfig, pluggy,
  pygments, as far as only pytest needs them) and `openbabel-wheel` from the protein-preparer
  image (EC4, EC8), so on `:s18` it fails with a `KeyError`. Proposed: `/amend-acceptance 2` so
  the check allows removals ("adds no dependency" = nothing added or changed), or so it runs only
  on an image built from `stage-2-done`.
- Stage 3: `tests/acceptance/3/test_stage3_images.py::test_the_ligand_preparer_adds_no_dependency`
  — the same shape against `:stage2`; the removal of the test tooling fails it on `:s18`. Same
  proposal (`/amend-acceptance 3`).
- Stage 3: `tests/acceptance/3/test_stage3_images.py::test_the_four_other_images_own_layers_do_not_grow[mcp-protein-preparer]`
  may fail: with Fork 2's recommended option the X libraries move from the base into the preparer
  images, which grows the protein-preparer's own layers over the base (offset, by an amount not
  known before the build, by `openbabel-wheel` leaving). This is R1-35's family, which the stage
  leaves open; the close report should say which way it went.
- Precondition, not a contradiction: `tests/acceptance/1/test_stage1_contracts_guard_ci_docs.py::test_mutate_runs_mutmut_on_http_retry_without_touching_the_working_tree`
  runs `tools/mutate.sh --tag stage1`; after this stage that needs `mcp-docking-base-test:stage1`
  (`./docker_build.sh --tag stage1 --test`, which layers today's overlay on the `:stage1` base).
  Likewise every Docker-tier check that runs `script-runner` in a throwaway stack (Stages 13, 16,
  17 and the validation tier) needs `mcp-docking-base-test:<tag>` built.
- No conflict found with: Stage 1's lock, Dockerfile, compose-tag and CI checks (`requirements.txt`
  may include more locks; `test.Dockerfile` is not one of `SERVICE_DOCKERFILES`; `mcp-ligand-preparer-test`
  still contains the substring `mcp-ligand-preparer`); Stage 2's and Stage 3's CI-leg checks (same
  substring reasoning, `chemistry:` still before `receptor-chemistry:`); Stage 2's `.gitattributes`
  golden rule; Stage 3's chemistry tests and `tests/characterization/2` (unchanged; they run in the
  test images); Stage 15's checks (its `python:3.12-slim` is a `docker run` argument, not a `FROM`).

## Not covered
- EC2's "beyond what it uses" is checked as "no write scope at all", which is right only while no
  job writes to the repository, packages, issues or pull requests (true today). A future job that
  needs a write scope needs an amendment that names it. Fork 3 (`pull-requests: read` for
  gitleaks) is a read scope and passes A6.
- EC7's "pass on test images" is proven by CI (A25, manual): the host tier only sees the wiring.
- EC4 and EC5 are only as strong as the images `DOCKING_IMAGE_TAG` names; they prove the criteria
  for images built from the stage's last commit, which the real-data run builds.
- A digest pins the base layer, not `apt-get update` (out of scope by design); bit-for-bit
  reproducibility of two builds is not checked.
- The sha256 in `VENDOR.json` is checked against the file, not against the upstream release; that
  the recorded `version` and `source` are the true origin is a review item.
- A17 checks that sizes are recorded, not that the recorded numbers match a measurement.
- The fake-`docker` checks (A20–A22, A27) show what the scripts ask Docker to do, not that the
  builds succeed; the real-data run and A23/A28 cover that.
