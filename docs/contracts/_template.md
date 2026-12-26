# Contract: <name>

| Field | Value |
|---|---|
| Version | 1.0.0 |
| Status | draft / active / deprecated (until YYYY-MM-DD) |
| Producer (owner) | <module> |
| Consumers | <module>, <module> |
| Format | <OpenAPI 3.1 / JSON Schema 2020-12 / AsyncAPI 3 / protobuf> |
| Machine-readable definition | `contracts/<name>/<name>.v1.<ext>` |
| Examples | `contracts/<name>/examples/` |

## Purpose
<What this contract lets the consumers do, in two or three sentences.>

## Operations or messages
| Name | Direction | Request / payload | Response | Errors |
|---|---|---|---|---|

## Semantics
- Ordering: <…>
- Idempotency and retries: <…>
- Size and rate limits: <…>
- Time, ids and units: <formats, time zones, units>

## Errors
| Code | Meaning | Consumer should |
|---|---|---|

## Security
<Authentication, authorization, which side may call what, data sensitivity.>

## Compatibility policy
- Additive change (new optional field, new operation): minor version; consumers keep working.
- Removal, rename or changed meaning: major version, with a deprecation window agreed with every consumer.
- A tightening (a request refused that used to be accepted, no documented client affected): minor version, described in its changelog row ([ADR 0004](../adr/0004-contract-tightening-as-a-minor-version.md)).
- Consumers pin a version (`tests/fixtures/contracts/<name>/PINNED_VERSION`, beside their pinned copies of the examples) and `tools/check_contracts.py` validates those copies against the pinned schema in CI; the producer runs every example against its real implementation in CI.

## Changelog
| Version | Date | Change | Deprecation window |
|---|---|---|---|
| 1.0.0 | YYYY-MM-DD | Initial version | — |
