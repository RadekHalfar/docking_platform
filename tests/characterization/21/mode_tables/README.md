# Golden Mode tables

Moldina's Mode table as the runner receives it, with the parse recorded before Stage 21.
`index.json` lists each fixture, what it covers and the `ModeTable.truncated` value Stage 21
promises for it. The spec tests of Stage 21 (`tests/characterization/21/`,
`tests/acceptance/21/`) read these files.

- `<name>.stdout`: the parser's input, the binary's stdout. It is the part of a real
  `docking_results/<id>_moldina_output.log` between the first line `=== STDOUT ===` and the
  `\n\n=== STDERR ===\n` the runner writes after it (`docs/contracts/job-folder.md`), so it is
  exactly the `stdout` the runner parsed. The two lines that held host paths
  (`Rigid receptor:` and `Ligand:`) are replaced by `receptor.pdbqt` and `ligand.pdbqt`; nothing
  else is changed. Both lines lie above the table, and the parse of the original and of the
  edited text was checked to be identical.
- `<name>.expected.json`: the result of the pre-stage parser,
  `MoldinaRunner._parse_moldina_stdout(stdout)` as it was before Stage 21 deleted it (`modes`,
  `best_affinity`, `num_modes_found`) as `json.dumps(result, indent=2)`. `-0.0`, `0.0`
  and the integer `mode` are kept as the parser returned them.

| Fixture | Source | Covers |
|---|---|---|
| `pso_aea4fd5` | owner run, binary `aea4fd5-mod`, PSO, 14 modes | a normal PSO table |
| `pso_207916a` | owner run, binary `207916a-mod`, PSO, 15 modes | a normal PSO table, the other build |
| `pso_one_mode_positive` | owner run, a box missing the receptor, 1 mode at `3153119.2` | one mode, a positive Affinity |
| `pso_positive_short` | owner run, 3 modes, all positive | a short table, positive Affinities |
| `pso_negative_zero` | owner run, mode 1 `-0.0`, the rest `0.0` | `-0.0` |
| `vina_monte_carlo` | owner run, Monte Carlo search (Vina mode), `%g`-style numbers (`21`, `-6.459`), a progress bar before the table | Vina-mode output |
| `empty_output` | owner run, empty stdout | zero modes |
| `cut_after_grid` | owner run, stdout ends after `Computing Vina grid ... ` | zero modes, output cut off before the table |
| `pso_cut_mid_row` | derived: `pso_aea4fd5` cut inside row 7 | a truncated table |

No owner log holds a table cut off after its header (8,861 logs surveyed on 2026-12-18), so the
truncated table is derived from a real one.

The `.stdout` files must keep LF line endings, because the parser's input is compared byte for
byte; this folder's own `.gitattributes` (`* text eol=lf`) keeps them so (this repo is cloned
with `core.autocrlf=true`). The tests refuse a fixture holding a carriage return.
