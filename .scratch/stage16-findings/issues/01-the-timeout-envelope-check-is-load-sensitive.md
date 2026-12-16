# Stage 13's timeout envelope check failed once under load

Status: open (needs triage)
Severity: low (a flaky check, no product defect seen)
Found in: Stage 16 close, 2026-12-16, in the mutation runner's baseline run
(`tools/mutate.sh --tag s16 ...`, mcp-docking-base:s16 container).

## Evidence
- `tests/characterization/13/test_13_envelope_unchanged.py::test_a_tool_past_its_limit_is_200_and_32003[slow_hook_raises-...]`
  asserts the timed-out reply comes back in under 4 s for a 1 s tool timeout. It measured
  5.64 s (`assert (32102.607002068 - 32096.969576076) < 4`).
- At that moment a throwaway stack of five containers and a Playwright browser were running on the
  same machine. The same check passed in the full host suite the same day, and in the mutation
  re-run with the machine quiet.

## Recommendation
Leave it, unless it fails again on a quiet machine. A fix would widen a frozen check's bound
(`/amend-acceptance 13`, the owner's call), or mutation runs could be kept apart from other Docker
work, as `/close-stage` already asks for the full suite.

## Comments
