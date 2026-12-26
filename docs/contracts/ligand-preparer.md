# Contract: ligand-preparer

| Field | Value |
|---|---|
| Version | 1.3.0 |
| Status | active |
| Producer (owner) | `services/ligand_preparer` |
| Consumers | `services/llm_orchestrator`, the Results and Comparison views, the pose viewer, the saved-bundle writer, the redocking validation tier (`tools/redocking_run.py`) |
| Format | JSON Schema 2020-12 |
| Machine-readable definition | `contracts/ligand-preparer/ligand-preparer.v1.schema.json` |
| Examples | `contracts/ligand-preparer/examples/` |

## Purpose
Turns a **Ligand** structure file into a **Prepared structure** the **Docking engine** can
read, and tells the caller which chemistry really ran. The orchestrator needs the ligand
PDBQT path to start docking; the Results and Comparison views need the preparation
provenance, because affinities produced by different preparation pipelines are not
comparable — and the **Ligand protonation** this service applies decides which molecule was
docked at all.

This page covers both Tools, `prepare_ligands` and `convert_docked_poses`: their arguments
and their results. The JSON-RPC envelope around them, with the error codes, is
[mcp-envelope](mcp-envelope.md).

## Operations or messages
| Name | Direction | Request / payload | Response | Errors |
|---|---|---|---|---|
| `prepare_ligands` | orchestrator → ligand-preparer | `ligand_paths` (array, required), `output_dir` (string, required), `ph` (number, 7.4), `add_hydrogens` (bool, true), `generate_3d` (bool, true), `optimize` (bool, true) | the batch object below | per-ligand failures are listed in `errors`; transport errors follow the envelope's JSON-RPC codes |
| `convert_docked_poses` | orchestrator → ligand-preparer | `pose_results` (array, required), `output_dir` (string, required), `formats` (array of `sdf`/`pdb`/`mol2`) | `{status, converted, errors}`; each `converted` entry is `{ligand_id, num_poses, conversion_method, <format>_path...}`, one `<format>_path` per requested format that was written | a pose file that could not be read is listed in `errors` with its `ligand_id`, a format it cannot write with `tool` and `format`, an empty request with `tool: "request"` (every entry has `error`); `status` is `ok`, `partial` (some poses lost) or `failed` (none converted) |

### Batch result
| Field | Type | Meaning |
|---|---|---|
| `status` | `"ok"` / `"partial"` / `"failed"` | `ok` only when **every** requested ligand was prepared by Meeko or supplied already prepared. `partial` when any ligand failed **or took the Open Babel fallback**. `failed` when none succeeded, or no paths were given |
| `prepared_ligands` | array | one entry per prepared molecule |
| `errors` | array | `{ligand, error, tool}` per ligand that produced nothing |
| `successful` / `failed` / `total` | integer | independent counts, not parts of one sum: `total` is the number of input **paths**, `successful` the prepared molecules (as `total_ligands`), and `failed` the entries in `errors`, one per molecule that failed. A multi-molecule SDF can therefore give `successful + failed > total`, and an empty request gives `total: 0, failed: 1` |
| `total_ligands` | integer | molecules prepared; it can exceed `total`, because one multi-molecule SDF expands into one prepared ligand per record |
| `preparation_version` | integer | the pipeline version this batch ran |

### Per-ligand entry
| Field | Type | Meaning |
|---|---|---|
| `id` | string | the input file's stem; when one SDF holds several molecules, `<stem>_<n>` (n from 1), with the record's title in `sdf_title` |
| `input_path` | string | the structure that was read |
| `pdbqt_path` | string | the ligand handed to the docking engine: existing, non-empty, and accepted by the engine |
| `pdb_path` | string or null | the prepared all-hydrogen PDB the PDBQT was written from; `null` when the caller supplied the PDBQT |
| `conversion_method` | `"meeko"` / `"openbabel"` / `"provided"` | which path ran |
| `charges` | `"gasteiger"` / `"unknown"` | the partial-charge method really applied; `unknown` means the file came from the caller |
| `ph_applied` | boolean | whether `ph` really changed the protonation |
| `ph_method` | `"dimorphite-dl"` / `null` | what applied it |
| `preparation_version` | integer | see below |
| `rotatable_bonds` | integer / `null` | the written PDBQT's `TORSDOF`; `null` with a warning when the file carries none |
| `repairs` | array | chemistry this service changed to make the molecule preparable, one name per repair |
| `warnings` | array | non-fatal notes: a pH accepted and not applied, an optimisation that did not converge, a missing `TORSDOF` |
| `fallback_reason` | string | present only on `openbabel`: why Meeko did not run |
| `tool_versions` | object | the chemistry stack that produced this ligand |
| `checksum` | string | MD5 of the written PDBQT |
| `preparation_params` | object | the parameters the caller **asked for** (empty for `provided`) |
| `note` | string | present only on `provided`: the file was used as-is |
| `source_file` / `molecule_index` / `molecule_count` / `sdf_title` | string / integer / integer / string or null | present only when one SDF held several molecules: which file, which record of how many, and its title. `molecule_index` is the record's **position in the file**, counted from 1 over every record the file holds, readable or not, and `molecule_count` every record in it |

`note` and the four multi-molecule fields are declared in the schema's `preparedLigand`.

## Semantics
- **Ordering**: `prepared_ligands` follows `ligand_paths`, and a multi-molecule SDF expands
  in file order. A ligand that produced nothing appears in `errors` instead, so the two
  arrays together account for every request.
- **A record RDKit cannot read**: it is reported as one `errors` entry naming the file and the
  record's position (`<path> (molecule <n>/<total>)`), and the records after it keep their own
  positions in their ids and in `molecule_index`; the result is `partial`. A file no record of
  which can be read is `failed` with `No valid molecules in <path>`.
- **A pose format the service cannot write**: `convert_docked_poses` writes `sdf`, `pdb` and
  `mol2`. Any other name in `formats` (`pdbqt`, an unknown name) is **not written** and is
  reported as an `errors` entry naming the format; the rest of the request is served, and the
  result is `partial`, or `failed` when nothing could be written.
- **Idempotency and retries**: a retry with the same input, parameters and pinned chemistry
  stack is safe and overwrites its own output. It is **not** byte-identical: the pipeline
  runs an MMFF force-field optimisation whose last floating-point digits vary. The atom
  types, the torsion count and the formal charges are stable; the coordinates are stable to
  about 1e-3 Å.
- **Size and rate limits**: a drug-sized ligand takes well under a second; haem with its
  metal repair about 1.5 s. Batches are prepared sequentially.
- **Time, ids and units**: `ph` is a pH value, 0–14. Charges are elementary charge units.
  `checksum` is MD5. `rotatable_bonds` is AutoDock's `TORSDOF`, a count of rotatable
  torsions, not of rotatable bonds in the RDKit sense.

### What the parameters do, and what they cannot do
- `ph` is applied by **dimorphite-dl**, which enumerates each ionisable group's protonation
  state from its pKa and keeps the state the requested pH selects. It really changes the
  output: ibuprofen's carboxylic acid is neutral at pH 2.0 and an anion at pH 7.4, and
  haem's two propionic acid groups ionise at physiological pH, which removes two `HD`
  hydrogens and two torsions. **The molecule that is docked depends on `ph`**, so two runs
  at different pH values are not comparable.
- `ph` is applied to the **bonding and charges only**: the pH step keeps the heavy-atom
  coordinates of a 3D input. With `optimize: true` (the default) the geometry is then
  minimised, which moves the atoms; `optimize: false` keeps the input geometry.
- `add_hydrogens: false` **suppresses the pH step** — there is nothing to protonate — and the
  result then reports `ph_applied: false`, `ph_method: null` and a warning saying `ph` was
  accepted and not applied.
- A caller-supplied PDBQT is used as-is: `conversion_method: "provided"`, `charges:
  "unknown"`, `ph_applied: false`. This service did not compute that file's chemistry and
  does not claim to know it.
- `repairs` names what was changed. `metal_ligated_charge` neutralises an N, O or S that
  carries a negative formal charge **and** coordinates one of Fe, Zn, Mg, Mn, Cu, Co, Ni or
  Ca — the shape RCSB writes for haem and other cofactors, which RDKit's valence model
  otherwise rejects. The repair is deliberately narrow: a counter-ion salt such as sodium
  acetate is **not** repaired and fails, because a salt has no single-molecule PDBQT.

### Charges and what they affect
The docking engine is AutoDock Vina (`--scoring arg (=vina)`), and the Vina scoring function
has **no electrostatic term**: it reads atom types and distances and ignores the PDBQT charge
column entirely. Charges reach a score only under `--scoring ad4`. What changes an affinity
is the **atom types and the torsion tree**, which is why `conversion_method` matters: the
`openbabel` fallback writes a usable file, and only Meeko assigns AutoDock types and a
torsion tree from a perceived molecule.

### Preparation version
`preparation_version` changes when the chemistry changes in a way that makes affinities from
different versions incomparable. The ligand pipeline is versioned **separately** from the
receptor's. **Absent means the result predates versioning**: a consumer must treat it as not
comparable with a versioned result rather than assume they match. The Comparison view warns
when the runs it is showing were not prepared alike, naming whether the receptor side, the
ligand side or both differ.

## Errors
| Code | Meaning | Consumer should |
|---|---|---|
| entry in `errors` | that ligand produced nothing; `error` names why and `tool` names which tool refused it | report the ligand as skipped, never substitute a default |
| `status: "partial"` | some ligand failed, or one took the fallback | keep the results, and label them as not comparable with a fully prepared run |
| `status: "failed"` | no ligand was produced | stop the workflow; there is nothing to dock |
| `tool: "request"` | the request itself was empty (`ligand_paths` or `pose_results`), and `error` names the input; the result is `failed` with this as its one entry | fix the request; zero work is not success |
| `rotatable_bonds: null` | the converter wrote no `TORSDOF` | show the count as unknown, never as 0 — a rigid ligand really reports 0 |
| `charges: "unknown"` | the caller supplied the PDBQT | report the provenance as the caller's, not this service's |

A result that reports success always names an existing, non-empty PDBQT that the docking
engine accepts. No field is a success-shaped default: what was *asked for* lives in
`preparation_params`, what was *done* in `conversion_method`, `charges`, `ph_applied`,
`ph_method` and `repairs`.

## Security
The tool reads the structure files it is given and writes under `output_dir`, both on the
shared output volume, which is mounted at a different path per container
(`common/path_utils` maps between them). It holds no credentials and makes no outbound
calls. The caller is authenticated by the envelope's shared secret ([mcp-envelope](mcp-envelope.md)).
`ligand_paths`, `output_dir` and each `pose_results[].output_path` are confined: Each path argument must be absolute and lie, with symbolic links followed and `..` collapsed, in one work folder (a first-level folder under the service's path roots: `/app/orchestrator_output`, `/app/demo_output`, `/app/cache/validation`, or `MCP_PATH_ROOTS`), the same one for every path of the call; otherwise the call is answered -32602 naming the argument before the Tool runs, and nothing is written ([security](../security.md), "Path confinement"). A
ligand's file name is its id percent-encoded outside `[A-Za-z0-9._-]`.

## Compatibility policy
- Additive change (new optional field, new operation): minor version; consumers keep working.
- Removal, rename or changed meaning: major version, with a deprecation window agreed with
- A tightening (a request refused that used to be accepted, no documented client affected): minor version, described in its changelog row ([ADR 0004](../adr/0004-contract-tightening-as-a-minor-version.md)).
  every consumer.
- Adding a value to the `status` enum is a minor version, and consumers must tolerate an
  unknown one rather than fail: `partial` was added this way.
- `charges`, `ph_applied`, `ph_method` and `preparation_version` are **required** result
  fields.
- Consumers pin a version (`tests/fixtures/contracts/ligand-preparer/PINNED_VERSION`, beside
  their pinned copies of the examples) and `tools/check_contracts.py` validates those copies
  against the pinned schema in CI; the producer's examples come from real runs of the
  pipeline — see `tests/golden/3/REGENERATE.md` for the command.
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
| 1.3.0 | 2026-12-25 | A record RDKit cannot read is reported as one `errors` entry naming the file and the record's position, and `molecule_index` is now the record's position in the file, so the records after an unreadable one keep their ids (they shifted up before, and the lost record was reported nowhere). A pose format the service cannot write (`pdbqt`, an unknown name) is reported instead of being replaced by all three writable formats. An empty request (`ligand_paths: []`, `pose_results: []`) is `failed` carrying one `tool: "request"` entry naming the input, the same rule in every service (no documented client is affected: the orchestrator skips a Step with no input, and an empty `prepare_ligands` was already `failed` with that entry; the Results and Comparison views, the pose viewer and the saved-bundle writer read neither `molecule_index` nor `molecule_count`; the redocking tier prepares one record from a one-record SDF and asks for `formats: ["sdf"]`, which this service writes) | — |
| 1.2.0 | 2026-12-17 | `prepare_ligands.output_dir` is required (its relative default could only be refused); both Tools' paths are confined to one work folder (-32602 otherwise); a ligand id is percent-encoded outside `[A-Za-z0-9._-]` in file names | — |
| 1.1.0 | 2026-12-14 | Additive: the schema gains `convert_docked_poses` (result and arguments) and both Tools' arguments; `note` and the multi-molecule fields are declared; `tools/list` declares each result's fields in its `returns` map | — |
| 1.0.0 | 2026-12-02 | Initial version. Adds `charges`, `ph_applied`, `ph_method`, `repairs`, `preparation_version`, `warnings`, `fallback_reason` and `tool_versions`; `rotatable_bonds` may be `null`; `conversion_method` is one of `meeko`, `openbabel`, `provided`; `status` gains `partial`; error entries gain `tool` | — |

## One real example
`prepare_ligands` on today's RCSB `HEM_ideal.sdf` at the default pH 7.4
(`contracts/ligand-preparer/examples/prepare_ligands.hem.json`, abridged) — a metal-coordinated
cofactor, so it exercises `repairs` as well:

```json
{
  "status": "ok",
  "preparation_version": 2,
  "successful": 1,
  "failed": 0,
  "total": 1,
  "total_ligands": 1,
  "prepared_ligands": [
    {
      "id": "HEM_ideal",
      "pdbqt_path": "/app/prepared/HEM_ideal.pdbqt",
      "rotatable_bonds": 8,
      "conversion_method": "meeko",
      "charges": "gasteiger",
      "ph_applied": true,
      "ph_method": "dimorphite-dl",
      "preparation_version": 2,
      "repairs": ["metal_ligated_charge"],
      "warnings": [],
      "tool_versions": {
        "rdkit": "2026.09.1",
        "meeko": "0.8.0",
        "dimorphite-dl": "2.1.0"
      }
    }
  ],
  "errors": []
}
```

A batch that lost a ligand is in `prepare_ligands.partial.json`: the same prepared haem beside
an `errors` entry naming `rdkit` and the reason, with a batch `status` of `partial`. The
all-failed shape is in `prepare_ligands.failed.json`: an empty `prepared_ligands`, the error
entry, and `status: "failed"`.
