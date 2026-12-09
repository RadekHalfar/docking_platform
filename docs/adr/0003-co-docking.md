# 0003 — When ligands are docked together

- Status: accepted
- Date: 2026-12-09

## Context
"Dock 6lu7 with two ATP" asks for two copies of one ligand. The platform docked one ligand per
Moldina invocation, refused a repeated ligand id, and so could not say yes to it. The Moldina
binary is a fork of AutoDock Vina whose point is docking several ligands at once: given several
paths on `--ligand` it docks them together in one box and reports one affinity for the whole
assembly. Measured on the committed binary (2026-12-09, `docs/MOLDINA_DOCKING.md`), every pose of
a two-copy run holds both copies, and the cost grows faster than the count — 3 / 7 / 28 s for one,
two and four PSO copies, 33.7 / 1008 s for one and two Vina copies. Four copies of ATP already
overflow a 24 Å box.

Ligand screening — one comparable affinity per ligand — is the platform's main use, and an
assembly's affinity is not comparable with a ligand's.

## Decision
- `run_docking` gains `co_dock`, default false, which keeps today's behaviour exactly. With it,
  every path of the call is docked in one invocation, a repeated path being one more copy, and the
  result is **one** entry for the assembly: `ligand_id` `complex_2xATP`, `ligand_ids` naming the
  copies, `affinity_scope: "assembly"`.
- Copies are docked **together in one box**, not as independent repeats (owner, 2026-12-09).
- When a call co-docks, **every** ligand in it goes into the one box, copies and distinct ligands
  alike (owner).
- Co-docking happens **only when asked** (owner). A repeated ligand id without `co_dock` is
  refused, naming co-docking as the way; `co_dock` beside a ligand folder is refused by the one
  source rule (`run_sources.resolve_sources`), so Batch Processing never co-docks.
- The assembly is bounded where the files are written: `MAX_CO_DOCK_LIGANDS` (default 4, bounds
  2–16) in moldina-runner, and a co-dock call whose time estimate
  (`common/docking_budget.co_dock_seconds`) is past the service's `MAX_JOB_RUNTIME_SECONDS` is
  refused before it starts. The orchestrator's timeout reads the same estimate.
- Every reader can ask any entry the same two questions, `co_dock` and `affinity_scope`; the
  Results view labels an assembly by its copies and a Comparison including one warns.

## Alternatives considered
- **Independent repeats** of one ligand (the search's run-to-run spread): a different question,
  which needs a `repeats` parameter, not a repeated id (Future Work).
- **Inferring co-docking from the input mode** (IDs co-dock, a folder screens): the input mode
  would then decide the science, invisibly.
- **Co-docking every multi-ligand run**: ends screening and makes per-ligand Comparison rows
  meaningless.
- **A feasibility check that the copies fit the box**: nothing this stage could defend; the count
  is bounded and the documents say the copies must fit (Future Work).
- **The cap in the source gate as well**: two rules that could drift; one, where the files are
  written, can be configured per deployment.

## Consequences
- A co-dock result is one well-formed entry even when its assembly is meaningless (four ATP in a
  24 Å box scored −0.1 kcal/mol and exited 0); the label and the Comparison warning are the guard.
- The `run_docking` contract is 1.1.0 (additive); job-folder files may carry an assembly id as
  their stem, which the existing suffix-stripping readers already map back.
- A co-dock call is one process with every copy in it, the out-of-memory risk the "never batched"
  rule avoids; the cap and the time budget bound it.
- Vina co-docking is practically limited to two copies at the default one-hour tool limit, and no
  automated check runs one (17 minutes for two copies).
- The parser must read multiplicity and `co_dock` from everyday phrasing; that is measured by the
  `evals/12b/` set against a small local model.
