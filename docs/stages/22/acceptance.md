# Stage 22 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 22`, or as a rewire by the
builder (playbook rule P-1.10, commit footer `Rewire: 22`).

Written to the recommended forks: fork 1, Stage 4 amended so its two helpers inject through
`RCSBDownloader(http=...)` (A3 depends on it, see "Conflicts with frozen checks"); fork 2, R0-79
left in Future Work (no check asks for component names).

Amended 2026-12-24 (`/amend-acceptance 22`, for Stage 23's EC6 / R10-17: a component id is 1-5
characters in the CLI as everywhere else, GLOSSARY's **Structure source** rule): A10's CLI check
no longer pins a four-character cap. `test_the_cli_keeps_its_four_character_rule_through_the_shared_check`
is now `test_the_cli_takes_a_five_character_id_through_the_shared_check`: it keeps Stage 22's
promise - the CLI's answer comes from the shared check, not from a copy of its own - and asserts
the 1-5 rule instead, by requiring that no product module asks the check for a shorter cap.
`test_max_length_four_is_the_clis_rule` is now `test_a_caller_can_ask_the_shared_check_for_a_shorter_cap`,
with the same assertions: `max_length` stays the port's option, but no caller uses it. Nothing else
changed; the four-character cap was the one thing this amendment removes.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1: "The contract suite `tests/contract/22/` passes for `FakeStructureSource` and for `RcsbStructureSource` over recorded replies on the host tier … Each of the three methods is covered, along with a 404 and an unreachable host" | `tests/contract/22/test_22_structure_source_contract.py` (ids `fake`, `rcsb-recorded-wire`) | All pass with no socket: search "urea"/"heme" give the recorded hits exactly, a no-hit search is `[]`, `fetch_structure("6LU7","pdb")` and `fetch_component("HEM","sdf")` are the recorded bytes, `0000`/`UREA` are `NotFound` carrying a URL that names them, a cut-off source is `SourceUnavailable` on all three methods; every error is a `StructureSourceError(RuntimeError)` and no `requests` type |
| A2 | EC1: "… and with `-m integration` for `RcsbStructureSource` against RCSB … (in the live part, the search URL on a closed local port; the adapter gets no files-URL keyword)" | `python3 -m pytest tests/contract/22 -m integration -p no:cacheprovider` (id `rcsb-live`) | The same checks pass against RCSB (about ten requests); the unreachable check posts to `http://127.0.0.1:9/…` and gets `SourceUnavailable`; the two unreachable-fetch checks run on the scripted implementations only |
| A2b | EC1: "RCSB's answer for the `mol` component format … is recorded in the close report, not pinned" | Manual, at close: `python3 -c "import requests; r = requests.get('https://files.rcsb.org/ligands/view/HEM_ideal.mol', timeout=30); print(r.status_code, len(r.content))"` | The status and size printed go into the close report (`.scratch/stage4-findings/issues/01` reports a 404) |
| A3 | EC2: "No test patches `requests` in `services.rcsb_downloader` or in `structure_source`. A grep test checks this over `tests/`, frozen folders included (fork 1)" | `tests/acceptance/22/test_stage22_rules.py::test_no_test_patches_requests_inside_the_downloader_or_the_adapter` | No call in any `tests/**/*.py` takes a `services.rcsb_downloader[.structure_source].requests…` target, and no `setattr`/`patch.object(<module>, "requests", …)` in a file naming the downloader. Fails today on `tests/acceptance/4/stage4_support.py:451`, `tests/characterization/4/char4_support.py:215`, `tests/test_integration.py:62` and 26 lines of `tests/test_rcsb_downloader.py`. **Depends on fork 1** (the Stage 4 amendment) |
| A4 | EC3: "With the fake, the downloader's search, download, cache-hit, cache-miss, 404-by-name fallback and failure paths run on the host tier with sockets blocked" | `tests/acceptance/22/test_stage22_downloader_offline.py` | Each path runs on `RCSBDownloader(cache_dir, source=<fake>)`: search gives today's candidate dicts; a cached file is served by a second downloader whose source knows nothing (`cached: True`); a miss fills the cache; a truncated cache entry is fetched again and replaced; "urea" → `UREA` not found → search → `URE` with `via: "search_after_not_found"`; up-front resolution is `via: "search"`; `SourceUnavailable`/`BadResponse` become a `failed_ligands` entry (`"Failed to download ligand HEM…"`) without stopping the next ligand, a protein failure is today's `MCPToolError("Failed to download <ID>…")` (a missing entry too, not `LigandNotFound`), a search failure is `MCPToolError("Failed to search ligands for 'urea'…")` |
| A5 | EC3: "errors are typed, not raw `requests` exceptions"; the design: "today's URLs, payloads and search fallback order, unchanged" | `tests/acceptance/22/test_stage22_adapter.py` | Over a scripted `requests`-shaped client: GETs go to `https://files.rcsb.org/download/<ID>.<pdb\|cif>` and `https://files.rcsb.org/ligands/view/<ID>_ideal.<sdf\|mol>` with `timeout=30` (or the one given); search POSTs today's `contains_words` payload, then `contains_phrase` after a 400, a 503 or a connection error; 204 / empty / blank body is `[]`; 404 → `NotFound`, 5xx, connection refused, timeout and TLS → `SourceUnavailable`, two unreadable search bodies → `BadResponse`; each carries `.url` equal to the URL called and is no `requests.RequestException` |
| A6 | EC3: "No `requests` exception type is named outside the adapter" | `test_stage22_rules.py::test_the_adapter_is_the_only_module_of_the_downloader_that_knows_requests` | No module of `services/rcsb_downloader/` but `structure_source.py` imports `requests` or names `RequestException`, `HTTPError`, `Timeout`, `SSLError`, `JSONDecodeError`, `InvalidJSONError`; `structure_source_fake.py` exists |
| A7 | EC4: "The characterisation (`tests/characterization/22/`, recorded before the stage) of the service's tool replies for each Stage 14 example stays green" | `tests/characterization/22/test_22_rcsb_replies_unchanged.py` | Through the real server and handlers (Flask test client) on `RCSBDownloader(http=RcsbWorld())`: `search_ligands.ok`/`.none` and `download_structures.failed` are equal to the example files; `.ok`/`.partial` are equal to the example with paths moved to the run's folder and checksums = MD5 of the served bodies; metadata files equal the reply; the requests sent (method, URL, payload) are today's, in order, including the `contains_phrase` fallback and the 404-by-name fallback. All seven passed against `0be30e4` on 2026-12-18 (run with a stand-in for the missing harness function) |
| A8 | EC4: "… and so do the Stage 14 producer checks" | Manual: `python3 -m pytest tests/contract/14 -p no:cacheprovider` | Green (frozen Stage 14 checks over `harness.stubbed_tool_server`, whose RCSB stand-in goes through `http=`) |
| A9 | EC5: port table lists `StructureSource` (true-external, `RcsbStructureSource`, `FakeStructureSource`, `tests/contract/22/`); "Port today: none" gone; R5-17 closed | `test_stage22_rules.py::test_the_port_table_lists_structure_source`, `::test_rcsb_no_longer_has_port_today_none`, `::test_r5_17_is_no_longer_future_work` | One `StructureSource` row with those four cells in `docs/architecture.md` "## Ports"; RCSB's row in "## External dependencies" names `StructureSource` and does not start with "none"; no `R5-17` row in `docs/plan.md` "# Future Work" |
| A10 | EC6: "`is_probable_component_id` is the only regex for component IDs, and the CLI and the downloader both import it (R3-25)", at the 1-5 cap Stage 23's EC6 settles (R10-17) | `test_stage22_rules.py::test_is_probable_component_id_allows_one_to_five_ascii_letters_or_digits`, `::test_a_caller_can_ask_the_shared_check_for_a_shorter_cap`, `::test_the_cli_takes_a_five_character_id_through_the_shared_check`, `::test_the_cli_and_the_downloader_both_import_the_one_check`, `::test_the_component_id_regex_lives_only_in_structure_source`; `test_stage22_downloader_offline.py::test_the_downloader_accepts_five_character_component_ids`, `::test_the_downloader_refuses_an_id_that_is_not_component_shaped` | Rule everywhere = 1-5 ASCII letters/digits, surrounding space allowed, `None`/blank false; the option `max_length=4` still narrows it, and no product module asks for it (no `is_probable_component_id(…, max_length=<not 5>)` call in `common`, `services`, `ui`, `ui_nice`, `installer`, `tools` or a root module — today `nlp_orchestrator.py:351`); the CLI's module global `is_probable_component_id` is the shared function and answers `HEME5`/`A1I98` true, `adenosine triphosphate` false; `nlp_orchestrator.py` and `services/rcsb_downloader/__init__.py` each `from …structure_source import is_probable_component_id`; no product `.py` outside `structure_source.py` holds an `[A-Za-z0-9]{1,N}`-style pattern; the downloader takes `A1II9` and refuses `ABCDEF`, `HEM!`, `""`, `../HEM` |
| A11 | Real-data example, fake half: "The same calls through the fake return the recorded fixtures, in a test with sockets blocked" | `test_stage22_downloader_offline.py::test_the_real_data_example_through_the_fake_returns_the_recorded_replies_with_sockets_blocked` | The suite's socket guard is installed (`socket.socket.connect` comes from `tests.suite_plugin`); `search_ligands("urea")` = the recorded hits as candidates; `download_structures(protein_id="6LU7")` writes the recorded bytes, checksum = their MD5, source `https://files.rcsb.org/download/6LU7.pdb`, status `ok` |
| A12 | Real-data example, live half: "through the real adapter against RCSB return what they do today: the same candidates and the same file checksums" | `python3 -m pytest tests/acceptance/22/test_stage22_live.py -m integration -p no:cacheprovider` | Candidates for "urea" = the recorded ten IDs in order, top `URE` score 1.0; 6LU7's checksum = MD5 of the recording (`875bd3a3c92676dd30e700addf617789`) |
| A13 | Q4 Portability: a new source is a new adapter plus a passing contract suite | `tests/contract/22/` takes extra implementations from `tests/contract/implementations.py` (`STRUCTURE_SOURCE_IMPLEMENTATIONS`, builder's file, not frozen) | A registered implementation runs every contract check with no amendment |
| A14 | Q6 Suite trustworthiness: the host tier opens no socket | Every host-tier check above, under `tests/suite_plugin.py`'s guard | The session reports no "socket connect" under "test-suite guards" |
| A15 | Q1 Scientific integrity: no tool reports success for a body its validator would reject (Stage 4's rule, kept behind the port) | `test_stage22_downloader_offline.py::test_a_truncated_body_from_the_source_is_refused_and_written_nowhere`, `::test_a_cached_file_that_fails_the_body_check_is_fetched_again_and_replaced` | `InvalidStructureBody`, nothing in `save_dir` or the cache; a bad cache entry is replaced |
| A16 | The recorded fixtures stay the 2026-12-18 recording (they sit outside the frozen folders) | `tests/contract/22/test_22_recorded_fixtures.py` | Each of the four files has its recorded MD5; `docs/stages/22/rcsb-fixtures/.gitattributes` is `* -text` |

## Real-data run (performed by the owner)
```
python3 -m pytest tests/acceptance/22/test_stage22_live.py tests/contract/22 -m integration -p no:cacheprovider
```
Expected: all pass (two live acceptance checks plus the `rcsb-live` contract checks; about a dozen
requests to RCSB's free public API, no LLM). A mismatch message naming `search_urea.json` or
`6LU7.pdb` means RCSB's data moved since 2026-12-18: re-record ("Recorded fixtures" below) and re-run before
believing it is the adapter.

Then, host tier, sockets blocked:
```
python3 -m pytest tests/acceptance/22 tests/characterization/22 tests/contract/22 -p no:cacheprovider
```
Expected: all pass, no "test-suite guards" section.

## Recorded fixtures
`docs/stages/22/rcsb-fixtures/`, fetched from RCSB on 2026-12-18 with plain `urllib`, one request each. The
folder's `.gitattributes` (`* -text`) keeps the bytes on a `core.autocrlf=true` checkout. The files
sit outside the frozen spec folders, so `tests/contract/22/test_22_recorded_fixtures.py` freezes
them: each must keep the MD5 below (and the folder its `* -text`), so a change needs
`/amend-acceptance 22`.

| File | Request | Reply |
|---|---|---|
| `6LU7.pdb` | `GET https://files.rcsb.org/download/6LU7.pdb` | 200, 239 112 bytes, MD5 `875bd3a3c92676dd30e700addf617789` |
| `HEM_ideal.sdf` | `GET https://files.rcsb.org/ligands/view/HEM_ideal.sdf` | 200, 5 347 bytes, MD5 `9cd61b39ed21d532d1cee9fb89dc29fe` (byte-identical to `tests/golden/3/HEM_ideal.sdf`) |
| `search_urea.json` | `POST https://search.rcsb.org/rcsbsearch/v2/query`, `contains_words` on `chem_comp.name`, value `urea`, `return_type` `mol_definition` | 200, 10 hits (total 405), top `URE` 1.0; MD5 `59561845a90c2b812b65db3531192781` |
| `search_heme.json` | the same, value `heme` | 200, 10 hits (total 14), seven tie at 1.0; MD5 `6df42342c2d23b0b949c19f728f541c2` |

Probed the same day, not stored: `GET …/download/0000.pdb` and `GET …/ligands/view/UREA_ideal.sdf`
→ 404 with an HTML page (~1.2 kB); the `contains_words` search for `zzqxnomoleculeiscalledthis`
→ 204, empty body.

To re-record (the live tier says when: RCSB remediated 6LU7, or new components changed the "urea"
hits): repeat the four requests once each, replace the files, and under `/amend-acceptance 22`
update `RECORDED_MD5` in `tests/contract/22/rcsb_wire.py` and this table.

## Negative and edge cases
- 404 on a structure → `NotFound` at the port, `MCPToolError("Failed to download <ID>: …")` at the downloader (not `LigandNotFound`) (A1, A4, A5)
- 404 on a component → `NotFound` → `LigandNotFound("Ligand <ID> not found on RCSB")`; with name resolution off the reply adds the hint (A4, A7)
- 5xx, connection refused, timeout, TLS error → `SourceUnavailable` (A5); unreadable search body twice → `BadResponse` (A5)
- 400 / 503 / connection error on `contains_words` → retried with `contains_phrase` (A5, A7)
- 204, empty and blank 200 bodies → no hits (A5, A1)
- A failed search inside the 404-by-name fallback → the original not-found failure, no exception (A4)
- A failed up-front search → the literal name is tried and refused as not component-shaped (A4)
- A truncated body from the source, a truncated cache entry (A15)
- Five-character component IDs (`A1II9`, `HEME5`) accepted by the downloader and by the CLI (A10)
- `None`, blank, non-ASCII, punctuation, path-like IDs refused (A10)

## Harness needed
Functions in `tests/harness/` these checks call that do not exist yet; the builder adds them in
the first slice, before any code change (the stage design, "Public interface"):
- `structure_source_fixtures() -> Dict[str, Any]`: the recorded fixtures as keyword arguments for `fake_structure_source`: `{"structures": {"6LU7.pdb": <bytes>}, "components": {"HEM.sdf": <bytes>}, "searches": {"urea": [(id, score), …], "heme": [(id, score), …]}}`, read from `docs/stages/22/rcsb-fixtures/` (search hits in RCSB's order, scores as floats).
- `fake_structure_source(structures: Mapping[str, bytes] = {}, components: Mapping[str, bytes] = {}, searches: Mapping[str, Sequence[Tuple[str, float]]] = {}, *, fail: Mapping[str, StructureSourceError] = {}) -> FakeStructureSource`: a `FakeStructureSource` in these plain shapes, mapped onto its own constructor: `structures` keyed `"<PDB_ID>.<fmt>"` and `components` keyed `"<COMPONENT_ID>.<fmt>"` (the ID as the source is asked, i.e. upper-case from the downloader); `searches` keyed by the query text as passed; `fail` keyed by a PDB ID, component ID or query text, the error raised by any call naming it. Anything absent: a fetch is `NotFound` (its `.url` naming the ID), a search is `[]`.
- `structure_source_error(kind: str, url: str) -> StructureSourceError`: an error of the port's type named *kind* (`"NotFound"`, `"SourceUnavailable"`, `"BadResponse"`) carrying `url` (so the checks do not pin the errors' constructors).
- `rcsb_downloader_server(root: Path, downloader: Any) -> RCSBDownloaderServer`: the real server on *downloader* (`RCSBDownloaderServer(..., downloader=...)`), Tools registered, cache under *root*, path roots `(root.parent,)` (so *root* is the calls' work folder), `TEST_SECRET`; no socket. The characterisation needs it today, so add it first, before changing the downloader, and run `tests/characterization/22` green on unchanged code.

The contract suite's implementation list (`every_source`) lives in the suite itself, with the
registry hook of `tests/contract/13/`, not in the harness.

## Interpretations pinned beyond the design's words
- "Each carries the URL" → an attribute `url: str` (A1, A5).
- `SearchHit` has attributes `component_id` and `score` and is built `SearchHit(component_id=…, score=…)`; scores are `float`.
- The adapter's `http` needs only `get(url, timeout=…)` and `post(url, json=…, timeout=…)`; the timeout is passed as a keyword.
- The fallback to `contains_phrase` happens on any failure of the first payload (4xx, 5xx, connection error, unreadable body), as today; the final error is the second attempt's kind.
- The downloader's error texts keep today's prefixes: `Failed to download <ID>`, `Failed to download ligand <ID>`, `Failed to search ligands for '<query>'`, `Ligand <ID> not found on RCSB` (from `_fetch`, `search_ligands`, `LigandNotFound`).
- With a fake source the downloader's `source_url`/`sources` stay today's RCSB URLs (the reply shapes are unchanged; the URL is the downloader's, not the source's).
- The CLI imports the shared check at module level (`cli.is_probable_component_id`).

## Conflicts with frozen checks
- **Stage 4: `tests/acceptance/4/stage4_support.py:451` (`fake_rcsb`) and `tests/characterization/4/char4_support.py:215`** patch `services.rcsb_downloader.requests` with `unittest.mock.patch`. A3 (EC2's grep test) names both, so it fails until they change; and once the adapter holds the HTTP calls the patch intercepts nothing, so the Stage 4 checks that use it (`test_stage4_rcsb_integrity.py`, `test_rcsb_downloader_unchanged.py`) would reach the network and redden the host tier. Owner decision at approval (fork 1). Recommended: `/amend-acceptance 4` so both helpers inject the same stand-in through `RCSBDownloader(http=...)`; note that the tests build the downloader (`_downloader(tmp_path)` / `downloader(tmp_path)`) outside the `with fake_rcsb(fake):` block, so the amendment changes the two builders as well as the two helpers (the assertions stay). The module docstring of `test_stage4_rcsb_integrity.py` (line 4) also describes the patch; A3 reads calls, not docstrings, so it is not counted, but the amendment should reword it.
- Not frozen, named by A3 for the builder: `tests/test_rcsb_downloader.py` (26 patches of `services.rcsb_downloader.requests.get/post`) and `tests/test_integration.py:62`.
- **Stage 23's EC6 (R10-17), the reason for the 2026-12-24 amendment:** the CLI's four-character cap
  is gone, so Stage 8's `test_stage8_ligand_and_box.py::test_an_answer_that_is_not_a_component_id_is_rejected_quoted_and_asked_again[HEME5]`
  contradicts it. Stage 23's stage file lists it, and `/amend-acceptance 8` covers it; Stage 22's
  checks no longer depend on it either way.
- **Risk, not a conflict today:** Stage 23's Scope moves "the component-id rule" out of
  `nlp_orchestrator.py` into the Session module, and its A18 forbids a component-id function or a
  `max_length=` call there. A10's `::test_the_cli_and_the_downloader_both_import_the_one_check[cli]`
  and the module-global assertion of `::test_the_cli_takes_a_five_character_id_through_the_shared_check`
  both hold if the CLI keeps calling the shared check at its default (the minimal build: delete the
  wrapper, call `is_probable_component_id(value)`). If instead the CLI delegates to the Session
  module and drops the import, both need a further `/amend-acceptance 22` to read "the module that
  decides the CLI's answer". Left as it is rather than loosened on a guess.
- Checked, no conflict: Stage 10 `test_stage10_source.py` (`_is_probable_chem_comp_id` stays in `CLI_MAY_DEFINE`; the new import is public; **risk**: `test_the_cli_has_at_most_1760_lines`, the CLI is at 1755 lines today, so the import must not add more than the function body saves); Stage 11 `test_only_the_adapters_import_requests` (the CLI must not import `requests` itself; importing `structure_source` is not counted by its AST check); Stage 13 `test_stage13_injection.py` (server signature and environment checks unchanged); Stage 6b `test_stage6b_config.py` (server `main()` unchanged); Stage 14 `tests/contract/14` (`harness.stubbed_tool_server` keeps `tests/service_stubs.RcsbHttp` through `http=`, which the design keeps for one release).

## Gaps in the stage design
Resolved in the design (2026-12-18):
- The live part cannot cut off a fetch (no files-URL keyword): EC1 now says "in the live part, the
  search URL on a closed local port"; the scripted part cuts all three methods (A1, A2).
- The `mol` component format (`.scratch/stage4-findings/issues/01`): recorded in the close report,
  not pinned (A2b).
- The error and fake constructors: reached only through the harness functions, which the design
  now lists for the builder's first slice; `every_source` lives in the contract module.
- The recorded fixtures' home: `docs/stages/22/rcsb-fixtures/`, frozen by their MD5 check (A16).

Open: none.

## Not covered
- R2-32 (`_search_top_hit` folded into one top-hit helper) and the per-ligand function: internal structure with no promise at the interface; the code review judges it.
- R0-45's and R3-25's issue files being closed: tracker hygiene, checked at close.
- Whether `docs/architecture.md`'s prose (beyond the two tables) describes the port correctly: review.
- RCSB drift: the live checks compare with a 2026-12-18 recording; a remediated 6LU7 or a new "urea"-named component fails them without any code change (the messages say so).
- `RCSB_SEARCH_URL` read at import versus at construction: the check compares with the environment at test time, which is the same either way unless a test changes it.
- The `http=` seam's removal "after one release": not this stage; the characterisation builds its downloader with `http=` and will need a rewire then.
