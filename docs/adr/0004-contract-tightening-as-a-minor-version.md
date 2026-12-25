# 0004 — Contract tightening as a minor version

- Status: accepted
- Date: 2026-12-25

## Context
The contracts in `docs/contracts/` carry a version and a compatibility policy: an additive change
is a minor version, and a "removal, rename or changed meaning" a major one with a deprecation
window. Several changes since then are neither. They **tighten** a contract: a request the
producer used to accept is now refused, or a reply that used to claim success now reports a
failure. The envelope's path confinement (1.2.0), its declared-type check (1.3.0), the docking
box that must hold an atom of the receptor (moldina-runner 1.4.0), the refusal of a request with
nothing in it (every service), and the reporting of an SDF record or a pose format the service
cannot handle (ligand-preparer 1.3.0) are all of that kind.

Each was published as a minor version. Read strictly, a tightening changes the meaning of a
request that used to work, which the policy calls major; read by its purpose, no caller that
sent a well-formed request sees any difference, and the reply a caller now gets is the truth
about work the producer did not do (Q1). The platform's consumers are in this repository, so the
question is which reading the versions should follow — and that judgement was owed since review
R6 (R6-18).

## Decision
A change that only **narrows what a producer accepts, or reports a failure it used to hide**, is
a **minor** version, not a major one, on three conditions:

1. **No documented client is affected.** The contract page lists its consumers; the changelog row
   states, for each, why its calls are unaffected. A consumer that would break makes the change
   major.
2. **The tightening is the contract's own promise.** The refusal replaces a wrong result — a dock
   that scored empty space, a success claimed for zero work, a record silently dropped — not a
   working feature. Tightening to make an implementation simpler is not this case.
3. **The page says what is refused and how**, in Semantics and in the Errors table, in the same
   version as the code.

A change that removes a field, renames one, or changes what a successful reply *means* stays
major, with a deprecation window.

## Consequences
- A consumer reading only the version numbers cannot tell a tightening from an addition: it must
  read the changelog row, which the policy section of every contract page now points at.
- The "no documented client is affected" judgement is prose, not a check. It is verified by hand
  at the review stage that follows the change (`/compat-review` for the envelope), per consumer.
- A tightening that turns out to break a consumer is a defect in that judgement, fixed by the
  normal defect route, not by renumbering the contract.
- Outside this repository the rule would be weaker: an unknown consumer cannot be judged
  unaffected. Should a contract gain an external consumer, its page says so, and condition 1 can
  no longer be met for a tightening — it becomes major, with a deprecation window.
