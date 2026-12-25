# Stage 21 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 21`, or as a rewire by the
builder (playbook rule P-1.10, commit footer `Rewire: 21`).

Amended 2026-12-26 (`/amend-acceptance 1 5 21`, owner decision): construction only, no check's
expected result changed. Stage 25's EC8 makes `tools/` a regular package, so
`stage21_support.load_redocking()` now returns `importlib.import_module("tools.redocking")`
instead of building a module spec from `tools/redocking.py`'s file path; its name, signature and
its one caller (A11, `test_stage21_results_and_poses.py::test_redocking_reads_the_same_mode_list`)
are unchanged, and the tool must still import where RDKit is absent. Stage 25's frozen check A31
(`test_no_test_loads_a_tool_by_file_path`) fails while any module under `tests/` both calls
`spec_from_file_location`/`SourceFileLoader` and names a `tools/` file, which this helper did.

Criteria are the sharpened exit criteria of the stage design (EC1–EC6), plus fork 1 and the
public interface. Run: `python3 -m pytest tests/acceptance/21 tests/characterization/21
-p no:cacheprovider` (host); the chemistry-tier file as in its header.

The golden Mode tables are in `tests/characterization/21/mode_tables/` (see its `README.md` and
`index.json`), as the design names them; the folder's own `.gitattributes` (`* text eol=lf`)
keeps them LF.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1: "`parse_mode_table` is the only function in the repo that applies the row pattern. Asserted by searching the sources for the pattern and for `"affinity"` header matching outside the module." | `tests/acceptance/21/test_stage21_one_parser.py::test_no_source_outside_the_parser_applies_the_row_pattern_or_the_header_test` | no tracked `.py` outside `tests/`, `evals/`, `.playbook/` and `services/moldina_runner/pose_table.py` holds `([-\d.]+)` or `'affinity' in` (today: four lines in `services/moldina_runner/__init__.py`) |
| A2 | EC1: "the near-copies are gone" (design: `_parse_moldina_stdout`, `_parse_vina_log` deleted) | `test_stage21_one_parser.py::test_the_runners_two_old_parsers_are_gone` | `MoldinaRunner` has neither attribute |
| A3 | EC1 / design: "the `_out.log` fallback ... deleted" | `test_stage21_one_parser.py::test_a_stray_vina_style_out_log_is_not_read` | empty stdout with a `LIG_out.log` holding a table in the folder: `MCPToolError` "LIG: no poses produced (no mode table ..." (today: success read from the file) |
| A4 | EC2: "Golden fixtures cover a normal PSO table, a zero-mode output, a truncated table and a Vina-mode table, and each fixture's expected parse is committed." | `test_stage21_mode_table.py::test_the_golden_set_covers_the_shapes_the_stage_names`, `::test_the_golden_inputs_keep_lf_line_endings` | `index.json` covers `normal_pso`, `zero_modes`, `truncated`, `vina_mode`, `negative_zero`; every fixture has its `.stdout` and an `.expected.json` with the three keys in order; no `.stdout` holds `\r` |
| A5 | EC3: "Characterisation ... recorded before the stage: the current parser run over every fixture." | `tests/characterization/21/test_mode_table_unchanged.py` (all; green today) | each fixture's parse serialises (`json.dumps(indent=2)`) to its committed `.expected.json`; the rule's quirks pinned by name (below) |
| A6 | EC3: "The new parser's `as_result()` gives byte-identical JSON. The one allowed difference is fork 1's `truncated` flag, which is not part of `as_result()`." | `test_stage21_mode_table.py::test_each_golden_table_gives_its_committed_result_byte_for_byte`, `::test_each_golden_table_reports_truncation_as_promised` | `as_result()` keys `modes, best_affinity, num_modes_found`, serialised identical to the committed file; `truncated` true only for `pso_cut_mid_row` |
| A7 | Public interface: `ModeTable` frozen, `modes: tuple[Mode, ...]`, `Mode` fields typed, `best_affinity` the first mode's or None, `parse_mode_table(None)` | `test_stage21_mode_table.py::test_the_mode_table_holds_typed_modes_in_table_order`, `::test_negative_zero_keeps_its_sign`, `::test_the_mode_table_is_frozen`, `::test_no_text_is_an_empty_table` | as stated; `-0.0` keeps its sign |
| A8 | EC4 (a): "the result `MoldinaRunner` writes carries the parser's `modes`" | `test_stage21_results_and_poses.py::test_the_runners_result_carries_the_parsers_modes`, `::test_an_output_without_modes_is_a_failed_ligand_not_an_empty_success` | for every fixture with modes, the result entry's three keys serialise identical to `parse_mode_table(stdout).as_result()` and to the committed parse; a zero-mode fixture fails the ligand "no poses produced (no mode table ..." |
| A9 | EC4 (b): "`convert_docked_poses` given that result tags pose *i* with mode *i*" — host half | `test_stage21_results_and_poses.py::test_the_pose_converter_is_handed_the_results_modes_in_order` | the pose-writing step receives exactly the result's `modes` list in order; `num_poses` = number of modes |
| A10 | EC4 (b), chemistry half (needs RDKit and Meeko) | `tests/acceptance/21/test_stage21_pose_tags_chemistry.py::test_pose_i_is_tagged_with_mode_i` (chemistry tier, `--fail-on-skip`) | SDF record *i* has `mode_index`, `affinity`, `rmsd_lb`, `rmsd_ub` = `str()` of mode *i*'s values, one record per mode, `conversion_method` `meeko` |
| A11 | EC4 (c): "`tools/redocking.py`'s `pose_rmsds` accepts the poses against the same list's length" | `test_stage21_results_and_poses.py::test_redocking_reads_the_same_mode_list` | `pose_rmsds` accepts one value per written pose against `len(result["modes"])` and returns mode 1's; one pose fewer raises `RedockingSetupError` |
| A12 | EC5: "A row that matches the pattern but does not parse as numbers no longer raises. It ends the table, and `truncated` is set." | `test_stage21_mode_table.py::test_a_row_that_is_not_numbers_ends_the_table_and_sets_truncated` (`-`, `1-2` affinity, `1-2` RMSD), `::test_a_first_row_that_is_not_numbers_leaves_an_empty_truncated_table` | no exception; rows above kept, row below not read; `truncated` true (today each raises `ValueError`, checked 2026-12-18) |
| A12b | Design: `truncated` is "the table visibly stops early: a row cut inside its numbers, or a row that is not numbers"; a cut after a newline and a header with no rows are not pinned | `test_stage21_mode_table.py::test_each_golden_table_reports_truncation_as_promised` (cut inside a row: true; complete, empty and pre-header outputs: false) and A12 | as stated |
| A13 | Fork 1 (recommended): truncated → `ModeTable.truncated` and a logged warning; result keys as today; a partial table with one mode is a success | `test_stage21_results_and_poses.py::test_a_truncated_table_is_still_a_success_and_is_logged` | `status` `ok`, keys equal the committed partial parse, more WARNING records than docking the complete table |
| A14 | EC6: "`docs/contracts/job-folder.md`'s description of `*_moldina_output.log` stays true." | `test_stage21_results_and_poses.py::test_the_runner_log_keeps_the_contracts_framing` | the log is `=== STDOUT ===\n` + stdout + `\n\n=== STDERR ===\n` + stderr; the stdout cut back out of it parses to the result's keys |
| A15 | Real-data example: "the owner's existing `*_moldina_output.log` files ... parse to the same affinities as before this stage" | Manual: see below | every log identical |

## Real-data run (performed by the owner)
After the build, on the host, with the stage's start tag in place:
```
python3 tests/acceptance/21/real_data_compare.py --root orchestrator_output --base stage-21-start
```
Expected: `logs: 8861` (or however many the folder holds by then), `identical:` the same number,
`differences: 0 (of which unframed logs: 0)`, exit code 0. `reported truncated by the new
parser:` is printed for information (0 expected on the owner's logs: none ends inside a table).
On a difference, the first one is printed in full (path, before, after).

The script reads the pre-stage `_parse_moldina_stdout` from `git show stage-21-start:...` and runs
that function alone, so it works however the rest of the old module changed. It writes nothing.

## Golden fixtures (`tests/characterization/21/mode_tables/`)
Eight real tables from the owner's runs (two binary builds, PSO and Monte Carlo) and one derived.
The `Rigid receptor:` and `Ligand:` lines are replaced by `receptor.pdbqt` / `ligand.pdbqt`; the
parse of the original and the edited text was checked identical. Checked by eye: no host path,
job folder, ligand or user name remains.

| Fixture | Covers |
|---|---|
| `pso_aea4fd5` | normal PSO table, build `aea4fd5-mod`, 14 modes |
| `pso_207916a` | normal PSO table, build `207916a-mod`, 15 modes |
| `pso_one_mode_positive` | one mode, Affinity `3153119.2` |
| `pso_positive_short` | three modes, positive Affinities |
| `pso_negative_zero` | mode 1 `-0.0`, the rest `0.0` |
| `vina_monte_carlo` | Vina-mode (Monte Carlo): `%g` numbers (`0`, `21`), progress bar above the table |
| `empty_output` | zero modes: empty stdout |
| `cut_after_grid` | zero modes: stdout ends after `Computing Vina grid ... `, no header |
| `pso_cut_mid_row` | derived from `pso_aea4fd5`, cut inside row 7: truncated |

## Negative and edge cases
- `None` or empty text → no modes, `best_affinity` None, not truncated (A7).
- Output cut off before the header (`cut_after_grid`) → no modes, not truncated; the ligand fails
  "no poses produced (no mode table ...)" (A6, A8).
- Table cut inside a row → rows above kept, `truncated` true, still a success, a warning (A6, A13).
- A row of `-` or `1-2` → table ends there, `truncated` true, no exception, also as the first row
  (A12).
- `-0.0` keeps its sign through the parser and the runner's result (A7, A8; JSON shows it).
- Positive Affinities, a one-mode table (A6, A8, A10).
- A stray `<id>_out.log` is not a second source of modes (A3).
- Characterisation quirks pinned (green today, kept by the new parser): number rows before the
  header are ignored; a blank line before the first row does not end the table; the first blank
  line after a row ends it (a second table is not read); a `Writing` line after a row ends it;
  the header test ignores case; lines inside the table without four numbers are skipped;
  comma-decimal rows are not modes.

## Harness needed
Functions in `tests/harness/` these checks call that do not exist yet; the builder adds them.
- `moldina_runner_printing(root: Path, stdout: str, *, stderr: str = "", poses: int = 2) -> MoldinaRunner`:
  a `MoldinaRunner` built as `tests.service_stubs.stub_moldina_runner` builds one (cache under
  *root*, Linux paths), whose process step exits 0 printing *stdout* and *stderr* and writes, at
  `--out`, *poses* records `MODEL n` / `REMARK VINA RESULT: <three numbers>` / the ligand file's
  text / `ENDMDL`; everything else is the real runner. Used by A3, A8–A11, A13, A14 (host and
  chemistry tier, so it must import without RDKit).
- `stubbed_ligand_preparer(root: Path) -> LigandPreparer`: the `tests.service_stubs`
  `StubLigandPreparer`, cache under *root*, with a list attribute `tagged_modes` to which its
  pose-writing stand-in (`_write_poses_meeko` today) appends the `modes` list it is handed, one
  entry per converted ligand, in call order. Used by A9.

The design's "Harness: none needed beyond plain calls" predates these two: the host checks of
EC4, EC6, fork 1 and the `_out.log` fallback need a runner that prints a given table, and A9 a
preparer that records what its tagging step receives.

Also needed outside the spec folders (the builder's, in the build, as EC4 says): the
chemistry-tier file list (`CLAUDE.md` Commands and the CI `chemistry` job) gains
`tests/acceptance/21/test_stage21_pose_tags_chemistry.py`. (The fixtures' LF line endings are
kept by `tests/characterization/21/mode_tables/.gitattributes`, `* text eol=lf`, inside the spec
folder; the root `.gitattributes` is unchanged.)

## Conflicts with frozen checks
- none that contradict a promise.
- Call sites of the deleted parser, moved by the amendment `/amend-acceptance 4 21`
  (2026-12-18). They were first listed here as rewires (P-1.10), but the rewire check refuses the
  changed call shape, so they are amendments, not rewires; no assertion, fixture or expected
  result changed:
  - 4: `tests/characterization/4/test_moldina_runner_unchanged.py::test_the_mode_table_parser_reads_the_engines_real_table`
    called `MoldinaRunner._parse_moldina_stdout(None, ...)`, which the stage deletes → calls
    `parse_mode_table(...).as_result()` (named in the design).
  - 21: `tests/characterization/21/char21_support.py::parse` called the same method → calls
    `parse_mode_table(text).as_result()`.
- Constraints the build must keep (frozen, not contradicted): a per-ligand entry's `log_path` is
  None when no `<id>_out.log` exists (`tests/characterization/4/test_moldina_runner_unchanged.py`
  line ~119, `tests/characterization/12b/test_12b_screening_unchanged.py` line ~93), so deleting
  the `_out.log` fallback must not start reporting another log there; Stage 4's "no poses
  produced (no mode table in Moldina's output)" wording
  (`tests/acceptance/4/test_stage4_terminal_states.py`). Unaffected: `tests/acceptance/4`,
  `tests/acceptance/12b`, `tests/characterization/3`, `tests/characterization/6b` reach the parser
  only through the runner or hand `modes` lists to the converter.
- Builder-owned unit tests `tests/test_moldina_runner.py` (lines ~525–541) call
  `_parse_moldina_stdout`; the design moves them to the new function.

## Gaps in the stage design
Resolved in the design (2026-12-18):
- EC4's tiers: host tier except the per-pose tags, which the chemistry tier checks (A10).
- EC4 (c) now reads "`pose_rmsds` accepts the poses against the same list's length" (A11).
- `truncated` is "the table visibly stops early" (a row cut inside its numbers, or a row that is
  not numbers); a cut after a newline and a header with no rows are not pinned (A12, A12b).
- The fixtures live in `tests/characterization/21/mode_tables/`, LF by the folder's own `.gitattributes`.

Open:
- The design's "Harness: none needed beyond plain calls" does not hold for these checks: they need
  `moldina_runner_printing` and `stubbed_ligand_preparer` (see Harness needed).

Facts, not gaps: no owner log holds a cut-off table, so the truncated fixture is a real table cut
inside a row; the owner's logs hold no comma decimals, so `-0.0` is the locale oddity with a real
fixture and comma decimals have a synthetic characterisation pin only.

## Not covered
- A near-copy of the rule spelled differently (another regex, `str.split`) outside
  `pose_table.py`: the source search (A1) looks for today's spellings only; the code review
  catches the rest.
- The real binary: these checks use the stand-in engine; Stage 4's real-dock check
  (`tests/acceptance/4/test_stage4_real_dock.py`) and the redocking validation still exercise it.
- The warning's wording and logger (A13 checks only that a truncated table logs more warnings).
- WSL (Windows) process paths; co-docked assemblies (same parser, same result keys, not run here).
- The GUI's reading of `modes` (`ui_nice/results_tab.py`): out of scope, unchanged keys.
