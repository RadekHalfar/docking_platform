# Contract: protein-preparer

| Field | Value |
|---|---|
| Version | 1.4.0 |
| Status | active |
| Producer (owner) | `services/protein_preparer` |
| Consumers | `services/llm_orchestrator`, the Results and Comparison views, the saved-bundle writer, the redocking validation tier (`tools/redocking_run.py`) |
| Format | JSON Schema 2020-12 |
| Machine-readable definition | `contracts/protein-preparer/protein-preparer.v1.schema.json` |
| Examples | `contracts/protein-preparer/examples/` |

## Purpose
Turns a **Receptor** structure file into a **Prepared structure** the **Docking engine** can
read, and tells the caller which chemistry really ran. The orchestrator needs the receptor
PDBQT path to start docking and the prepared PDB path for the 3Dmol viewer and the Docking
Box picker; the Results and Comparison views need the preparation provenance, because
affinities produced by different preparation pipelines are not comparable.

This page covers the `prepare_proteins` Tool: its arguments and its result. The JSON-RPC
envelope around it, with the error codes, is [mcp-envelope](mcp-envelope.md).

## Operations or messages
| Name | Direction | Request / payload | Response | Errors |
|---|---|---|---|---|
| `prepare_proteins` | orchestrator → protein-preparer | `protein_paths` (array, required), `output_dir` (string, required), `ph` (number, 7.4), `add_hydrogens` (bool, true), `remove_waters` (bool, true), `remove_heteroatoms` (bool, false), `keep_residues` (array) | the batch object below | per-receptor failures are listed in `errors`; transport errors follow the envelope's JSON-RPC codes |

### Batch result
| Field | Type | Meaning |
|---|---|---|
| `status` | `"ok"` / `"partial"` / `"failed"` | `ok` only when **every** requested receptor came through the Meeko `Polymer` path. `partial` when any receptor failed **or fell back** to the hand-written writer. `failed` when none succeeded, or no paths were given |
| `prepared_proteins` | array | one entry per prepared receptor |
| `errors` | array | `{protein, error}` per receptor that produced nothing |
| `successful` / `failed` / `total` | integer | counts; `total` is what was requested |
| `preparation_version` | integer | the pipeline version this batch ran |

### Per-receptor entry
| Field | Type | Meaning |
|---|---|---|
| `id` | string | the input file's stem |
| `input_path` | string | the structure that was read |
| `pdbqt_path` | string | the receptor handed to the docking engine |
| `pdb_path` | string | the all-hydrogen prepared PDB, from the same `Polymer` as the PDBQT, so the viewer and the box picker see the atoms and protonation that were docked |
| `conversion_method` | `"meeko_polymer"` / `"manual_rigid"` | which path ran |
| `charges` | `"amber"` / `"none"` | the partial-charge method really applied |
| `ph_applied` | boolean | whether `ph` really changed the protonation |
| `ph_method` | `"propka"` / `null` | what applied it |
| `preparation_version` | integer | see below |
| `dropped_residues` | array | the **names** of non-standard residues removed from the receptor; compared by name, so a residue removed from one chain only, or one sharing a name with a kept residue, is not listed |
| `dropped_residue_ids` | array | the same removed residues, one object per residue with the identity the deposited file gives it: `chain`, `number` (the residue-number field as deposited, insertion code included, so a string) and `name`. This is the field that shows a residue removed from one chain while a same-named one survives in another |
| `renumbered_residues` | object | `{"<chain>/<deposited field>": number}` for every residue whose residue-number field was not a plain integer (a deposited insertion code, in practice) and was renumbered before Meeko read the PQR — the way back from the number the prepared receptor carries to the identity the deposit gives. `{}` for a receptor without insertion codes |
| `warnings` | array | non-fatal notes: an unhonoured `keep_residues`, a disambiguated output name |
| `fallback_reason` | string | present only on `manual_rigid`: the typed failure that caused the fallback |
| `tool_versions` | object | the chemistry stack that produced this receptor |
| `initial_atoms` / `final_atoms` / `atoms_removed` | integer | the input as read / the written PDBQT / the atoms cleaning removed |
| `checksum` | string | MD5 of the written PDBQT |
| `preparation_params` | object | the parameters the caller **asked for** |

## Semantics
- **Ordering**: `prepared_proteins` follows `protein_paths`; a receptor that produced nothing
  appears in `errors` instead, so the two arrays together account for every request.
- **Idempotency and retries**: preparing the same input with the same parameters and the same
  pinned chemistry stack is deterministic and byte-identical, so a retry is safe and
  overwrites its own output. Two inputs sharing a stem get distinct output paths; the second
  never overwrites the first, and its `warnings` says the name was disambiguated.
- **Size and rate limits**: one receptor takes about 4.5 s for ~300 residues, almost all of it
  pdb2pqr and the `Polymer` build. Batches are prepared sequentially.
- **Time, ids and units**: `ph` is a pH value, 0–14. Charges are elementary charge units.
  `checksum` is MD5. Atom counts are counts of PDB/PDBQT `ATOM`/`HETATM` records.

### What the parameters do, and what they cannot do
- `ph` is applied by **pdb2pqr with PROPKA**, which predicts each titratable residue's pKa
  from its local environment. It really changes the output: on 6LU7, His172 of the S1 pocket
  carries `HE2` at pH 5.0 and not at pH 8.0.
- `remove_waters` maps to pdb2pqr's `--drop-water`.
- `add_hydrogens=false` **cannot be honoured** on the trustworthy path: pdb2pqr protonates
  the receptor at `ph` whatever the caller asks, and the result carries a warning saying so.
- `remove_heteroatoms` and `keep_residues` **cannot be honoured** on the trustworthy path:
  pdb2pqr has no force-field parameters for a non-standard residue, so every one is dropped
  whatever the caller asks. Those residues are named in `dropped_residues`, and a warning
  names them too: a non-empty `keep_residues` says it was not honoured, and otherwise, unless
  the caller asked for `remove_heteroatoms=true`, the warning says which cofactors or ions the
  receptor lost. Dropping them is required when redocking a native ligand; keeping a cofactor
  would need a Meeko residue template per cofactor.
- On the fallback (`manual_rigid`), `remove_heteroatoms=true` removes every `HETATM` residue
  not in `keep_residues`, and `dropped_residues` names them; with the default, the fallback
  keeps them.
- The three atom counts have **no arithmetic relation** to one another. The pipeline removes
  residues, adds hydrogens, and then merges the non-polar ones into their carbons, so
  `final_atoms` is not `initial_atoms - atoms_removed`. Consumers must not compute one from
  the others.

### Charges and what they affect
The docking engine is AutoDock Vina (`--scoring arg (=vina)`), and the Vina scoring function
has **no electrostatic term**: it reads atom types and distances and ignores the PDBQT charge
column entirely. Charges reach a score only under `--scoring ad4`. So an affinity changes
because of the **atom types** — on 6LU7, aromatic carbons typed `A` go from 0 to 213 and
backbone amide N stops being mistyped as the acceptor `NA`. The charges are still real and
still reported, because a zero-filled column is a lie about what was computed and because
`ad4` and `vinardo` remain available.

### Preparation version
`preparation_version` changes when the chemistry changes in a way that makes affinities from
different versions incomparable. **Absent means the result predates versioning**: a consumer
must treat it as not comparable with a versioned result rather than assume they match. The
Comparison view warns when the runs it is showing were not prepared alike, and the saved
bundle records the version of the run it was saved from.

## Errors
| Code | Meaning | Consumer should |
|---|---|---|
| entry in `errors` | that receptor produced nothing; `error` names why | report the receptor as skipped, never substitute a default |
| `status: "partial"` | some receptor failed, or one fell back and so has no real charges | keep the results, and label them as not comparable with a fully prepared run |
| `status: "failed"` | no receptor was produced | stop the workflow; there is nothing to dock |
| `tool: "request"` | the request itself was empty (`protein_paths: []`), and `error` names the input; the result is `failed` with this as its one entry | fix the request; zero work is not success |
| `charges: "none"` with `fallback_reason` | the hand-written writer ran | treat the affinities as indicative only; do not compare them with `amber` results |

A result that reports success always names an existing, non-empty PDBQT. No field is a
success-shaped default: what was *asked for* lives in `preparation_params`, what was *done*
in `conversion_method`, `charges`, `ph_applied` and `ph_method`.

## Security
The tool reads the structure files it is given and writes under `output_dir`, both on the
shared output volume, which is mounted at a different path per container
(`common/path_utils` maps between them). It holds no credentials and makes no outbound
calls. The caller is authenticated by the envelope's shared secret ([mcp-envelope](mcp-envelope.md)).
`protein_paths` and `output_dir` are confined: Each path argument must be absolute and lie, with symbolic links followed and `..` collapsed, in one work folder (a first-level folder under the service's path roots: `/app/orchestrator_output`, `/app/demo_output`, `/app/cache/validation`, or `MCP_PATH_ROOTS`), the same one for every path of the call; otherwise the call is answered -32602 naming the argument before the Tool runs, and nothing is written ([security](../security.md), "Path confinement").

## Compatibility policy
- Additive change (new optional field, new operation): minor version; consumers keep working.
- Removal, rename or changed meaning: major version, with a deprecation window agreed with
  every consumer.
- A tightening (a request refused that used to be accepted, no documented client affected): minor version, described in its changelog row ([ADR 0004](../adr/0004-contract-tightening-as-a-minor-version.md)).
- Adding a value to the `status` enum is a minor version, and consumers must tolerate an
  unknown one rather than fail: `partial` was added this way.
- `charges`, `ph_applied` and `preparation_version` are **required** result fields.
- No consumer pins a copy of this contract yet (there is no
  `tests/fixtures/contracts/protein-preparer/`); when one does, it pins a version in
  `PINNED_VERSION` beside its copies, and `tools/check_contracts.py` validates them against
  that schema in CI. The producer's examples come from real runs; `tests/golden/2/REGENERATE.md`
  records the command that reproduces the receptor behind them.
- The schema holds every Tool's result as `$defs.<tool>` and its arguments as
  `$defs.<tool>_request`, under a root `anyOf`; `tools/check_contracts.py` checks each example
  `<definition>.<case>.json` against the definition its name names, the producer is checked
  against the schema by `tests/contract/14/`, and the Tool's `tools/list` `returns` map names
  exactly the schema's result fields (an array of entries shows one entry's fields).
- The `<tool>.ok.json` examples of the four Tool contracts are one 1HSG/MK1 run, written from
  the producers' real replies with only the chemistry, network and binary stubbed
  (`tests/service_stubs.py`) and checked against a real run by the docker tier
  (`tests/contract/14/test_14_producers_live.py`); other cases come from real runs.

## Changelog
| Version | Date | Change | Deprecation window |
|---|---|---|---|
| 1.4.0 | 2026-12-28 | Additive: `dropped_residue_ids`, the removed residues by chain, number and name, and `renumbered_residues`, the map from a renumbered residue's deposited identity to the number the prepared receptor carries. Both optional, both per receptor; `dropped_residues` keeps its name-only meaning and its readers. A deposited insertion code is now renumbered between pdb2pqr and Meeko, so a receptor that reached only the labelled fallback (every chymotrypsin-numbered serine protease) now prepares on the trustworthy path, and its prepared files carry numbers the deposited file does not. `renumbered_residues` is an empty map for a receptor without an insertion code, which is every structure that needs no renumbering, and 1.3.0's rule for an empty request is unchanged | — |
| 1.3.0 | 2026-12-25 | An empty request (`protein_paths: []`) is `failed` carrying one `tool: "request"` entry naming the input, the same rule in every service (no documented client is affected: the orchestrator skips a Step with no input; the entry's `error` text is the only change to a reply that was already `failed`, so the Results and Comparison views and the saved-bundle writer read what they read before; and the redocking tier always sends one protein path) | — |
| 1.2.0 | 2026-12-17 | `protein_paths` and `output_dir` are confined to one work folder (-32602 otherwise) | — |
| 1.1.0 | 2026-12-14 | Additive: the schema gains the Tool's arguments (`$defs.prepare_proteins_request`); the result moves under `$defs.prepare_proteins`; `tools/list` declares the result's fields in its `returns` map | — |
| 1.0.0 | 2026-12-02 | Initial version. Adds `charges`, `ph_applied`, `ph_method`, `preparation_version`, `dropped_residues`, `warnings`, `fallback_reason` and `tool_versions`; `conversion_method` gains `meeko_polymer`; `status` gains `partial` | — |

## One real example
`prepare_proteins` on the real 6LU7 mmCIF at the default pH 7.4
(`contracts/protein-preparer/examples/prepare_proteins.6lu7.json`, abridged):

```json
{
  "status": "ok",
  "preparation_version": 2,
  "successful": 1,
  "failed": 0,
  "total": 1,
  "prepared_proteins": [
    {
      "id": "6LU7",
      "pdbqt_path": "/app/orchestrator_output/job_20260102_101500_6lu7/prepared/6LU7.pdbqt",
      "conversion_method": "meeko_polymer",
      "charges": "amber",
      "ph_applied": true,
      "ph_method": "propka",
      "preparation_version": 2,
      "dropped_residues": ["010", "02J", "PJE"],
      "dropped_residue_ids": [
        {"chain": "C", "number": "1", "name": "02J"},
        {"chain": "C", "number": "5", "name": "PJE"},
        {"chain": "C", "number": "6", "name": "010"}
      ],
      "renumbered_residues": {},
      "initial_atoms": 2500,
      "final_atoms": 2918,
      "atoms_removed": 113,
      "warnings": [],
      "tool_versions": {
        "meeko": "0.8.0",
        "rdkit": "2026.09.1",
        "gemmi": "0.7.5",
        "pdb2pqr": "3.8.0",
        "propka": "3.5.1"
      }
    }
  ],
  "errors": []
}
```

The fallback's shape is in `prepare_proteins.fallback.json`: `conversion_method:
"manual_rigid"`, `charges: "none"`, `ph_applied: false`, `ph_method: null`, a non-empty
`fallback_reason`, and a batch `status` of `partial`.
