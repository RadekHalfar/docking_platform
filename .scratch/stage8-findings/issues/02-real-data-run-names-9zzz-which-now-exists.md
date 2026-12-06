# Stage 8's real-data run names 9ZZZ as a protein RCSB does not have, but 9ZZZ now exists

Status: fixed by the acceptance amendment of 2026-12-06 (re-approved the same day)
Found in: Stage 8 close, 2026-12-06, running the real-data example on a throwaway stack.
Severity: low. The checks are right; only the example's input is out of date.

## Evidence
- `docs/stages/8/acceptance.md` ("Real-data run") says `set protein to 9ZZZ`, then expects the
  Rerun's download to fail and the save to be refused.
- On 2026-12-06 that Rerun completed: RCSB serves `9ZZZ` (HEADER `DNA BINDING PROTEIN/DNA`,
  deposited 08-JAN-26). `state` showed `Last Status: completed` and `save results as trial`
  wrote a bundle. That is correct behaviour, because the Rerun really did complete.
- `https://files.rcsb.org/download/9ZZX.pdb` and `.cif` both answer 404. With `9ZZX` the run gives
  exactly the expected output (close report, item 5).

## Recommendation
Use `9ZZX` when running the acceptance check. If the spec text should change too, the owner types
`/amend-acceptance 8` to replace `9ZZZ` with `9ZZX`. The stage file's real-data example already
says `9ZZX`. Any ID can become real later, so a check that needs a missing entry should first
confirm with a HEAD request that the ID is missing.

## Comments
- 2026-12-06: the owner typed `/amend-acceptance 8`; the acceptance-author replaced 9ZZZ with 9ZZX in
  `acceptance.md` and `stage8_support.py` and added the check that the ID is missing.
