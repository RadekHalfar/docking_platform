# Architecture

## Level
<L0 / L1 / L2 / L3> — evidence: <facts meeting the A0 trigger>. Decision: `docs/adr/0001-architecture-level.md`.

## Context
```mermaid
flowchart LR
  user([User]) --> app[<System>]
  app --> ext1[(<External system>)]
```

## Modules and slices
| Module / slice | Purpose | Inbound adapters | Depends on |
|---|---|---|---|

## Ports
| Port | A4 category | Adapters | Fake | Contract suite |
|---|---|---|---|---|

## Composition root
`<path>` — reads config, builds adapters, injects them.

## Enforcement
`<command>` (e.g. `lint-imports`), run in the full suite and CI.
Ratchet exceptions remaining (existing codebases): <n>, listed in `<config file>`.
