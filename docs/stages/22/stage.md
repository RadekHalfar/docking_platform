# Stage 22 — D8: `StructureSource` port for RCSB

Status: IN PROGRESS
Batch: 20 21 22 → review R8
Design approved 2026-12-18 (`/approve-stage 20 21 22`; no owner notes: each fork in "Forks (owner, at approval)" as recommended: 1 Stage 4 amended and re-frozen 2026-12-18 (`a2efdd7`, `cb82b5f`); 2 R0-79 stays in Future Work)

Kind: **structural** · Module: M1 · Closes: R0-45
(`.scratch/r0-baseline/issues/02-stage-a-chemistry-output-integrity.md`); answers R0-79's trigger if
the names come cheap

## Goal
Give RCSB (A4 true external) a port with a fake, so search, download and cache behaviour can be
tested offline instead of by patching `requests` inside the module.

## Scope
- In: a `StructureSource` port (search, fetch structure, fetch component), one real adapter over
  the RCSB APIs, an in-memory fake with recorded fixtures, typed errors, and a contract suite both
  pass; `rcsb_downloader` using the port; its tests stopping patching `requests`.
- Carried in from R3 (R3-25, owner 2026-12-06): the component-ID shape check
  (`_is_probable_chem_comp_id`, copied in `nlp_orchestrator.py` and `rcsb_downloader`) moves
  behind the port and is imported by both.
- Out: changing download or cache behaviour (Stage 4 did that); fetching proper component names
  (Future Work R0-79, unless the port makes it a one-liner).

## Exit criteria
- The contract suite passes for the fake and, in the live tier, for the real adapter.
- No test patches `requests` inside `rcsb_downloader` (asserted by a grep test).
- Search, download and cache paths are testable offline; errors are typed, not raw
  `requests` exceptions.
- Characterisation tests of the service's tool replies stay green, including Stage 14's contract
  examples.
- `docs/architecture.md`'s port table lists `StructureSource` with its category, adapters, fake
  and suite.

## Real-data example
`search_ligands("urea")` and `download_structures(["6LU7"])` through the real adapter against RCSB
return what they do today; the same calls through the fake return the recorded fixtures with no
network access (asserted by blocking sockets in the test).

## Design
Batch contract only (P-2.4): the detailed design (slices, seams, files, risks) is written when the
stage starts, against the code as it then is. Researched 2026-12-18 against `0be30e4`.

### What the code does today
- `RCSBDownloader(cache_dir=None, *, http=None)` (`services/rcsb_downloader/__init__.py`)
  already has a `requests`-shaped `http` seam. `_web` returns it, or the `requests` module.
- It makes three kinds of call:
  - **Search:** `POST` to the search API (`RCSB_SEARCH_URL`, default
    `https://search.rcsb.org/rcsbsearch/v2/query`). It tries `contains_words`, then
    `contains_phrase`, on `chem_comp.name`. A 204 or an empty body means no hits. It reads
    `result_set[].identifier` and `score`, and caches results in memory by query.
  - **Structure:** `GET https://files.rcsb.org/download/<ID>.<pdb|cif>`.
  - **Component:** `GET https://files.rcsb.org/ligands/view/<ID>_ideal.<sdf|mol>`.
- How failures surface:
  - The two GETs go through `_fetch`, where a 404 becomes `LigandNotFound` and any other
    `RequestException` becomes `MCPToolError`. The body is checked by `validate_structure_body`,
    which raises `InvalidStructureBody`.
  - `download_structures` catches `(requests.RequestException, RuntimeError, ValueError)` per
    ligand.
- The disk cache (`cache_dir/<file>`, kept when the body still validates) and the replies stay in
  the downloader. The port is only the network side.
- The component-ID shape check has two copies:
  - `RCSBDownloader._is_probable_chem_comp_id` allows 1–5 characters;
  - `nlp_orchestrator._is_probable_chem_comp_id` allows 1–4, and the frozen Stage 8 check
    `test_stage8_ligand_and_box.py:64,71` requires the CLI to refuse `HEME5`.
  - `.scratch/stage17-findings/issues/01` (the CLI takes four characters only) is open.
- Existing ports to copy:
  - Stage 13's `ToolServices`: a Protocol in `common/tool_port.py`, typed errors under
    `ToolCallError`, the fake in `common/tool_fake.py`, the suite in `tests/contract/13/` with a
    wire stand-in.
  - Stage 11's LLM port: its live suite is marked `integration`.

### Public interface (used by the acceptance checks)
- A new module `services/rcsb_downloader/structure_source.py`.
  - `StructureSource`, a `Protocol` with three methods:
    - `search_components(query: str) -> list[SearchHit]` (`SearchHit`: `component_id: str`,
      `score: float`); an empty list means no hits;
    - `fetch_structure(pdb_id: str, fmt: str) -> bytes` (`fmt` in `pdb`, `cif`);
    - `fetch_component(component_id: str, fmt: str) -> bytes` (`fmt` in `sdf`, `mol`).
  - Typed errors under `StructureSourceError(RuntimeError)`:
    - `NotFound(StructureSourceError)` (a 404);
    - `SourceUnavailable(StructureSourceError)` (connection, timeout, 5xx, TLS);
    - `BadResponse(StructureSourceError)` (a reply that cannot be read).
    - Each carries the URL. No `requests` exception leaves an adapter.
  - `RcsbStructureSource(http=None, *, search_url=None, timeout=30)`, the real adapter: today's
    URLs, payloads and search fallback order, unchanged.
  - `is_probable_component_id(value: Optional[str], *, max_length: int = 5) -> bool`, the one
    shape check:
    - the downloader uses the default;
    - the CLI's `_is_probable_chem_comp_id` becomes a one-line call with `max_length=4`, keeping
      the frozen Stage 8 rule and the CLI name that Stage 10 allows.
- A new module `services/rcsb_downloader/structure_source_fake.py`:
  `FakeStructureSource(structures: Mapping, components: Mapping, searches: Mapping, *, fail:
  Mapping[str, StructureSourceError] = {})`, fed from recorded fixtures
  (the recorded fixtures below).
- `RCSBDownloader(cache_dir=None, *, source: Optional[StructureSource] = None, http=None)`:
  - `source` is the new seam;
  - `http` is kept for one release and wraps a `RcsbStructureSource(http)`;
  - `LigandNotFound`, `InvalidStructureBody`, `MCPToolError` and every reply shape stay as today
    (Stage 14's examples).
  - The per-ligand `except` catches `StructureSourceError` in place of `requests.RequestException`.
- `RCSBDownloaderServer(..., downloader=...)` is unchanged.
- Recorded fixtures: `docs/stages/22/rcsb-fixtures/` (`6LU7.pdb`, `HEM_ideal.sdf`, the "urea" and "heme"
  search replies, fetched from RCSB 2026-12-18; kept byte for byte by `* -text`). They are frozen
  with the suite by `tests/contract/22/test_22_recorded_fixtures.py`, which pins each file's MD5.
- Harness needed (built in the first slice, before any code change, as `acceptance.md`
  specifies): `structure_source_fixtures()`, `fake_structure_source(structures, components,
  searches, *, fail)`, `structure_source_error(kind, url)` and `rcsb_downloader_server(root,
  downloader)`. The `every_source` list lives in the contract module.

### Exit criteria (sharpened)
1. The contract suite `tests/contract/22/` passes for `FakeStructureSource` and for
   `RcsbStructureSource` over recorded replies on the host tier, and with `-m integration` for
   `RcsbStructureSource` against RCSB. Each of the three methods is covered, along with a 404 and
   an unreachable host (in the live part, the search URL on a closed local port; the adapter gets
   no files-URL keyword). RCSB's answer for the `mol` component format (`.scratch/stage4-findings/
   issues/01`) is recorded in the close report, not pinned.
2. No test patches `requests` in `services.rcsb_downloader` or in `structure_source`. A grep test
   checks this over `tests/`, frozen folders included (fork 1).
3. With the fake, the downloader's search, download, cache-hit, cache-miss, 404-by-name fallback
   and failure paths run on the host tier with sockets blocked. No `requests` exception type is
   named outside the adapter.
4. The characterisation (`tests/characterization/22/`, recorded before the stage) of the service's
   tool replies for each Stage 14 example stays green, and so do the Stage 14 producer checks.
5. `docs/architecture.md`'s port table lists `StructureSource`: category true-external, adapter
   `RcsbStructureSource`, fake `FakeStructureSource`, suite `tests/contract/22/`. The "Port today:
   none" line is gone, and R5-17 is closed.
6. One shape check: `is_probable_component_id` is the only regex for component IDs, and the CLI
   and the downloader both import it (R3-25).

### Real-data example
- `search_ligands("urea")` and `download_structures(protein_id="6LU7", ...)` through the real
  adapter against RCSB return what they do today: the same candidates and the same file checksums.
- The same calls through the fake return the recorded fixtures, in a test with sockets blocked.

### Level check
No A0 trigger: a port for an existing true-external dependency, at the level ADR 0001 already
sets.

### Contract changes
None. The tool replies are unchanged, and the port is internal.

### Conflicts with frozen checks (owner decision, before or with approval)
- `tests/acceptance/4/stage4_support.py:451` (`fake_rcsb`) and
  `tests/characterization/4/char4_support.py:215` patch the whole `services.rcsb_downloader.requests`
  module. Once the adapter moves out, that patch no longer intercepts anything. The frozen Stage 4
  checks would then reach the network, which the host tier refuses. EC2 also names them.
- **Recommended:** `/amend-acceptance 4` with this approval, so both helpers inject a `requests`
  stand-in through `RCSBDownloader(http=...)`. This is the seam both already imitate. The tests'
  assertions stay as they are.
- The alternative: keep `requests` as an attribute of `services.rcsb_downloader` that the adapter
  reads at call time, and narrow EC2 to the unfrozen tests. This leaves a hidden coupling the port
  exists to remove.

### Forks (owner, at approval)
1. The Stage 4 conflict above: amend Stage 4 (recommended) or narrow EC2.
2. R0-79, proper component names in search results:
   - A second search call per hit, or the chem-comp core API, is not a one-liner.
   - Recommended: leave it in Future Work, as the stage text allows.

### Open defects and triggers
- Fold in:
  - R0-45, which the stage closes.
  - R3-25, the shape check behind the port.
  - R5-17, whose trigger is met by this stage.
  - R2-32: `_search_top_hit` repeats half of `resolve_ligand_name`. Its trigger, the next change
    to name resolution, fires, because resolution moves onto the port. Small, so fold it in.
- Leave:
  - `.scratch/stage17-findings/issues/01` (the CLI's four characters). It is a frozen Stage 8
    rule, and `max_length` makes the change a one-word edit when the owner amends Stage 8.
  - `.scratch/stage4-findings/issues/01`: the `mol` component format always 404s. This is RCSB's
    URL, and the adapter keeps today's behaviour, so the live suite records it.
  - R5-8 (name resolution off in the Workflow) and R6-D9 (the `./data` defaults: no signature
    change to `download_structures`).

## Detailed design (2026-12-18, against `1fa3e3f`)
Drift since the design commit: `nlp_orchestrator.py` changed in Stage 20 (now 1743 lines, so the
Stage 10 cap of 1760 has more room); the downloader, its server and its tests are unchanged.
Stage 4's helpers already inject through `RCSBDownloader(http=...)` (amended before approval).

### Build order
1. **Harness, then the characterisation on unchanged code.** `tests/harness/__init__.py`:
   `rcsb_downloader_server` (the real server on a given downloader); `tests/characterization/22`
   green before any product change. Depends on: nothing.
2. **The port and its fake.** `services/rcsb_downloader/structure_source.py`: `SearchHit`,
   `StructureSource` (Protocol), `StructureSourceError` and its three kinds (each with `url`),
   `RcsbStructureSource` (today's URLs, payloads, fallback order and timeout; `requests` errors
   mapped: 404 → `NotFound`; 5xx, connection, timeout, TLS → `SourceUnavailable`; another HTTP
   status, or a body that is not JSON → `BadResponse`), `is_probable_component_id`.
   `structure_source_fake.py`: `FakeStructureSource(structures, components, searches, *, fail)`,
   keyed as the harness's plain shapes (`"6LU7.pdb"`, `"HEM.sdf"`, the query text). The harness
   functions `structure_source_fixtures`, `fake_structure_source` and `structure_source_error` are
   plain calls into these. Unit tests: `tests/test_structure_source.py`. Contract suite
   `tests/contract/22` green. Depends on: 1.
3. **The downloader on the port.** `RCSBDownloader(cache_dir=None, *, source=None, http=None)`:
   `source` wins, `http` wraps `RcsbStructureSource(http)`, neither means
   `RcsbStructureSource()`. `search_ligands`, `_fetch` and the per-ligand loop catch
   `StructureSourceError`; texts and reply shapes stay. One top-hit helper serves
   `resolve_ligand_name` and the 404 fallback (R2-32). `requests` leaves the package's other
   modules. `tests/test_rcsb_downloader.py` and `tests/test_integration.py` stop patching
   `requests` and use `http=` or the fake. Depends on: 2.
4. **The CLI's check.** `nlp_orchestrator._is_probable_chem_comp_id` becomes a one-line call of
   `is_probable_component_id(value, max_length=4)`, imported at module level. Depends on: 2.
5. **Docs.** `docs/architecture.md` (the port row; RCSB's dependency row), `docs/plan.md` (R5-17
   row removed; R0-45, R3-25, R2-32 closed), GLOSSARY if a term is new, the R0-45 and R3-25 issue
   files. Depends on: 3, 4.

### Seams
- `RcsbStructureSource(http=...)`: a `requests`-shaped client (`get`, `post`), the wire seam.
- `RCSBDownloader(source=...)`: the port seam every downloader test uses.

### Risks
1. Error texts: today's `Failed to download <what>: <requests text>` comes from the `requests`
   exception. The typed error's message keeps that text (`str(original)`, and for a search the
   reply body), so the replies stay the same where a test or example shows them.
2. `RCSB_SEARCH_URL` was read at class definition; the adapter reads it at construction, which
   gives the same value unless a test changes the environment (acceptance "Not covered").
3. The CLI's line cap (Stage 10, 1760): the CLI's function body shrinks to one line and gains one
   import line.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/22/`
- Characterisation: needed — `tests/characterization/22/` over the service's tool replies
- Port contract suite: needed — `tests/contract/22/` (`StructureSource`: fake plus live adapter)
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
