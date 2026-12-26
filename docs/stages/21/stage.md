# Stage 21 — D7: one Pose table parser

Status: DONE (2026-12-22)
Accepted 2026-12-22 (with review R8)
Batch: 20 21 22 → review R8
Design approved 2026-12-18 (`/approve-stage 20 21 22`; no owner notes: each fork in "Forks (owner, at approval)" as recommended: 1 a cut-off table sets `truncated` and logs a warning; 2 fixtures copied from the owner's run folders)
Acceptance amended 2026-12-18: `tests/characterization/21/char21_support.py::parse` calls `parse_mode_table(text).as_result()` instead of the deleted `MoldinaRunner._parse_moldina_stdout`; docstrings, the fixtures README and acceptance.md's "Conflicts" note follow; no assertion, fixture or expected result changed (owner, /amend-acceptance 4 21).
Acceptance re-frozen 2026-12-18 (owner, /approve-stage 4 21).
Acceptance amended 2026-12-26: `stage21_support.load_redocking()` imports the tool as `tools.redocking` (`importlib.import_module`) instead of building a module spec from its file path, now that Stage 25 makes `tools/` a regular package so mutation testing reaches the tools; construction only, no assertion, case or expected result changed (owner, `/amend-acceptance 1 5 21`). Status stays DONE.
Acceptance re-frozen 2026-12-26 (`/approve-stage 1 5 21`); the frozen set is the amended one.

Kind: **structural** · Module: M1 · Covers the pose-table parsing in
`services/moldina_runner/__init__.py:816-924` (the R0 report's refactoring-candidate table, row 10:
"one Pose table parser — one Affinity rule with golden fixtures")

## Goal
One parser for Moldina's pose table, with golden fixtures, so one Affinity rule decides what a
mode line means instead of several near-copies.

## Scope
- In: the pose/mode table parsing paths in `moldina_runner` merged into one parser with golden
  fixtures (normal output, zero modes, truncated table, Vina-mode output, locale oddities);
  `convert_docked_poses`' reading of the same table where it duplicates the rule.
- Out: the docking run flow and its terminal states (Stage 4); result schema changes (Stage 14's
  contract stays as written).

## Exit criteria
- One parser function is the only place a mode line becomes an Affinity; the near-copies are gone.
- Golden fixtures cover normal output, zero modes, a truncated table and Vina-mode output; each
  fixture's expected parse is committed.
- Characterisation tests over the current parsing results on real logs stay green byte for byte.
- `run_docking` and `convert_docked_poses` agree on every fixture (asserted).
- The log format stays within `docs/contracts/job-folder.md`'s description of
  `docking_results/*_moldina_output.log`, or the contract is updated in this stage and the change is
  listed for the next compatibility check.

## Real-data example
The owner's existing `*_moldina_output.log` files from a real batch parse to the same affinities
as before this stage, compared row by row against the pre-stage output.

## Design
Batch contract only (P-2.4): the detailed design (slices, seams, files, risks) is written when the
stage starts, against the code as it then is. Researched 2026-12-18 against `0be30e4`.

### What the code does today (the stage text's line numbers have moved)
- `services/moldina_runner/__init__.py` holds two near-copies of the table rule:
  - `MoldinaRunner._parse_moldina_stdout(stdout)`, about line 1208. It reads the run's stdout and
    returns `{"modes": [{mode, affinity, rmsd_lb, rmsd_ub}], "best_affinity", "num_modes_found"}`.
    - The table starts at a line holding "mode" and "affinity".
    - Separator lines are skipped.
    - It stops at a blank line or "Writing" once one row is read.
    - Rows match `^\s*(\d+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)`.
    - `best_affinity` is the first row's affinity.
  - `MoldinaRunner._parse_vina_log(log_path)`, about line 1162. Same rule without the stop, reading
    a locale-encoded file. It is a fallback for an `<id>_out.log` that nothing writes: none exists
    in the owner's 8,861 run folders. It is dead code.
- **`convert_docked_poses` does not parse the table.** It reads the `modes` list from the run's
  results and tags each pose with `modes[i]`, an empty tag when the list is short. The stage text's
  "where it duplicates the rule" does not hold (G3). EC4 is rewritten below.
- What the owner's logs show (`orchestrator_output/`, ignored):
  - 8,854 PSO tables (`%.1f` affinities, `%.3f` RMSDs) and 3 Vina-mode tables (`%g`-like: `-6.459`,
    integer `0`, a progress bar before the table);
  - 5 without a table (empty stdout, or cut off after "Computing Vina grid");
  - 75 with `-0.0`;
  - no comma decimals, no "Writing" line;
  - two binary builds (`aea4fd5-mod`, `207916a-mod`).
- Known gaps in the current rule:
  - a row that matches the pattern but holds `-` or `1-2` makes `float()` raise, uncaught (from the
    code; not run);
  - a cut-off table returns its rows silently.

### Public interface (used by the acceptance checks)
- A new module `services/moldina_runner/pose_table.py`:
  - `parse_mode_table(text: Optional[str]) -> ModeTable`, the one place where a mode line becomes
    an Affinity.
  - `ModeTable` is a frozen dataclass:
    - `modes: tuple[Mode, ...]` (`Mode`: `mode: int`, `affinity: float`, `rmsd_lb: float`,
      `rmsd_ub: float`);
    - `truncated: bool`: the table visibly stops early: a row cut inside its numbers, or a row
      that is not numbers (fork 1). A table cut exactly after a row's newline cannot be told from
      a complete one; a header with no rows is not pinned either way.
    - `best_affinity` is the first mode's affinity or `None`, as the contract describes.
  - `ModeTable.as_result() -> dict` gives today's three result keys, byte for byte.
- `MoldinaRunner` calls `parse_mode_table`. `_parse_moldina_stdout` and `_parse_vina_log`, and the
  `_out.log` fallback, are deleted. The unit tests that called them move to the new function, and
  Stage 4's characterisation (which calls `MoldinaRunner._parse_moldina_stdout`) is rewired to
  `parse_mode_table(...).as_result()` (P-1.10: a rename).
- Golden fixtures under `tests/characterization/21/mode_tables/` (the spec folder, since the
  acceptance-author writes them; kept LF by the folder's own `.gitattributes`):
  - nine tables from the owner's folders (two PSO builds, a one-mode and a short positive table,
    `-0.0`, Vina mode, empty output, cut off after the grid), with the receptor and ligand path
    lines replaced; no owner log holds a cut-off table, so the truncated fixture is a real table
    cut inside a row;
  - next to each, its expected parse as JSON.
- Harness needed (built in the first slice, as `acceptance.md` specifies):
  `moldina_runner_printing(root, stdout, *, stderr="", poses=2) -> MoldinaRunner` (a stub process
  step that prints the given text and writes the poses; imports without RDKit) and
  `stubbed_ligand_preparer(root) -> LigandPreparer` (the service stub, recording the `modes` list
  each call hands its pose-writing step in `tagged_modes`).

### Exit criteria (sharpened)
1. `parse_mode_table` is the only function in the repo that applies the row pattern. Asserted by
   searching the sources for the pattern and for `"affinity"` header matching outside the module.
2. Golden fixtures cover a normal PSO table, a zero-mode output, a truncated table and a Vina-mode
   table, and each fixture's expected parse is committed.
3. Characterisation (`tests/characterization/21/`), recorded before the stage: the current parser
   run over every fixture. The new parser's `as_result()` gives byte-identical JSON. The one
   allowed difference is fork 1's `truncated` flag, which is not part of `as_result()`.
4. Rewritten from "`run_docking` and `convert_docked_poses` agree": for every fixture,
   - the result `MoldinaRunner` writes carries the parser's `modes`;
   - `convert_docked_poses` given that result tags pose *i* with mode *i*;
   - `tools/redocking.py`'s `pose_rmsds` accepts the poses against the same list's length.
   Asserted at the host tier through stub services, except the per-pose tags, which RDKit writes
   and the chemistry tier checks (`tests/acceptance/21/test_stage21_pose_tags_chemistry.py`, added
   to the CI `chemistry` job and CLAUDE.md's chemistry command in the build).
5. A row that matches the pattern but does not parse as numbers no longer raises. It ends the
   table, and `truncated` is set.
6. `docs/contracts/job-folder.md`'s description of `*_moldina_output.log` stays true. The stage
   changes no log format, so no compatibility item.

### Real-data example
A script in the stage's acceptance (manual row):
- parses every `*_moldina_output.log` under the owner's `orchestrator_output/` with the pre-stage
  parser (from `stage-21-start`) and with the new one;
- prints the number of logs, of identical results and of differences;
- shows the first difference in full.
Expected: 8,861 logs, every result identical.

### Level check
No A0 trigger.

### Contract changes
None. `moldina-runner.v1`'s `dockedUnit` is unchanged.

### Forks (owner, at approval)
1. **A cut-off table.**
   - Recommended: report it in `ModeTable.truncated` and log a warning, while the result keys stay
     as today: a partial table is still a success when it has one mode.
   - The alternative: make a truncated table a failed unit. That changes the Stage 4 terminal
     states (out of scope).
2. **The fixtures come from the owner's run folders.**
   - Recommended: copy six to ten log tables into the repo, with the folder and job names removed.
     They hold only Moldina's own output: the binary version, parameters and the table. Each is
     checked by eye before the commit, by the acceptance-author and by me.
   - The alternative: synthetic tables only. These miss the Vina-mode formatting.

### Open defects and triggers
- Fold in:
  - R2-6: the stdout parser's loop-flag survivors. They are triaged at close on `pose_table.py`.
  - The 359 `moldina_runner` survivors, "mostly its parsers". The parser part is re-measured on the
    new module.
  - Removing the dead `_out.log` fallback, which the stage replaces.
- Leave:
  - `.scratch/r3-findings/issues/02`: an all-zero table from a box that misses the receptor is
    reported as success. That is a scientific rule, not a parsing one. The parser keeps `0.0`, and
    the issue stays for a run-outcome stage.
  - `.scratch/stage12b-findings/issues/04` (`log_path` and co-docking).
  - The engine-neutral log name (Future Work).

## Detailed design (2026-12-18, against `83debcb`)
Drift since the design commit (`f1d23a0`): none in the code the design names. `tests/harness/__init__.py`
grew by Stage 20's `cli_turn`/`gui_turn` only. Found while writing this: `tests/test_real_docking.py`
(image tier, builder-owned) patches `_parse_vina_log` to show the fallback is not used; it moves to
the new parser.

### Build order
1. **Harness.** `tests/service_stubs.py`: `stub_moldina_runner(cache_dir, *, stdout=MODE_TABLE,
   stderr="", poses=None)` (no `poses`: today's two fixed poses; a number: that many `MODEL`
   records with the ligand's text) and `stub_ligand_preparer`'s pose-writing stand-in appends the
   `modes` it is handed to `tagged_modes`. `tests/harness/__init__.py`: `moldina_runner_printing`
   and `stubbed_ligand_preparer`, plain calls into those. Files: those two. Depends on: nothing.
2. **The parser.** `services/moldina_runner/pose_table.py`: `Mode`, `ModeTable` (frozen),
   `parse_mode_table`, `ModeTable.as_result()`. Unit tests `tests/test_pose_table.py` (the quirks,
   the truncation rule, EC5), and `tests/test_moldina_runner.py`'s parser tests moved onto it.
   Depends on: nothing.
3. **The runner on the parser.** `_build_unit_result` calls `parse_mode_table(stdout)`, logs a
   WARNING when `truncated`; the `_out.log` read is gone (`log_path` keeps its rule, frozen in
   characterisation 4 and 12b); `_parse_vina_log` and its unit tests deleted;
   `tests/test_real_docking.py` checks the scores against `parse_mode_table` of the run's own log.
   Depends on: 2.
4. **The old stdout parser deleted.** `_parse_moldina_stdout` goes; characterisation 4 and 21
   move to `parse_mode_table(...).as_result()`. Depends on: 3 and the owner's amendment (risk 1).
5. **Chemistry tier and docs.** `tests/acceptance/21/test_stage21_pose_tags_chemistry.py` joins the
   CI `chemistry` job and CLAUDE.md's chemistry command; `docs/MOLDINA_DOCKING.md`, `docs/API.md`
   on the one parser and the missing fallback; the R2-6 Known-issues row. Depends on: 3.

### Seams
- `parse_mode_table(text)`: pure, tested directly (host).
- `MoldinaRunner._run_process`: the stand-in process step (`moldina_runner_printing`).
- `LigandPreparer._write_poses_meeko`: the recording stand-in (`stubbed_ligand_preparer`).

### The truncation rule
The table is open from the header until a blank line or a `Writing` line after a row, or the end
of the text. `truncated` is set when (a) a row matches the row pattern but a field is not a number
(the table ends there, EC5), or (b) the text ends, the table still open, on a line without a
newline that starts like a row (`^\s*\d`) but does not match the full pattern (a row cut inside
its numbers). A complete last row without a newline stays a mode and is not flagged: no fixture
or owner log has one, and the cut cannot be seen.

### Risks
1. **The two named rewires are not rewires.** Characterisation 4 (`MoldinaRunner._parse_moldina_stdout(None, x)`)
   and 21 (`char21_support.parse`) must become `parse_mode_table(x).as_result()`: a different
   call shape, which the rewire check (tokens must pair one to one) refuses, as in Stage 20.
   Slices 1–3 and 5 do not need it; slice 4 waits for `/amend-acceptance 4 21` (the acceptance-author
   changes those two call sites and their docstrings). Until then the old method stays, unused
   by the runner, and A1/A2 stay red.
2. The fixtures must stay LF on this CRLF checkout: the spec folder's `.gitattributes` does it;
   the parser splits on `\n` as today, so a CR would show up in the last field (A4 guards it).

## Working notes
- 2026-12-18. Slices 1, 2, 3 and 5 are built and committed: `4ee759a` (the harness), `8861cef` (the parser),
  `965f995` (the runner on it; the `_out.log` fallback and `_parse_vina_log` are gone) and `3cd7fb0` (CI chemistry and docs).
  - All of `tests/acceptance/21` passes except A1 and A2, which fail while `_parse_moldina_stdout` exists.
  - The chemistry half (A10) and `tests/test_real_docking.py` pass in `mcp-ligand-preparer-test:r7` with the repo's binary.
  - A differential run of the old parser against the new one on 283k random table-shaped inputs
    showed no difference (inputs the old one raised on are excluded: that is EC5's change).
- Rule found by that run: before the first row, a "Writing" line is still tried as a row (the
  old loop fell through). `parse_mode_table` keeps that, with a unit test.
- **Waiting on the owner (risk 1):** slice 4 deletes `_parse_moldina_stdout`. The two
  characterisation call sites that use it cannot be rewired. In `tests/characterization/4/test_moldina_runner_unchanged.py::test_the_mode_table_parser_reads_the_engines_real_table`
  and `tests/characterization/21/char21_support.py::parse`,
  `MoldinaRunner._parse_moldina_stdout(None, x)` would have to become `parse_mode_table(x).as_result()`.
  The rewire check refuses that, as tried on a scratch copy: "line changed beyond a rename (`.` became `(`)".
  Next action: `/amend-acceptance 4 21`. The acceptance-author changes those two call sites, their
  imports and docstrings, and `mode_tables/README.md`'s line naming the old method. Then
  `/approve-stage 4 21` re-freezes them, slice 4 deletes the method, and the stage closes.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/21/`
- Characterisation: needed — `tests/characterization/21/`, real Moldina logs with their current
  parsed output
- Port contract suite: not needed
- Eval set: not needed

## Close report (2026-12-18)

**Delivered:** `services/moldina_runner/pose_table.py::parse_mode_table` is the one place a mode
line becomes an Affinity. It returns a frozen `ModeTable` of typed `Mode`s with a `truncated` flag,
and `as_result()` gives the result's three keys byte for byte as before. The runner reads its modes
only through it and logs a warning naming the ligand on a cut-off table. The old stdout parser,
the Vina-log parser and the `<id>_out.log` fallback are gone. A row that is not numbers no longer
raises. The golden set (nine real or derived Mode tables) is committed with the parses recorded
before the stage.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `8009 passed, 293 skipped, 244 deselected in 1115.38s` (run at `75fae2b`;
`96c8f50` adds unit tests only, and its affected sets pass: `219 passed, 1 skipped`) · spec tests:
`tests/acceptance/21` + `tests/characterization/21` → all passed within the suite · chemistry
half in `mcp-ligand-preparer-test:r7` (no `:latest` locally): `test_stage21_pose_tags_chemistry.py`
→ `7 passed`, `tests/test_real_docking.py -m image` with the repo's binary → `2 passed` ·
`pre-commit run --all-files`: gitleaks, ruff, import-linter, mypy all Passed · `tools/ratchet.py count` →
`ruff_baseline=106 importlinter_ignores=0`.
Spec files changed since approval only by the owner's amendment (`/amend-acceptance 4 21`,
`d372dfc`, `d6778eb`, re-frozen `ce6811d`). The two call sites the design listed as rewires change
call shape, so the rewire check refuses them (tried on a scratch copy). No assertion, fixture or
expected result changed.
**Rewires:** none. · **Harness:** `tests/harness/__init__.py` +18
(`moldina_runner_printing`, `stubbed_ligand_preparer`, plain calls into `tests/service_stubs.py`,
whose `stub_moldina_runner` takes `stdout`, `stderr`, `poses` and whose preparer stand-in records
`tagged_modes`) · `harness-ok` lines added: none.
**Build mode:** in this session · main-session compactions: not measured.
**Mutation testing:** `tools/mutate.sh --tag r7 services/moldina_runner/pose_table.py services/moldina_runner/__init__.py`.
- Score after the new tests: 961 killed, 313 survived, 1 timeout (of 1275). The first run gave 950, 334 and 1.
- Not covered: none.
- Triage:
  - `parse_mode_table`: 0 survivors (the first run's `in_table = None` mutant, equivalent, did not survive the re-run).
  - `_build_unit_result`: 28 survivors on the first run.
    - 19 were killed by `96c8f50`: `log_path` and `output_path` when the files exist or not, and the assembly's runner log and scope.
    - The unreachable `.get` defaults were removed, since `as_result()` always has the keys.
    - 9 left are log text, which A13 leaves unpinned on purpose: the cut-off warning's wording (20, 21) and the "Parsed %d binding modes" info line (23–29).
  - Elsewhere in the runner: 304, counts only.

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| The Stage 4 stop-flag docstring row ("no run id") had its trigger, the next Stage 4 amendment, and the 2026-12-18 amendment did not carry it | `tests/characterization/4/test_moldina_runner_unchanged.py` | Close sweep of the plan's rows | Fold it into the next Stage 4 amendment; brief the acceptance-author with the plan's rows for that stage | Plan Known issues row (updated) |
| The runner's 304 survivors outside `_build_unit_result` | `services/moldina_runner/__init__.py` | Mutation run | As the existing row says: the next stage that changes the runner | Plan row (updated) |

Fixed: R2-6's parser half (the stdout parser's loop flags) and the Stage 12b row's parser part,
both now on `pose_table.py` with 0 survivors (`8861cef`); rows updated.

**3. Docs updated:** `docs/MOLDINA_DOCKING.md` (the one parser, the cut-off rule), `docs/API.md`
(modes come from the ligand's own stdout only), `docs/architecture.md` (`pose_table.py` in the
module map), `CLAUDE.md` and `.github/workflows/tests.yml` (the chemistry tier gains
`test_stage21_pose_tags_chemistry.py`), `docs/plan.md` (R2-6, the 12b mutation row, the Stage 4
docstring row) · stale names: no `_parse_moldina_stdout` / `_parse_vina_log` left outside stage
history and the real-data script (which reads the old method from the start tag on purpose) ·
GLOSSARY: Mode table, Mode and Affinity are used as defined; no new term.

**4. Acceptance run sheet:**

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| A15 | `logs: 8861` (or however many the folder holds by then), `identical:` the same number, `differences: 0 (of which unframed logs: 0)`, exit code 0. `reported truncated by the new parser:` is printed for information (0 expected on the owner's logs: none ends inside a table). | `logs: 8861` · `identical: 8861` · `differences: 0 (of which unframed logs: 0)` · `reported truncated by the new parser: 0` (2 min 35 s) |

Executable acceptance tests: `python3 -m pytest tests/acceptance/21 tests/characterization/21 -p no:cacheprovider` → all passed · acceptance files unchanged since approval: changed only by the recorded amendment

**5. Real-data example:** A15 above:
`python3 tests/acceptance/21/real_data_compare.py --root orchestrator_output --base stage-21-start`
over the owner's 8,861 `*_moldina_output.log` files. Every parse is identical to the pre-stage parser's.

**6. Secrets scan:** gitleaks 8.18 `detect --log-opts="stage-21-start..HEAD"` → no leaks found; the diff
grep hits only the word "keys" (the result keys).

**7. Commits in this stage:**
```
96c8f50 test(moldina): pin a unit entry's file names and the assembly's runner log
75fae2b refactor(moldina): delete the runner's old stdout parser
ce6811d docs(4 21): re-freeze acceptance
d6778eb test(acceptance): amend stage 21
d372dfc test(acceptance): amend stage 4
491ca10 docs(21): working notes; slice 4 waits for the Stage 4/21 amendment
3cd7fb0 ci(chemistry): the Stage 21 pose-tag check joins the chemistry job; docs name the one parser
965f995 refactor(moldina): the runner reads its modes through parse_mode_table
8861cef feat(moldina): one Mode table parser
4ee759a test(harness): a Moldina stand-in that prints a given table, a preparer that records its modes
```
Status: DONE (2026-12-22), accepted with review R8

## Acceptance findings

## Delivered
Stage 21 merged the runner's two table parsers into `parse_mode_table` (`services/moldina_runner/pose_table.py`)
with nine golden Mode tables, deleted the `<id>_out.log` fallback, and made a non-number row end
the table as truncated instead of raising. The owner's 8,861 logs parse identically. For R8: the
two characterisation call sites the design called rewires needed an amendment (`/amend-acceptance 4 21`).
