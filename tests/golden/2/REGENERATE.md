# Regenerating the receptor golden set

`6LU7.receptor.pdbqt` is the receptor PDBQT that `prepare_proteins` produces from
`6LU7.cif` at the default pH 7.4, compared byte for byte by
`tests/acceptance/2/test_stage2_receptor_chemistry.py`. `versions.json` records the
chemistry stack that produced it and `summary.json` its measured shape.

The input is committed here on purpose: `cache/` is git-ignored, so without it CI could
never reproduce the file it is checking.

## The command

From the repository root, with the `mcp-protein-preparer` image built
(`./docker_build.sh --tag <tag>`):

```sh
MSYS_NO_PATHCONV=1 docker run --rm \
  -v "$PWD:/workspace:ro" \
  -v "$PWD/tests/golden/2:/golden" \
  -w /workspace -e PYTHONPATH=/workspace \
  mcp-protein-preparer:latest python /workspace/tests/golden/2/regenerate.py
```

It rewrites `6LU7.receptor.pdbqt`, `versions.json` and `summary.json`, and prints both
JSON files so the new numbers can be compared with the old ones in the diff.

## When to run it

Only when the output is *meant* to change:

- a pin moves in `requirements/chemistry.in` or `requirements/protein-preparer.in`
  (meeko, rdkit, gemmi, pdb2pqr, propka), or
- the receptor pipeline itself changes.

In either case the regeneration belongs in its own commit, with the reason and the
before/after numbers in the message, so the chemistry change is reviewable rather than
buried in an unrelated diff. A golden file that is regenerated to make a failing test pass
is not evidence of anything.

## Determinism

The pipeline is deterministic: two runs in one container give identical bytes for both the
intermediate PQR and the PDBQT. That is why a byte-exact comparison is worth having at all.
It has **not** been verified across CPU architectures, so a mismatch on a different host is
a line-ending or an architecture question before it is a chemistry one — check
`git ls-files --eol tests/golden/2` first (`.gitattributes` keeps this directory at LF), then
compare `versions.json` with the installed versions, which
`test_the_installed_versions_are_the_versions_recorded_beside_the_golden_file` does for you.
