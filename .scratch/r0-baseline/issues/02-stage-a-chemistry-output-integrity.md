# Stage A — chemistry output integrity

Status: closed (all 16 findings fixed; R0-45 by Stage 22)
Source: `docs/reviews/R0-baseline-2026-12-01.md` · 16 findings (4 high, 3 low, 9 medium)

| ID | Sev | Finding (file:line) | Recommendation |
|---|---|---|---|
| R0-1 | high | Receptor PDBQT is not what the docs promise: charges are hard-coded `0.000`, every H is typed `HD`, every N `NA`, unmapped elements (Se, metals) `C`. Gasteiger charges are computed then discarded, and `ph` is accepted but ignored. Docking scores against this receptor are unreliable, and nothing says so. `services/protein_preparer/__init__.py:229-235,302-336` | Fix first: use Meeko's receptor path or report `charges: none`/`ph_applied: false`; a golden-file test on atom types |
| R0-2 | high | Meeko's `write_string` returns `(text, success, error)`; only `[0]` is used. On failure an empty PDBQT is written and the ligand is reported prepared (verified: sodium acetate → `successful: 1`, 0-byte file). `services/ligand_preparer/__init__.py:254-271` | Fix now: raise on `success=False`, assert a non-empty file; regression test with a salt |
| R0-3 | high | `prepare_proteins` names outputs by input stem with no collision guard: `a/1abc.pdb` + `b/1abc.pdb` (or `.pdb` + `.cif`) both report success, and one file overwrites the other (verified in image). `services/protein_preparer/__init__.py:452-467` | Reuse the ligand preparer's `claimed` guard |
| R0-9 | high | API.md and DOCKING_PARAMETERS.md say `ph` sets protonation; both preparers ignore it, yet changing `ph` reruns both preparation Steps. `docs/API.md:188,201,405,415`, `docs/DOCKING_PARAMETERS.md:77,86,152` | Document "recorded, not applied" now, or implement (Dimorphite-DL / Open Babel `-p`) |
| R0-23 | medium | An unexpected exception in a Moldina ligand run (missing binary, log write `PermissionError`) leaves `docking_progress.json` at "running" forever and, in parallel mode, aborts the batch. `services/moldina_runner/__init__.py:495-584,719-760` | try/finally with a terminal snapshot; convert to a per-ligand error |
| R0-24 | medium | Moldina exiting 0 with no parseable modes and no output file counts as a success with `best_affinity=None`. `services/moldina_runner/__init__.py:556-558,785-814` | "no poses produced" error |
| R0-25 | medium | Ligands with the same stem from different folders write the same `_out.pdbqt` and log; in parallel mode concurrently. `services/moldina_runner/__init__.py:495,505,538,798` | Refuse or suffix duplicate stems |
| R0-26 | medium | A timed-out tool keeps running (no cancel, stop flag not set), the slot stays busy, and a retry starts a second run in the same `output_dir`; per-run files (`center.txt`, `parameters.txt`, progress, stop flag) have fixed names, so two runs in one folder mix Docking boxes. `common/mcp_base.py:151-212`, `services/moldina_runner/__init__.py:643-676` | Refuse a second live run per `output_dir`; set the stop flag on timeout |
| R0-27 | medium | Without Meeko and with Open Babel failing, the manual PDBQT fallback writes a file with no torsion tree and element-symbol atom types and reports success; the service's own validator rejects that output (verified). `services/ligand_preparer/__init__.py:292-379` | Raise "no PDBQT converter available" |
| R0-28 | medium | RCSB downloads and cache copies are non-atomic and the body is not checked; a truncated or empty/HTML body becomes a permanent cache hit (8 concurrent tool threads make the race real). `services/rcsb_downloader/__init__.py:158-176,234-236,309-311` | Temp file + `os.replace`; validate the body |
| R0-29 | medium | `search_ligands` slices the cached list with the raw `max_results`; a JSON `5.0` works on the first call and raises `TypeError` on the identical cached call (verified). `services/rcsb_downloader/__init__.py:70-74` | Coerce once at the top |
| R0-30 | medium | Any 1–4 alphanumeric token is treated as a chemical component ID, so "urea" skips name resolution and 404s as `UREA` (verified). `services/rcsb_downloader/__init__.py:54-59,144-156,360-373` | Fall back to search on 404 |
| R0-45 | medium | RCSB (true external) has no port, fake or typed errors; tests patch `requests` in the module. `services/rcsb_downloader/__init__.py:16,111,229,302` | `StructureSource` port when RCSB code is next changed |
| R0-54 | low | `pdb_geometry` returns an empty element when columns 77-78 are blank on a long line (protein preparer then types N/O/S as C); alternate locations are all counted. `common/pdb_geometry.py:61-68` | Fall back to the atom name |
| R0-76 | low | Broad catches in the preparers return success-shaped defaults (`rotatable_bonds: 0`, sanitize/Gasteiger failure ignored); batch tools report `status: ok` when 9 of 10 items failed; skipped pose files are not in `errors`. `services/ligand_preparer/__init__.py:262-265,423-426,552-561`, `protein_preparer/__init__.py:130-142,239-242,476-483` | `None` + warnings list; a `partial` status |
| R0-77 | low | Temp SDF from `mkstemp` is closed and removed only on success; a failed MOL2 conversion leaks the fd and leaves `tmp*.sdf` in the output folder. `services/ligand_preparer/__init__.py:477-519` | try/finally |

## Comments
- 2026-12-02: the owner accepted Stage 2, which closes R0-1, R0-3, R0-9, R0-54 and the protein
  part of R0-76.
- 2026-12-03: the owner accepted Stage 3, which closes R0-2, R0-27, the ligand part of R0-76, and
  R0-77.
- 2026-12-03: the owner accepted Stage 4, which closes R0-23, R0-24, R0-25, R0-26, R0-28, R0-29
  and R0-30.
- 2026-12-04, R2 (R2-44): recorded here. R0-45 (no RCSB port, fake or typed errors) is the only
  finding still open; Stage 22 (`StructureSource` port) owns it.
- 2026-12-22: Stage 22 built the `StructureSource` port, `RcsbStructureSource`, `FakeStructureSource`
  and the contract suite `tests/contract/22/`; the downloader's tests no longer patch `requests`.
  R0-45 closes when the owner accepts the batch (review R8).
- 2026-12-23, review R11: R0-45 re-verified as fixed against the finished module (the port, its
  adapter, the fake and `tests/contract/22` are in place and the fake is swapped end to end), so
  every finding of this issue is closed. R0-1, R0-2, R0-3, R0-9, R0-23 to R0-30, R0-76 and R0-77
  were re-verified as holding fixed by both reviewers of the module gate.
