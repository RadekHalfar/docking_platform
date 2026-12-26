# Contract: rcsb-downloader

| Field | Value |
|---|---|
| Version | 1.3.0 |
| Status | active |
| Producer (owner) | `services/rcsb_downloader` |
| Consumers | `services/llm_orchestrator` (`download_structures`), the CLI's ligand search in `nlp_orchestrator.py` (`search_ligands`) |
| Format | JSON Schema 2020-12 (the Tools' arguments and results); the downloaded structure files |
| Machine-readable definition | `contracts/rcsb-downloader/rcsb-downloader.v1.schema.json`, the v1 schema set of Stage 14: `$defs.<tool>` is a Tool's result, `$defs.<tool>_request` its arguments |
| Examples | `contracts/rcsb-downloader/examples/` (`<definition>.<case>.json`) |

## Purpose
Fetches a **Receptor** structure by **PDB ID** and **Ligand** structures by RCSB chemical
component id (or by name) from the RCSB, so the preparers have whole files to work on. The
orchestrator needs each requested ligand's file or the reason it has none, and needs to know
when a name was turned into a component id on its behalf.

This page covers both Tools (`download_structures` and `search_ligands`): their arguments,
their results, and the rule for what counts as a downloaded file. `tools/list` declares each
result's top-level fields in the Tool's `returns` map, the same names as the schema's.

## Operations or messages
| Name | Direction | Request / payload | Response | Errors |
|---|---|---|---|---|
| `download_structures` | orchestrator → rcsb-downloader | `protein_id`, `ligand_ids`, `enable_name_resolution` (bool, false), `formats` (`{"protein": "pdb"\|"cif", "ligand": "sdf"\|"mol"}`), `save_dir` (required) | the result object below | an invalid or unusable protein fails the call (`-32000`); a ligand that cannot be downloaded is listed in `failed_ligands` |
| `search_ligands` | CLI → rcsb-downloader | `name` (required), `max_results` (number, 10) | `{query, candidates: [{component_id, name, score}]}` | a search API failure fails the call; a non-numeric `max_results` too |

### `download_structures` result
| Field | Type | Meaning |
|---|---|---|
| `protein_path` | string / null | the saved receptor file, null when no `protein_id` was given |
| `ligand_paths` | array of string | one saved file per downloaded ligand, in request order |
| `sources`, `checksums` | object | the URL and MD5 of the protein and of each ligand |
| `failed_ligands` | array | one `{ligand_id, error}` per ligand that could not be downloaded; always present |
| `name_resolutions` | array | one `{query, component_id, via}` per ligand name resolved through the RCSB search; always present, `[]` when none |
| `status` | `"ok"`, `"partial"`, `"failed"` | `ok`: every requested file arrived; `partial`: a ligand was lost (named in `failed_ligands`) but something arrived; `failed`: nothing arrived |

`via` is `"search"` for a name that does not look like a component id and was resolved
before downloading, and `"search_after_not_found"` for an id-shaped token (1–5 ASCII
alphanumerics) that RCSB did not have, which is then searched as a name — `"urea"` is not
the component `UREA`, so it downloads `URE`. Both need `enable_name_resolution: true`. With
it off, a not-found ligand's error ends `; name resolution is off (enable_name_resolution
or search_ligands)`. A search with no hit leaves the ligand failed as not found; the
service never invents a component id.

### `search_ligands`
`max_results` is coerced once, before the cache is consulted: `int(float(x))` clamped to
1–50, `None` meaning 10, and anything non-numeric is an error. An identical call is
answered from the in-memory cache with the same candidates.

### What counts as a downloaded file
A body is saved only when it is a whole file of the requested format; otherwise the
download fails (`InvalidStructureBody`) and nothing is written:

| Body | Rule |
|---|---|
| any | not empty, and not an HTML page (RCSB answers a missing file with a 404 HTML page) |
| SDF / MOL | has an `M  END` line |
| PDB | has an `ATOM` or `HETATM` record and its last non-empty line is the `END` record |
| mmCIF | starts with `data_` and its last non-empty line is `#` |

The refusal names its reason: `empty`, `html`, `truncated: <what is missing>`, or for an
mmCIF that does not start with `data_`, `not an mmCIF file`.

The mmCIF ending is the wwPDB archive's convention (true of every file measured), not a
format guarantee; a false refusal is a visible failure, never a silent one.

Files are written to a temporary file in the target folder and moved into place with
`os.replace`, readable by other users, so no reader sees a partial file and an interrupted
write leaves nothing behind. The same holds for the cache copy. A cached file that fails
the rule is not served and is replaced by a fresh download.

## Semantics
- **Ordering**: `ligand_paths`, `sources.ligands` and `checksums.ligands` follow
  `ligand_ids`, skipping failed ligands.
- **Idempotency and retries**: a repeat call is safe; it is served from the file cache when
  the cached file passes the rule, and overwrites the files in `save_dir` atomically.
- **Size and rate limits**: one HTTPS request per uncached file, 30 s timeout each.
- **Time, ids and units**: component ids are upper-cased; `checksum` is MD5 of the saved
  file.

## Errors
| Code | Meaning | Consumer should |
|---|---|---|
| entry in `failed_ligands` | that ligand has no file; `error` says why (`Ligand X not found on RCSB`, a network failure, or an unusable body) | report the ligand as skipped |
| entry in `errors` with `tool: "request"` | the request had nothing to download (no `protein_id`, and no usable `ligand_ids` token), and `error` names the inputs; the result is `failed` with this as its one entry, and no metadata file is written | fix the request; zero work is not success |
| entry in `name_resolutions` | the service chose this component for a name | show the user which component was docked for their name |
| `-32000 Tool execution failed: Invalid PDB ID ...` / `Failed to download ...` / `... is not usable: ...` | the protein could not be downloaded | stop the workflow |

## Security
The tool makes outbound HTTPS calls to `files.rcsb.org` and to the search host only (the
search host is `RCSB_SEARCH_URL`, default `search.rcsb.org`), with a
PDB id of exactly four ASCII letters or digits and a component id of one to five in the URL. It
writes under `save_dir` and its cache folder. It holds no credentials. The caller is
authenticated by the envelope's shared secret ([mcp-envelope](mcp-envelope.md)). `save_dir` is
confined: Each path argument must be absolute and lie, with symbolic links followed and `..` collapsed, in one work folder (a first-level folder under the service's path roots: `/app/orchestrator_output`, `/app/demo_output`, `/app/cache/validation`, or `MCP_PATH_ROOTS`), the same one for every path of the call; otherwise the call is answered -32602 naming the argument before the Tool runs, and nothing is written ([security](../security.md), "Path confinement").

## Compatibility policy
- Additive change (new optional field, new operation): minor version; consumers keep working.
- Removal, rename or changed meaning: major version, with a deprecation window agreed with
- A tightening (a request refused that used to be accepted, no documented client affected): minor version, described in its changelog row ([ADR 0004](../adr/0004-contract-tightening-as-a-minor-version.md)).
  every consumer.
- `failed_ligands` and `name_resolutions` are **required** result fields.
- The schema and its examples are checked by `tools/check_contracts.py` (each example against
  the definition its name names); the producer is checked against them by
  `tests/contract/14/`, and its `tools/list` `returns` map names exactly the schema's result
  fields.

## Changelog
| Version | Date | Change | Deprecation window |
|---|---|---|---|
| 1.3.0 | 2026-12-25 | A request with nothing to download is `failed` carrying one `errors` entry (`tool: "request"`) naming the inputs, and writes no `ligands_download_meta.json`, the same rule in every service (no documented client is affected: the orchestrator calls this Tool only with a protein id or ligand ids, and the reply was already `failed`, with no reason and a metadata file nobody reads for an empty call; the CLI's ligand search calls `search_ligands`, which this row does not touch) | — |
| 1.2.0 | 2026-12-17 | `save_dir` is required and confined to one work folder (-32602 otherwise; its relative default could only be refused); component ids may have five characters; a PDB id is ASCII only | — |
| 1.1.0 | 2026-12-14 | Active. The schema (both Tools' arguments and results) and examples; `status` says whether the call delivered what it was asked for (`partial`, `failed`) instead of always `ok`, a change made while the contract was a draft; the orchestrator, its one reader, the one reader of `download_structures`, reads all three through `step_outcome` | — |
| 1.0.0 | 2026-12-03 | Result fields written. Adds `name_resolutions`; an empty, HTML or truncated body is a download failure and is never cached; `max_results` is coerced before the cache | — |

## One real example
`download_structures(ligand_ids=["urea"], enable_name_resolution=true)` against the live
RCSB on 2026-12-03 (paths shortened):

```json
{
  "protein_path": null,
  "ligand_paths": ["/tmp/downloads/URE.sdf"],
  "sources": {
    "protein": null,
    "ligands": ["https://files.rcsb.org/ligands/view/URE_ideal.sdf"]
  },
  "checksums": {
    "protein": null,
    "ligands": ["b913307d115054fbf125aaec66b68761"]
  },
  "failed_ligands": [],
  "name_resolutions": [
    {"query": "urea", "component_id": "URE", "via": "search_after_not_found"}
  ],
  "status": "ok"
}
```
