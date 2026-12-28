# R14 - review: Stages 26-28 (Tier 2)

Status: IN PROGRESS (started 2026-12-28, tag `stage-R14-start`)
Batch: 26 27 28 → review R14

## Goal
Review the batch of Stages 26, 27 and 28 against their designs, and check both sides of the three
additive contract changes the batch makes.

## Scope
- The Tier-2 review axes over `stage-26-start..HEAD`.
- The compatibility checks of the contract changes: `run_docking`'s `seed` (1.5.0), the job folder's
  progress snapshot and `parameters_<run_id>.txt` (1.4.0), the saved bundle's `metadata.json`
  (1.3.0) and `prepare_proteins`' `dropped_residue_ids` and `renumbered_residues` (1.4.0) —
  producer, consumers, the committed examples, and each side's pinned copy.
- Whether the amendments the batch carried (`/amend-acceptance 4`, `10`, `20`, `24`) left the
  amended checks pinning promises rather than structure.
- The Future Work rows each stage declined, re-read against the code the batch leaves behind:
  the progress file's stale `running`, `log_path`'s asymmetry, R11-28/R11-30's `entry` dict,
  R12-41's URL table and R11-8's launcher split.
- Triage of its own findings; the owner's decisions wait for the acceptance stop.

## Exit criteria
The review's own, as the batch's approval set them:

1. Every exit criterion of Stages 26, 27 and 28 is met by the code, and each stage's frozen checks
   pin the promise rather than the construction.
2. Each stage's detailed design, which the owner has not seen, is listed decision by decision with
   whether the code conforms.
3. Both sides of the four contract changes agree: producer, consumers, the committed examples and
   each side's pinned copy.
4. Every finding is triaged, with the owner's decisions left for the acceptance stop.

## Target
Range `stage-26-start..HEAD` = `7513885..abb1815`, 48 commits, 13 changed source files (502 changed
lines in the source dirs), the working tree clean. Mode: **full** (the plan's profile is Full, and
the diff is over the light-mode line count).
