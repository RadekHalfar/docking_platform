# `download_structures` with `formats.ligand = "mol"` always fails

Status: open (needs triage)
Found in: `/plan-stage 4` research, 2026-12-03.
Severity: low. The failure is honest: the ligand lands in `failed_ligands` as "not found". But a
documented format can never work.

## Evidence
`services/rcsb_downloader/__init__.py::download_ligand` builds
`https://files.rcsb.org/ligands/view/<ID>_ideal.<format>` and accepts `sdf` and `mol`. Checked with
curl on 2026-12-03: `HEM_ideal.sdf` returns 200 (`text/plain`), and `HEM_ideal.mol` returns 404
(`text/html`, "File [HEM_ideal.mol] did not match any known pattern"). RCSB publishes the ideal
coordinates as SDF only.

## Options
Drop `mol` from the accepted formats and from the tool description, or download the SDF and
convert it locally. This is a contract change to `download_structures`, so it needs a
compatibility decision.
