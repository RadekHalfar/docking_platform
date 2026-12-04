# Coding standards

Read during review (the `code-review` Standards axis and the stage-reviewer). Mechanical rules
live in tooling (lint, types, architecture tests, pre-commit); this file holds judgement calls.
Source: the engineering playbook's architecture rules; project-specific additions at the end.

## Structure
- The code uses the architecture level recorded in `docs/adr/0001-architecture-level.md`; structure beyond that level is a finding.
- Each layer, port and helper earns its place: if deleting it would make complexity vanish, it is a pass-through.
- Slices communicate through their public application interface or domain events.
- `shared/` holds concepts that mean the same everywhere; each addition has a stated reason.

## Ports and adapters
- True-external and remote dependencies sit behind a port with a fake and a contract suite; local stand-ins are used directly unless a quality attribute asks for swapping them.
- Ports use the application's vocabulary; vendor types stay inside adapters, both directions.
- Adapters translate vendor errors into the port's typed errors.
- Adding a provider changes adapters, contract-suite registration and config only.

## Errors and logging
- Broad catches happen only at I/O boundaries and produce a typed failure; domain errors surface with their cause.
- Logs at boundaries use structured fields and a correlation id; secrets, tokens and full untrusted payloads stay out.

## Tests
- Tests exercise public interfaces (the seams agreed in the stage design); expected values come from an independent source.
- Tests that write persistent state clean up on pass and on failure.
- Every development-log fix has a regression test.

## Naming and docs
- Names come from `GLOSSARY.md`; new domain terms are added there first.
- Public interfaces have docs; docs change in the same commits as the code.

## Project-specific
- Comments, docstrings and docs describe the code as it is now. They carry no history: no
  "added in Stage N", no "(Stage 4)", no "Seam 2 of the Stage 5 design"; that belongs in the
  CHANGELOG, the stage files and the commit log. Two kinds of pointer are not history and stay:
  a forward pointer to planned work ("Stage 14 adds the schema"), and a "Revisit (R1-n, …)"
  comment that gives a review finding's symptom, fix and trigger, which is where review
  triggers live (owner, 2026-12-04).
