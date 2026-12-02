# Regenerating the ligand golden set

`HEM_ideal.sdf` is today's RCSB ideal-coordinate SDF for haem, the real metal-coordinated
cofactor this stage's checks prepare. `summary.json` records what the pipeline produces from
it at both pH values the stage's exit criterion pins, and `versions.json` the chemistry stack
that produced them.

The input is committed here on purpose: `cache/` is git-ignored, so without it CI could never
reproduce the check at all.

## No byte-exact file here

Unlike the receptor golden set, this directory holds **no PDBQT**. The ligand pipeline runs an
MMFF geometry optimisation whose last floating-point digits are not a promise this stage can
keep across CPUs, so what is pinned is what decides docking:

- the atom-type histogram, including that the iron is typed `Fe` and not dropped
- `TORSDOF`, and the `rotatable_bonds` read back from it
- `repairs`, `charges`, `ph_applied` and `ph_method`
- that the batch reports `ok` with no warnings

The real evidence that the file is usable is the real-dock check
(`tests/acceptance/3/test_stage3_real_dock.py`), which hands the prepared PDBQT to the Moldina
binary and requires no `PDBQT parsing error`.

## Both pH values

`summary.json` has two entries, because the pH is part of what is being pinned:

| Case | Atom types | `TORSDOF` |
|---|---|---|
| `default_ph_7.4` | `{C: 34, N: 4, Fe: 1, OA: 4}` | 8 |
| `ph_2.0` | `{C: 34, N: 4, Fe: 1, OA: 4, HD: 2}` | 10 |

Haem's two propionic acid groups ionise at physiological pH, which takes their two `HD`
hydroxyl hydrogens and the two O–H torsions with them. The acidic case is the same molecule
with those hydrogens kept, and it is also what the pipeline produces when
`add_hydrogens=False` suppresses the pH step — which is why both are recorded: a single
histogram here was once read as the pH-7.4 target when it was the pH-not-applied one.

## The command

From the repository root, with the `mcp-ligand-preparer` image built
(`./docker_build.sh --tag <tag>`) — the image must carry the `dimorphite-dl` pin, so an image
older than Stage 1 cannot run this:

```sh
MSYS_NO_PATHCONV=1 docker run --rm \
  -v "$PWD:/workspace:ro" \
  -v "$PWD/tests/golden/3:/golden" \
  -w /workspace -e PYTHONPATH=/workspace \
  mcp-ligand-preparer:latest python /workspace/tests/golden/3/regenerate.py
```

It rewrites `versions.json` and `summary.json`, and prints both so the new numbers can be
compared with the old ones in the diff.

## When to run it

Only when the output is *meant* to change:

- a pin moves in `requirements/chemistry.in` or `requirements/ligand-preparer.in`
  (meeko, rdkit, dimorphite-dl), or
- the ligand pipeline itself changes.

In either case the regeneration belongs in its own commit, with the reason and the
before/after numbers in the message, so the chemistry change is reviewable rather than buried
in an unrelated diff. A golden file regenerated to make a failing test pass is not evidence of
anything.

## Determinism

The atom types, `TORSDOF` and the formal charges are stable across runs in one container; the
coordinates are stable to about 1e-3 Å, which is why nothing here compares them. If the
histogram differs on another host, compare `versions.json` with the installed versions first
— `tests/acceptance/3/test_stage3_version_reporting.py` does that for you — and check
`git ls-files --eol tests/golden/3` (`.gitattributes` keeps this directory at LF).
