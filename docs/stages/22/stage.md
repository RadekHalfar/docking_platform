# Stage 22 — D8: `StructureSource` port for RCSB

Status: DONE (2026-12-22)
Accepted 2026-12-22 (with review R8)
Batch: 20 21 22 → review R8
Design approved 2026-12-18 (`/approve-stage 20 21 22`; no owner notes: each fork in "Forks (owner, at approval)" as recommended: 1 Stage 4 amended and re-frozen 2026-12-18 (`a2efdd7`, `cb82b5f`); 2 R0-79 stays in Future Work)
Acceptance amended 2026-12-24: the CLI's four-character component-id row becomes a five-character one and adds an AST scan showing that no product module asks the shared check for a cap below 5, `nlp_orchestrator.py:351` being today's only offender (R10-17, Stage 23 EC6); `max_length` stays pinned as the port's option. **Removed:** the assertion on the CLI's private `_is_probable_chem_comp_id`, since Stage 23 EC3 forbids a component-id function in the CLI, so no row may require it to exist. Nothing loosened (owner, `/amend-acceptance 6b 7 8 9 10 11 12 12b 17 22`). Status stays DONE.
Acceptance re-frozen 2026-12-24 (`/approve-stage 6b 7 8 9 10 11 12 12b 17 22`)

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

## Close report (2026-12-22)

**Delivered:** RCSB now sits behind a port. `StructureSource` (`services/rcsb_downloader/structure_source.py`)
has three methods (`search_components`, `fetch_structure`, `fetch_component`) and typed errors
under `StructureSourceError` (`NotFound`, `SourceUnavailable`, `BadResponse`), each carrying its URL.
- `RcsbStructureSource` is the one module of the package that imports `requests`. It keeps today's
  URLs, payloads, search fallback and timeout.
- `FakeStructureSource` answers from plain maps. The contract suite `tests/contract/22/` checks both.
- `RCSBDownloader(cache_dir, *, source=None, http=None)` reaches RCSB only through its source. The
  body checks, the cache and the replies stay in the downloader. `http=` is kept for one release.
- `is_probable_component_id` is the one component-ID check: five characters for the downloader,
  four for the CLI.
- No test patches `requests` inside the downloader any more.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `1 failed, 8145 passed, 168 skipped, 244 deselected in 2045.40s` at `1ea0035`.
- The one failure was Stage 19b's comment rule: a harness comment named a stage. It was fixed in
  `c7a0a10` (a comment only).
- At `7da104a`: Stage 19b's comment checks plus Stage 22's spec tests → `132 passed`, and
  `tests/test_structure_source.py` → `30 passed`.
- Spec tests: `tests/acceptance/22` + `tests/characterization/22` + `tests/contract/22` → `125 passed`
  (host, sockets blocked).
- Live tier: `tests/acceptance/22/test_stage22_live.py tests/contract/22 -m integration` → `11 passed`
  (RCSB, about a dozen requests).
- Stage 4's acceptance and characterisation, `tests/contract/14`, the CLI suites (Stages 8, 10, 11
  and `tests/test_nlp_orchestrator.py`) and `tests/test_integration.py` → green (`1029 passed`
  beside the three docs checks, which turned green once the docs were edited).
- `pre-commit run --all-files`: all Passed · `lint-imports` (container): 8 kept, 0 broken ·
  `tools/check_contracts.py`: all valid · ratchet: `ruff_baseline=106 importlinter_ignores=0`.
Spec files unchanged since approval (`git diff stage-22-start..HEAD -- tests/acceptance/22
tests/characterization/22 tests/contract/22 docs/stages/22/acceptance.md docs/stages/22/rcsb-fixtures` is empty).
**Rewires:** none. · **Harness:** `tests/harness/__init__.py` +51: `rcsb_downloader_server`,
`structure_source_fixtures`, `fake_structure_source` and `structure_source_error`, all plain
calls. No `harness-ok` lines were added.
**Build mode:** in this session · main-session compactions: not measured.
**Mutation testing:** `tools/mutate.sh --tag r7 services/rcsb_downloader/structure_source.py services/rcsb_downloader/structure_source_fake.py services/rcsb_downloader/__init__.py`.
- Score: 698 killed, 74 survived (of 772, 90.4%). The first run gave 662 and 110. mutmut runs the
  unit tier only, so the acceptance and contract suites' kills do not count here.
- Not covered: none.
- Triage of the changed functions:
  - Killed by new tests (`e3e3cbf`, `7da104a`): the port's error kinds, messages and URLs; the
    500 boundary; the missing score; the environment's search URL; a 204 with a body; the
    downloader's use of its `source`; the missing-protein and unusable-body messages.
  - Equivalent:
    - `is_probable_component_id` 7: `0 <= len`, but an empty token fails the regex anyway.
    - `_typed` 11: `getattr` without a default, but every `requests` exception has `.response`.
    - `search_components` 1: the first `failure` value is always overwritten before the raise.
    - `_top_hit` 3, 5, 6: the row count does not change the top hit, because the cache holds the
      full list.
    - `download_protein` 2 and `download_ligand` 2: an upper-case default format that is
      lower-cased.
  - Log text: `_search_top_hit` 2, `download_protein` 39 and 64, `download_ligand` 36 and 63.
  - Unchanged lines in changed functions: `search_ligands` 1, 6, 8, 9 (the cache key);
    `download_protein` 34; `download_ligand` 1, 14, 15.
- Elsewhere (`download_structures`' unchanged body, the body validator, the atomic write): 52,
  counts only.

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| RCSB's `mol` component format always 404s: `HEM_ideal.mol` → `404 1200` (A2b, 2026-12-22) | RCSB's URL, kept by the adapter | The manual probe | As the issue says: drop `mol` or fetch it another way, in the next change to ligand formats | `.scratch/stage4-findings/issues/01` (unchanged) |
| `http=` on `RCSBDownloader` is kept for one release | `services/rcsb_downloader/__init__.py` | Design | Remove it once `tests/service_stubs.RcsbHttp` and the characterisation build their downloader with `source=` (a rewire of the characterisation then) | Future Work, at R8 |
| R2-32's other half: the per-ligand loop carries an error across three branches | `download_structures` | Close sweep | As the row says | Plan row (narrowed) |

Fixed: R0-45 (the issue file has a comment, and it closes at acceptance), R5-17 (row removed),
R3-25's shape-check half, and R2-32's top-hit half.

**3. Docs updated:**
- `docs/architecture.md`: the `StructureSource` port row, and RCSB's dependency row names the port.
- `docs/plan.md`: R5-17 removed; R2-32 and R0-79 narrowed or re-triggered.
- `.scratch/r0-baseline/issues/02`: a comment.
- Stale names swept: no `_is_probable_chem_comp_id` (downloader), `_search_top_hit` docstring or
  "tests mock `requests`" left in the docs. `RCSB_SEARCH_URL` is still described correctly (read
  when the service builds its source).
- GLOSSARY: no new domain term. The port's names are code names, listed in the architecture page.

**4. Acceptance run sheet:**

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| A2 | The same checks pass against RCSB (about ten requests); the unreachable check posts to `http://127.0.0.1:9/…` and gets `SourceUnavailable`; the two unreachable-fetch checks run on the scripted implementations only | `tests/contract/22 -m integration`: the `rcsb-live` checks passed (9, together with A12's 2: `11 passed`) |
| A2b | The status and size printed go into the close report (`.scratch/stage4-findings/issues/01` reports a 404) | `404 1200` |
| A8 | Green (frozen Stage 14 checks over `harness.stubbed_tool_server`, whose RCSB stand-in goes through `http=`) | `tests/contract/14`: green (in the full suite and in the affected-set run) |
| A12 | Candidates for "urea" = the recorded ten IDs in order, top `URE` score 1.0; 6LU7's checksum = MD5 of the recording (`875bd3a3c92676dd30e700addf617789`) | `test_stage22_live.py -m integration`: 2 passed |

Executable acceptance tests: `python3 -m pytest tests/acceptance/22 tests/characterization/22 tests/contract/22 -p no:cacheprovider` → `125 passed` · acceptance files unchanged since approval: yes

**5. Real-data example:** `python3 -m pytest tests/acceptance/22/test_stage22_live.py tests/contract/22 -m integration -p no:cacheprovider`
→ `11 passed, 33 deselected in 8.93s`. Through the real adapter, `search_ligands("urea")` gives
today's ten candidates (top `URE`, 1.0), and `download_structures(protein_id="6LU7")` gives the
recorded file's checksum. The fake half (A11) passes in the host tier with the socket guard installed.

**6. Secrets scan:** gitleaks 8.18 `detect --log-opts="stage-22-start..HEAD"` → no leaks found; the
diff grep hits only plan text and words such as "keys".

**7. Commits in this stage:**
```
7da104a test(rcsb): pin the unreadable-search and missing-protein messages
e3e3cbf test(rcsb): pin the port's error kinds, messages and URLs, and the downloader's source
c7a0a10 test(harness): the recorded-RCSB comment names no stage
1ea0035 docs(22): StructureSource in the port tables; R5-17 closed, R2-32 and R0-79 narrowed
10f430c refactor(cli): the ligand-ID check is the shared one, four characters at most
c8cb190 refactor(rcsb): the downloader reaches RCSB only through its StructureSource
b27ea55 feat(rcsb): the StructureSource port, its RCSB adapter and an in-memory fake
d9aa534 test(harness): the real RCSB downloader server on a given downloader
d29a542 docs(22): detailed design
```
Status: DONE (2026-12-22), accepted with review R8

## Acceptance findings

## Delivered
Stage 22 gave RCSB the `StructureSource` port. It has a real adapter, an in-memory fake fed from
recorded replies, typed errors, and a contract suite that runs on the host tier and live. The
downloader reaches RCSB only through it, and the CLI and downloader share one component-ID
check. Nothing in the tool replies changed. For R8: `http=` is kept for one release, and the
`mol` format still 404s on RCSB's side.
