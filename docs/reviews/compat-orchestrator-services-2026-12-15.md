# Review X1 — compatibility — full (2026-12-15)

**Covers:** all seven interchange contracts, both sides · **Target:** `30a66c0..1dcdffd`, R5's range
(X1 is carried by R5 and has no work item or start tag of its own)
**Passes run:** contract tier against the real services and against the fake · a real Workflow's Job
folder read back through every container's own mount · unknown-key tolerance · the authentication
requirement across the services, the port's adapter, compose, `.env.example`, the installer and
`docs/API.md`

**Standing rules:** a disagreement is fixed on the producing side or scheduled; the contract is
never quietly relaxed. Findings are reported exactly as found, and a clean pass as clean.

## Summary
Both sides agree. Every producer sends what its contract promises, every consumer accepts it, and
one real Job folder reads identically in all three mounts. Three disagreements were found, all
between the contract **documents** and the code rather than between the two sides of the wire, and
all are fixed: the two `run_docking` examples that failed their own schema (R5-7), the job folder's
mount paths attributed to the wrong containers (R5-14) and the saved bundle credited to code
readers it does not have (R5-14).

## Per contract

| Contract | Producer → schema | Consumer ← examples | Checked how |
|---|---|---|---|
| rcsb-downloader | ok | ok | Real reply from a throwaway stack (`tests/contract/14/test_14_producers_live.py`), and the real handler with its HTTP stubbed on the host; a `partial` download (`00Z`, which RCSB lacks) validates too |
| ligand-preparer | ok | ok | The same, including `convert_docked_poses`; the orchestrator's Step reader and the Results view run on the examples |
| protein-preparer | ok | ok | The same |
| moldina-runner | ok | ok | The same, plus the `co_dock` fields the 12b work added; the page's and API.md's examples now validate (was R5-7) |
| mcp-envelope | ok | ok | `tools/list` from the stack's four services declares the same `returns` as each schema; the error table checked rule by rule against `common/mcp_base.py`, including the rule R5-9 added |
| job-folder | ok | ok | The real Workflow below: every JSON file named by a definition and valid against it |
| saved-bundle | ok | n/a | A bundle saved from the real Job validates (`metadata`, `docking_box`); no code reads a bundle back, which the page and now `architecture.md` both say |

## The real Workflow, read from every mount
One 6LU7 Workflow with two ligands (ATP and MK1), run in the CLI's own container
(`script-runner`) against a throwaway stack's services (`dockingtest-780adab7`, removed
afterwards), then read back by the front ends' own readers in three containers:

| Reader | Mount | Result |
|---|---|---|
| CLI (`script-runner`) | `/workspace/orchestrator_output` | Job listed, status `completed`, five Steps, 14 and 15 pose records, every download path present in all three formats, affinities ATP −5.3 and MK1 −4.7 |
| GUI (`ui`) | `/workspace/orchestrator_output` | identical |
| A Tool service's mount (`chem-runner`) | `/app/orchestrator_output` | identical |

Every one of the 28 service-written paths in `workflow_results.json` resolves through
`common/path_utils.from_container_path` to a file that exists, in each of the three containers. The
R0 mount-mismatch class cannot recur silently: a path that did not resolve would show up as a
missing file in this check.

The readers exercised: `read_results`, `ui.job_history.list_completed_and_failed_jobs`,
`ui.core.sessions.list_sessions` and `load_workflow_results`,
`ui.core.results_view.read_results_data`, `pose_records`, `pose_download_paths`,
`other_download_files`, `read_docking_progress`, and `job_comparator.load_job_affinities`.

## Unknown keys
Tolerated in both directions, asserted per file by `tests/contract/14/test_14_unknown_keys.py` (each
JSON file of both file contracts, read with an unknown top-level key added, gives every reader named
for it exactly the answer it gives without the key) and by the consumer checks in
`tests/contract/14/test_14_consumers.py` for the Tool results.

## The authentication requirement
Consistent everywhere it has to be:

| Surface | State |
|---|---|
| The four services | `common/mcp_base` requires `Authorization: Bearer <secret>` on `/mcp`, compared with `hmac.compare_digest`; `/health` open |
| The port's adapter | `common/mcp_client.HttpToolServices` sends it on every call; the secret is kept out of the repr |
| compose | `MCP_SHARED_SECRET=${MCP_SHARED_SECRET:?…}` on all seven services and runners, so the stack does not start without it |
| `.env.example` | present, empty, with the length rule and how to generate one |
| The installer | `ensure_env_secret` writes 32 random bytes when `.env` has none, now into a file readable by its owner only (R5-13) |
| `docs/API.md` and `mcp-envelope.md` | the same header, rule order and error table, asserted by Stage 14's A22/A23 |
| The documentation's setup paths | fixed in this review (R5-2): every quick start writes a secret before `up -d`, and the by-hand runs say to export it |

## Later stages that will need their own compatibility review
A breaking contract change — a new required field, a removed key, a changed filename or a change to
the authentication requirement — needs its own `/compat-review`. The one already on the horizon is
**Stage 21's log format**. Nothing in Stages 15 to 20 is planned to break a contract; Stage 15's
step-table Workflow runner keeps `workflow_results.json` as it is, and Stage 17's path confinement
narrows what a Tool accepts, which is a minor change for its contract (an argument that was already
refused in practice) but will need the contracts' Security sections re-read when it lands.

## Findings
None of its own. The three document-versus-code disagreements X1 found are reported and triaged as
R5-7 and R5-14 in [R5-2026-12-15.md](R5-2026-12-15.md), and all three are fixed.
