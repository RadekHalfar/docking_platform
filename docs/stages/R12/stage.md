# Stage R12 - Review: M4 entry points and tooling (Tier 3)

Status: NOT STARTED

Tier: 3 - Module gate for M4 entry points and tooling:
`installer/`, `docker_build.sh`/`.ps1`, the example and benchmark scripts, the CI
workflows, the test, lint, type and mutation configuration, the throwaway-stack
harness, and the docs tree.
Covers every stage that touched it: 1, 18, 19, 19b. Target range: recorded when it runs.

## Goal
The module's acceptance gate: re-verify that every earlier review's findings about this module
still hold against the finished code, and that the module works end to end as a whole.

This module exists so the installer, the scripts, the build and the docs have an owner and a gate of their own.

## Scope
- In:
  - the installer's OS branches and the build scripts
  - the test tiers, markers, socket guard and throwaway-stack harness as they now stand
  - the pins, locks, digests and action SHAs
  - the docs tree against the code, including `docs/install.md` and `docs/security.md`
  - every R1-R8 finding that named these files, re-checked
- Out: product code in M1, M2 and M3.

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner; a clean pass is
  reported as clean (G5).
- Every earlier finding touching this module re-verified against the finished module, each marked
  holds / fixed / superseded.
- Q6 demonstrated: the default suite opens no socket and writes no repo state, the ruff baseline and `.importlinter` exception count are at or below their recorded values, and a deliberate increase in either fails CI.
- Q7 demonstrated: no paid provider is reachable from CI, and the validation tier's budget is recorded and met.
- A clean-checkout build and install exercised as far as this host allows, with every skipped step named.
- Mutation testing on this module's changed files, with surviving mutants listed.
- The module declared done, or the remaining gaps named as stages in the plan.
- Method: `development_process_rules.md` section 4, Tier 3, with a second-model pass.

## Real-data example
From a clean checkout on this host: build every image, bring up the stack the way `docs/install.md` says, run the documented commands, and run the installer in a clean container up to its Docker check.

## Design
### Approach
### Risks and open questions

## Spec tests
None: a review stage has no acceptance folder.

## Close report

## Acceptance findings

## Delivered
