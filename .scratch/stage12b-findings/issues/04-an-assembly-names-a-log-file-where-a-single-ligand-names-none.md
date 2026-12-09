# An assembly names a log file where a single ligand names none

Status: open
Severity: low (cosmetic, result shape)

## Evidence
In PSO mode a per-ligand result entry keeps `log_path: None` (Moldina prints its table on stdout,
and no per-ligand log file is written). A co-docked assembly entry instead falls back to
`<assembly_id>_moldina_output.log`, which `services/moldina_runner/__init__.py` does write. So two
entries of the same run shape differ in whether `log_path` is set, decided by `co_dock` rather than
by the algorithm. Seen in the Stage 12b real-data run: the assembly entry carries
`.../complex_2xATP_moldina_output.log`, a single-ATP run of the same stack carries `None`.

No reader breaks: the job-folder contract calls `log_path` optional and every consumer tolerates
`None`.

## Recommendation
Settle it in the `run_docking` contract work (Stage 14): either write and name the per-ligand log in
PSO mode too, or leave the assembly's `log_path` None like the rest. Low value on its own.
