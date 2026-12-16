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

## Close report

## Acceptance findings

## Delivered
