# Stage 17 — F2: path confinement and input bounds

Status: IN PROGRESS
Batch: 15 16 17 → review R6
Design approved 2026-12-16 (`/approve-stage 15 16 17`; the planning decisions in "Open defects and triggers" as proposed)

Kind: **defect** · Module: M1 (confinement) and M3 (markdown escaping) · Closes: SEC-02's
confinement half (its authentication half shipped in Stage 13), SEC-05, SEC-08, R0-56, R0-57
(`.scratch/r0-baseline/issues/06-stage-f-security-hardening.md`), R5-24 (request body size) and
`.scratch/stage4-findings/issues/02` (five-character component ids)

## Goal
A caller that reaches a tool service must not be able to write outside the Job folder it was given,
and a path or name coming from a result, an upload or an LLM must not be able to point anywhere
else.

## Scope
- In: one path-confinement rule in `MCPServer`, applied to every path argument a Tool declares
  (`save_dir`, `output_dir`, `receptor_path`, `ligand_paths`, `protein_paths`,
  `pose_results[].output_path`); a request-body limit on the services; `from_container_path`
  refusing paths outside its root, and the results viewer refusing a path outside its Job folder;
  `sanitize_filename` made injective over an allow-list and `validate_pdb_id` ASCII-only;
  `ligand_folder` limited to allowed roots with a file-count cap; markdown escaping for
  LLM-extracted IDs, upload names, exception text and `first_error`, with NiceGUI's sanitising
  pinned by a test.
- In, found at planning: the scripts that call Tools directly (`benchmark_docking.py`,
  `example_complete_workflow.py`, `example_prepare_ligand.py`) move their paths inside one work
  folder under an allowed root, so they keep working; `tools/redocking_run.py` already does
  (`/app/cache/validation/<pdb>`).
- Folded in at planning: R5-24 (waitress buffers up to 1 GiB, 1073741824 bytes by default, checked in
  `mcp-docking-base:latest` 2026-12-16, before the auth check) and stage4-findings 02
  (five-character component ids).
- Out: credentials and Host checks (Stage 16); the shared secret (Stage 13); supply chain
  (Stage 18).

## Exit criteria
Sharpened at planning (2026-12-16); the numbers are the acceptance checks.
1. **Confinement rule.** A service's *path roots* are `ServerSettings.path_roots` (env
   `MCP_PATH_ROOTS`, `os.pathsep`-separated; default `/app/orchestrator_output`, `/app/demo_output`,
   `/app/cache/validation`). A *work folder* is a first-level directory under a path root (a Job
   folder under `/app/orchestrator_output`). Each path argument must be absolute and must resolve
   (symlinks followed, `..` collapsed) to a work folder or a path below one (a path root itself is
   refused), and all path arguments of one call must lie in the same work folder. The rule judges
   where a path resolves, not whether it exists: a missing input inside the work folder still
   reaches the handler, which reports it as today. A Tool whose path
   argument had a relative default (`download_structures.save_dir`, `prepare_ligands.output_dir`)
   now declares it required and refuses a call that omits it with -32602. Otherwise the call is answered -32602 with a message naming
   the argument, before the handler runs, and nothing is written or created.
2. **Every Tool, every path argument.** EC1 holds for the five Tools with path arguments
   (`download_structures.save_dir`, `prepare_ligands.ligand_paths`/`output_dir`,
   `convert_docked_poses.pose_results[].output_path`/`output_dir`,
   `prepare_proteins.protein_paths`/`output_dir`, `run_docking.receptor_path`/`ligand_paths`/
   `output_dir`), parametrised over the four services and these arguments, with a path outside every
   root, a `..` escape, a symlink escape, a relative path and a path in a second work folder. Each
   refusal holds with a valid shared secret, so confinement does not depend on authentication. A
   Tool's declared path arguments are visible on its `MCPTool.path_arguments`.
3. **Body limit** (R5-24). A service refuses a request body larger than
   `ServerSettings.max_request_body_bytes` (env `MCP_MAX_REQUEST_BODY_BYTES`, default 8 MiB) without
   buffering it: `MCPServer.run` passes the limit to waitress as `max_request_body_size`, and in a
   throwaway stack a 9 MiB POST without the secret is answered 413.
4. **`from_container_path`** maps a path under `container_root` to `local_root`, and returns a path
   already under `local_root` as it is (a front end running where the results hold local paths);
   with `..` collapsed, any other path, including a `..` escape from either root, gives `None`, and
   every caller handles `None`. The results viewer (`pose_records`, `pose_download_paths`,
   `read_results_data`) does not read or offer a file that a result JSON names outside the result's
   own Job folder, which is `<output base>/<result["job_id"]>`; a result without `job_id` offers no
   file.
5. **Names.** `sanitize_filename` keeps `[A-Za-z0-9._-]` and percent-encodes every other character
   (as UTF-8 bytes), so the mapping is injective: `a/b` and `a_b` no longer collide, and no result
   contains a path separator, `:` or NUL. It raises `ValueError` for NUL, the empty string, `.` and
   `..`. `validate_pdb_id` accepts exactly `^[0-9A-Za-z]{4}$` (a non-ASCII "PDB ID" is rejected).
   `rcsb-downloader` accepts component ids of 1–5 ASCII alphanumerics (stage4-findings 02), and a
   five-letter word that is not a component still reaches name search through Stage 4's 404
   fallback.
6. **Ligand folder.** A `ligand_folder` outside the orchestrator's `ligand_folder_roots` is refused
   (the Step fails with a message naming the folder), and a folder holding more ligand files than
   `max_ligand_files` fails with the count and the cap named, before anything is copied. Defaults:
   the roots are the output base plus the comma-separated `DOCKING_LIGAND_FOLDER_ROOTS`, and the CLI
   adds its working directory; the cap is 1000.
7. **Markdown.** Hostile markdown and HTML (a link, an image, a `<script>`, `**`, backticks) in an
   LLM-extracted protein or ligand ID, a `ligand_folder` (including a backtick inside the chat
   summary's code span), an upload name, a `job_id`, a Session's `first_error` and an exception text
   reaches the page as text, in every markdown element of the page (the parameter summary of
   `ui/core/form.py` and the Results tab's "Session … failed." line included), asserted in a GUI-tier test that also pins NiceGUI 3.17.1's
   client-side sanitising (`ui_nice.widgets.markdown(...)` keeps `sanitize=True`, the
   `ui.markdown` default, checked in `mcp-docking-ui:latest` 2026-12-16).
8. **Docs and contracts.** `docs/security.md` records the confinement rule and what it does not do (a
   caller with the secret can still write inside any one work folder); SEC-02, SEC-05, SEC-08,
   R0-56 and R0-57 move to closed. The four Tool contracts' Security sections and changelogs, and
   `mcp-envelope.md` (the body limit), describe the rules; the documented relative defaults
   (`./data`, `./data/prepared`) are gone.
9. **The scripts still run.** `benchmark_docking.py` writes its runs inside the source Job's folder,
   and the two example scripts write under one work folder in `/app/demo_output`; Stage 5's
   redocking validation still runs (`-m validation`, at close).
10. **Characterisation.** `tests/characterization/17/` (`path_utils`, `utils`, `file_utils` and the
    services' argument handling, outside the named defects) stays green.

## Real-data example
Against a throwaway stack: a crafted `tools/call` with `output_dir` pointing at another Job folder
than its inputs is refused and that folder is untouched; a real Workflow with a ligand folder of 8
files still runs.

## Design
Batch stage: this is the stage's contract (scope, exit criteria, public interface, real-data
example). Its detailed design (slices, seams, files, risks) is written when the stage starts,
against the code Stages 15 and 16 leave (`/approve-stage` step 4).

### Public interface (used by the acceptance checks)
- **Confinement** (`common/path_confinement.py`, used by `MCPServer`):
  `class PathRefused(ValueError)` (`argument: str`);
  `confine(arguments: Mapping[str, Any], path_arguments: Sequence[str], roots: Sequence[str | Path])
  -> None`, where a path argument is a name (`"output_dir"`, a string or a list of strings) or a
  list-of-objects field (`"pose_results[].output_path"`).
- **The envelope** (`common/mcp_base.py`): `MCPTool(..., path_arguments: tuple[str, ...] = ())`;
  `ServerSettings` gains `path_roots: tuple[str, ...]` and `max_request_body_bytes: int`; the
  confinement runs after the argument-name check, inside the -32602 rule.
- **Path mapping** (`common/path_utils.py`): `from_container_path(path, local_root,
  container_root="/app/orchestrator_output") -> Path | None`.
- **Names** (`common/utils.py`): `sanitize_filename(filename: str) -> str`,
  `validate_pdb_id(pdb_id: str) -> bool`.
- **Ligand folder**: `common/file_utils.scan_ligand_folder(folder_path, recursive=True, *, roots:
  Sequence[str | Path], max_files: int) -> list[str]`, raising `LigandFolderError(ValueError)`;
  `WorkflowOrchestrator(..., ligand_folder_roots: Sequence[str | Path] | None = None,
  max_ligand_files: int = 1000)` (`None`: the output base only); `common.config.
  load_ligand_folder_roots(output_base, environ=None) -> tuple[Path, ...]`.
- **Markdown**: `ui.job_history.escape_markdown` and `plain_text` (existing) are the one escaping
  pair; the sinks are `ui/core/chat.py` (the parsed-message summary), `ui/core/uploads.py` (protein
  and ligand upload messages), `ui/core/sessions.py` (`job_id` lines and `failed_session_detail`),
  `ui/core/form.py` (the parameter summary) and the Results tab's failed-Session line.
- **Harness**: `tool_server(service, root, **settings)` and `stubbed_tool_server(service, root)`
  give the server `path_roots=(root.parent,)` unless `settings` names others, so `root` is the
  call's one work folder; `tests/service_stubs.py` gains `STRUCTURES["A1I98_ideal.sdf"]` and
  `SEARCHES["taxol"]` for EC5's five-character id; `test_stage17_gui.py` joins the CI `gui-tier`
  job and CLAUDE.md's GUI-tier command; `probe_server`, `auth_headers`, `stack_call`, `stack_headers`,
  `orchestrator`, `fake_tools`; the GUI-tier `tests/nicegui_harness.py` fixtures.

### Level check
No A0 trigger.

### Contract changes
The four Tool contracts gain the confinement refusal (-32602, an existing code), and
`download_structures.save_dir` and `prepare_ligands.output_dir` become required (their relative
defaults could only ever be refused); `mcp-envelope.md` gains the body limit (HTTP 413 from waitress). No field is
removed or retyped, and no code is new, so the contracts stay v1 with changelog entries.
Every documented client (the orchestrator, the scripts, the redocking harness) already sends
absolute paths inside one work folder, or is changed here to do so (EC9); R6 checks both sides as
X1 did. R5-19 (the codes' two homes) does not fire: no code changes.

### Open defects and triggers
- R5-24 (trigger: Stage 17): **fold in** (EC3).
- `.scratch/stage4-findings/issues/02`, five-character component ids (this stage owns ID
  validation): **fold in** (EC5). It is a one-pattern change with the 404 fallback already in place.
- `.scratch/stage4-findings/issues/01`, the `mol` ligand format always 404s: **leave**. It is a
  contract change to `download_structures`' formats, not an input bound.
- R5-8, co-dock copies of a name-resolved ligand collapse (its code calls `sanitize_filename`):
  **leave**. Its trigger (name resolution on in the Workflow) has not fired; EC5 changes no name for
  an alphanumeric id.

### Detailed design (written at start, 2026-12-16)

#### Build order
| # | Slice | Files | Depends on | Checks |
|---|---|---|---|---|
| 1 | The rule: `PathRefused`, `confine` (absolute; `os.path.realpath` of path and roots; inside a first-level folder of a root, by path parts not string prefix; one work folder per call; a string, a list of strings, or `name[].field` over a list of objects; a missing argument or field is skipped, anything not a string refused) | `common/path_confinement.py` (new) | — | A1 |
| 2 | The envelope: `MCPTool.path_arguments`; `ServerSettings.path_roots` and `MCP_PATH_ROOTS` (`os.pathsep`); `_handle_tool_call` confines after `validate_arguments` and answers `PathRefused` as -32602 `Invalid params: …`; the harness gives `tool_server`/`stubbed_tool_server` `path_roots=(root.parent,)` | `common/mcp_base.py`, `common/config.py`, `tests/harness/__init__.py` | 1 | A2, A3, A6, A7 |
| 3 | The services declare their path arguments; `download_structures.save_dir` and `prepare_ligands.output_dir` become required (their relative defaults go) | the four `services/*/server.py` (or where each registers its Tools) | 2 | A4, A5, A26 |
| 4 | Body limit: `ServerSettings.max_request_body_bytes`, `MCP_MAX_REQUEST_BODY_BYTES` (bounded like the other numbers), `run()` passes `max_request_body_size` | `common/config.py`, `common/mcp_base.py` | — | A8 (A9 at the docker tier) |
| 5 | `from_container_path` → `Path | None` (container root by `posixpath.normpath`, local root by `os.path.normpath`); the viewer keeps to `<output base>/<job_id>`; every caller handles `None` | `common/path_utils.py`, `ui/core/results_view.py`, `ui/core/box_picker.py`, `ui_nice/box_picker_panel.py`, `nlp_orchestrator.py` | — | A10–A12 |
| 6 | Names: `sanitize_filename` percent-encodes outside `[A-Za-z0-9._-]` and refuses NUL, `""`, `.`, `..`; `validate_pdb_id` by an ASCII pattern; component ids of 1–5 ASCII alphanumerics; the stand-in world gains `A1I98` and `taxol` | `common/utils.py`, `services/rcsb_downloader/__init__.py`, `tests/service_stubs.py` | — | A13–A15 |
| 7 | Ligand folder: `scan_ligand_folder(..., *, roots, max_files)` with `LigandFolderError`; `load_ligand_folder_roots`; `WorkflowOrchestrator(ligand_folder_roots, max_ligand_files)` reaching the Step through the Workflow context; the CLI adds its working directory | `common/file_utils.py`, `common/config.py`, `services/llm_orchestrator/step_table.py` and the orchestrator, `nlp_orchestrator.py` | — | A16–A18 |
| 8 | Markdown: the sinks (chat summary, uploads, Sessions lines and `failed_session_detail`, the form summary, the Results tab's failed line) go through `escape_markdown` / `plain_text`; `test_stage17_gui.py` joins the GUI tier (CI and CLAUDE.md) | `ui/core/chat.py`, `ui/core/uploads.py`, `ui/core/sessions.py`, `ui/core/form.py`, the Results tab, `.github/workflows/tests.yml`, `CLAUDE.md` | — | A19, A20 |
| 9 | Scripts: the two examples write under one work folder in `/app/demo_output`, the benchmark inside the source Job's folder | `benchmark_docking.py`, `example_complete_workflow.py`, `example_prepare_ligand.py` | 3 | A24 |
| 10 | Docs and contracts: `docs/security.md` (rule, limits, closed rows), the four Tool contracts and `mcp-envelope.md` (Security, changelog 1.x), relative defaults out of the docs and schemas, `GLOSSARY.md` (work folder, path root), `.env.example`, compose | docs, `contracts/`, `tests/fixtures/contracts/` | 1–9 | A21–A23 |
| 11 | Close: stage images, the docker tier, redocking validation, mutation | — | 1–10 | A9, A25, A27 |

#### Seams
- `common.path_confinement.confine`: the rule, as a pure function over arguments, names and roots
  (unit tests in `tests/test_path_confinement.py`).
- `MCPServer` through Flask's test client (`harness.probe_server`, `stubbed_tool_server`).
- `common.config.load_server_settings` / `load_ligand_folder_roots` over a given environment.
- `from_container_path` and `ui.core.results_view` over temp folders.
- `common.utils` names; `scan_ligand_folder`; the orchestrator on fake Tools (`harness.orchestrator`).
- GUI sinks through `tests/nicegui_harness.py` (GUI tier).

#### Risks
- Earlier stages' service tests that send paths outside their `root`: the harness default makes
  `root` the work folder; a test whose paths span folders shows up in the full suite and is
  either a frozen spec test (listed under "Conflicts", all resolved) or my own unit test to move.
- Windows: container paths (`/app/…`) are not absolute there; the rule runs in Linux containers,
  and the host tests use real temp paths. `os.path.realpath` on Windows resolves junctions and
  links alike.
- Percent-encoded names change file names for non-alphanumeric ligand ids (the 12b assembly id
  was amended to `ATP-1`); co-dock and the GUI's name matching (`interactive_session`,
  `ligand_inputs`) call `sanitize_filename` on both sides, so they stay consistent.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/17/`
- Characterisation: needed — `tests/characterization/17/` over `path_utils`, `utils`,
  `file_utils` and the services' argument handling, excluding the named defects
- Port contract suite: `tests/contract/17/`, which imports Stage 13's tool-call suite as a
  parametrised base and adds the refusal cases; Stage 13's frozen suite is not edited
- Eval set: not needed

## Working notes
- 2026-12-16 drift check at start: Stage 15 moved the ligand-folder scan from the orchestrator into
  `services/llm_orchestrator/step_table.py` (the Step that copies the folder); the roots and the
  cap reach it through the Workflow context. Stage 16 made `load_server_config` raise
  `StartupConfigError` (a `ConfigError` carrying `variable`, as A8 expects) and moved named
  refusals to `MCPToolError`. No spec test or public interface is affected; all 444 host checks collect.
- Slices 1–10 built and committed (2026-12-16/17): `0a4cc50` rule, `25f0ca6` envelope + harness,
  `9bd4b30` services, `39e743a` body limit, `63af2e7` path mapping + viewer, `4f1bc06` names,
  `d378fc2` ligand folder, `0d9b4fa` markdown, `e6976bb` scripts, `a1f7f51` docs. Two commits
  carry a neighbour's lines: `39e743a` holds `load_ligand_folder_roots` (same file as the body
  limit) and `d378fc2` holds the CLI's `from_container_path` `None` check (same file as the CLI
  roots).
- Decisions: a call spanning two work folders names the argument outside the folder most of its
  paths share (first seen wins a tie), so A1's "second work folder" checks name the odd one out;
  `null` for a path argument is left to the Tool like an omitted one; the library-level relative
  defaults (`RCSBDownloader.download_structures`, `LigandPreparer.prepare_ligands`) stay, as
  in-process callers are not confined, and only the Tools' declarations changed. A Ligand
  folder's files are refused too when one links outside the roots. `code_span` (fenced past every
  backtick run) is the third escaping helper beside `escape_markdown` / `plain_text`, for a folder
  or Session id whose characters must stay literal in the markdown (Stage 7's `ligs_batch7`).
- Not red first: the unit tests for the box picker's `None` receptor, `ligand_inputs`' empty id
  and `code_span` were written after their code (the spec checks were red first).
- My own GUI tests (box picker, sessions) seeded the receptor from `tests/fixtures/`, outside the
  output base; EC4 makes the GUI refuse that, so `nicegui_harness.picker_receptor()` copies it into
  a Job folder under `OUTPUT_BASE`.
- `example_prepare_ligand.py` was rewritten against the v1 result shapes and exits 1 on a failed
  example (R0-39's half for this script; the issue stays open for `example_complete_workflow.py`'s
  exit code).
- 2026-12-17 full host suite (images `s17` built): 22 failed, 7122 passed, 156 skipped. 20 were
  my unit tests (scan roots, the viewer's Job id, paths outside a work folder, percent-encoded
  names), fixed in `519fa3c`. Frozen-spec conflicts the design's list missed:
  - Stage 3 `test_the_handler_still_accepts_no_formats_and_a_subset` patches `register_mcp_tool`
    with a fixed signature, so a `path_arguments=` keyword on the services' register calls broke
    it. Resolved in code (`519fa3c`): each server lists its Tools' path arguments in
    `TOOL_PATH_ARGUMENTS`, which `MCPServer.register_tool` applies; the register calls are as before.
  - Stage 6b `test_a_ligand_folder_with_one_basename_in_two_subfolders_docks_both` docks
    `tmp_path/ligands` with output base `tmp_path/out` (`stage6b_support.run_workflow`, the
    harness orchestrator, no roots). EC6 refuses a folder outside the roots, and A16's own checks
    need a sibling of the output base refused through the same harness orchestrator, so no harness
    default passes both. Owner decision needed: `/amend-acceptance 6b` (recommended: the folder
    under the output base, `tmp_path / "out" / "ligands"`, as 12b's front-ends check did).
- Next: owner decision on the 6b check; then the full host suite again, GUI, chemistry, receptor
  and docker tiers on `s17`, redocking validation, mutation, close.

## Close report

## Acceptance findings

## Delivered
