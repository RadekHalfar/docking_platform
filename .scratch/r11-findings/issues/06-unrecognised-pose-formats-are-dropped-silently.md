# Unrecognised pose formats are dropped silently

Status: fixed in Stage 24 (2026-12-25)
Severity: low
Found in: review R11 (R11-11), 2026-12-23, by reading the code.

## Evidence
`convert_docked_poses` keeps only the formats it supports and falls back to all three when none is
left (`services/ligand_preparer/__init__.py:587`):

    formats = tuple(f for f in formats if f in self._SUPPORTED_POSE_FORMATS) or self._SUPPORTED_POSE_FORMATS

A caller asking for `formats: ["pdbqt"]` -- the one format this tool never writes -- therefore gets
sdf, pdb and mol2, and nothing in the reply says the request was not applied. `docs/contracts/
ligand-preparer.md:29` promises "one `<format>_path` per requested format that was written", which
is true of what is there and silent about what was asked for.

This is the "a parameter that is not applied says so in the result" clause of Q1, the same clause as
the owner decision R10-13 (the docking runner's clamped numbers).

## Recommendation
Refuse an unknown format naming it, or add the ignored names to the reply. Decide it with R10-13, so
every service reports an unapplied parameter the same way.
