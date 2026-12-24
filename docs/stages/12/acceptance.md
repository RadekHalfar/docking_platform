# Stage 12 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 12`.

**Amended 2026-12-09** (`/amend-acceptance 12`, for Stage 12b), two changes:
1. **A repeat is refused in a run that does not ask to co-dock** (EC9 and EC11 as amended in the stage
   file). Every repeated-ligand check below now runs with co-docking left unasked *and* with it set
   false, and it asserts only what Stage 12 still owns — the field (`Ligands`), the keys
   (`ligand_ids`), the ligand the message names, and that nothing was written or called. The rest of
   the refusal's wording, the pass path when a run *does* ask to co-dock, and the co-dock choice in
   the form belong to Stage 12b's own checks (`tests/acceptance/12b/test_stage12b_sources.py`,
   `test_stage12b_front_ends.py`).
2. **The EC7 demo check patches `requests.Session.post`**, not the shared `common.mcp_client._session`
   instance (`.scratch/stage12-findings/issues/02`). Measured: `monkeypatch.setattr` on the instance
   undoes itself by writing the class's bound method into the instance's `__dict__`, where it shadowed
   every later patch of `requests.Session.post` and reddened four tests of `tests/test_llm_orchestrator.py`
   in a full run. Patching the class leaves the instance untouched.

**Amended 2026-12-14** (`/amend-acceptance 12`, owner): construction moves into `tests/harness/` so the
checks survive Stage 13 with only the harness changed (see "Harness needed"). Every in-process run of the
CLI's `main()` (`stage12_support.cli`, through Stage 11's `run_cli`) builds its orchestrator on Stage 9's
`FakeTools`, in the tool-call port's shape, through `harness.cli_tools`, instead of patching the
orchestrator's tool-call method; the CLI run as a program (A2) gets `harness.service_env()` in its
environment; Step 1's "no tool is called" check (A12) builds the orchestrator with `harness.orchestrator`
over `harness.fake_tools()` and asserts its recorded calls stay empty, instead of a `Mock` that raises;
the three EC7 demo checks (A10) call the orchestrator's own Tool call through `harness.call_tool` on
`harness.orchestrator` over the HTTP Tool services (`harness.http_tools()`), with the HTTP call stubbed on
`requests.Session.request` (which `Session.post` calls, so it catches the shared session today and the
adapter's retry session after Stage 13) instead of on `requests.Session.post`. **Owner's decision
(2026-12-14): `test_the_demo_goes_to_on_message` no longer checks the demo blocks for the service URL,
`"method": "tool_call"` or `"jsonrpc": "2.0"`**, because Stage 13 shows the service, the Tool, its
arguments and its result (or error) instead of the JSON-RPC envelope; it keeps every other assertion (the
result returned or the error raised, nothing on stdout, exactly two messages, the Tool and its argument in
the request, the result or error text in the response). No other check's meaning, ID or expected value
changed.

**Amended 2026-12-24** (`/amend-acceptance 12`, for Stage 23's approved-pending design,
`docs/stages/23/stage.md`), three changes. No exit criterion of Stage 12 is dropped or weakened; what
changes is what an LLM reply may carry and which function the CLI reads a change with.
1. **A key the parameter table does not hold is dropped** (Stage 23 EC4, R9-4). A4's
   `some_other_key` row expected the key to survive with any value but `null`; it now expects every
   value of it to be dropped by all four readers (`SHAPES["some_other_key"]`, with no value that is
   kept). `remove_waters`, the other key every A4 row carries, is in the table and still survives, so
   each row still asserts what the reader kept as well as what it dropped.
2. **A box number is kept only when the user's text holds it, sign included** (Stage 23 EC5, R9-14,
   every reader, the initial workflow parse included — the owner settled this on 2026-12-24). Stage 12
   pinned no rule of its own about where a box comes from, so no promise here changes: the fixtures
   whose fake reply carries `BOX` (or `PARAMETERS`, the same box) are now asked with the box typed into
   the request — `stage12_support.BOXED_REQUEST` (`REQUEST` plus "with center 1 2 3 and box 20 20 20"),
   `test_stage12_llm_replies.BOX_TYPED` for A4's `center`/`box_size` rows, and `TYPED`/`_typed` in
   `tests/characterization/12`. `REQUEST` itself is unchanged, because other stages import it;
   the rows whose reply is rejected before its Parameters are read (A1, A2's wrong-shape case) keep it.
3. **The CLI's one change reader is `read_change`** (Stage 23 EC4 and public interface:
   `read_change(user_input, *, llm, current) -> ParameterChange`). A13's two refused-command rows
   patched `nlp_orchestrator.extract_updates_from_command_with_llm` with a lambda returning a dict;
   they now install the real `read_change` on a scripted `FakeLLMClient`
   (`test_stage12_front_ends._reads_the_change`), so the row builds no `ParameterChange` — its fields
   are Stage 23's detailed design to settle (Stage 23's gap 5). What the rows assert is unchanged.

**Amended 2026-12-24** (`/amend-acceptance 14 12 6b`, for Stage 23's A37: `WorkflowParser` writes no
Revision; its callers write through the Session module; `.scratch/stage23-findings/issues/02`). The
parser's checks no longer give it a state manager:
1. Characterisation `test_an_update_merges_normalises_and_persists` is now
   `test_an_update_merges_and_normalises`: the same updates, the same merged and normalised Parameters,
   the caller's dict left as it was, and a second update merged. It no longer asserts that
   `update_parameters` saved one parameters checkpoint with its `source`, nor that `persist=False` saved
   none.
2. A12's `test_update_parameters_refuses_it` no longer hands the parser a `Mock` state manager and
   asserts it went uncalled; it still asserts the refusal and the unchanged parsed Workflow. "Persisting
   nothing" now holds because the parser has no write at all, which Stage 23's A37 checks.
No other check changes; the Session and Step 1 rows of A12 still check Revisions and the draft.

Spec-test folders: `tests/acceptance/12/` (548 checks) and `tests/characterization/12/` (78 checks, all
passing on today's code). Host tier, about 80 seconds:

```
python3 -m pytest tests/acceptance/12 tests/characterization/12 -p no:cacheprovider
```

File names below are in `tests/acceptance/12/` unless they say otherwise.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 Request shape: the parser | `test_stage12_llm_replies.py`, "EC1" | Every "rejected" row raises `LLMReplyError` with its field, which the message names; unknown Steps are left out; absent `parameters` is `{}` |
| A2 | EC1 the CLI | same: `test_the_cli_prints_one_line_...`, `test_the_terminal_shows_no_traceback` | One `❌ Failed to process workflow: <message>` line, exit 1, no Job folder; no traceback on the terminal (the CLI run as a program, three verbosities) or in the log |
| A3 | EC1 the chat | same: `test_the_chat_says_...` | `Sorry, I couldn't parse that: …`, naming the field; form and Parameters unchanged; no traceback logged |
| A4 | EC2 Parameter shape | same, "EC2" | For all 15 rows in all four functions: the wrong shapes are left out, the right ones and the other Parameters kept; in the CLI, a left-out Parameter is asked for. Amended 2026-12-24: `some_other_key`, which the parameter table does not hold, is dropped whatever its shape, and a `center`/`box_size` row is asked with its numbers typed in (`BOX_TYPED`) |
| A5 | EC3 Split guard | `test_stage12_parsing_rules.py`, "EC3" | 6 faithful splits accepted, 11 unfaithful ones give the text back |
| A6 | EC4 Visualize | same, "EC4" | 28 texts add the Step and 19 do not, in both parsers; one the LLM names is kept |
| A7 | EC5 JSON | `test_stage12_llm_replies.py`, "EC5: finding the JSON" | Read by every function that reads a reply, with another object or braces before or after it; the first object with the key wins |
| A8 | EC5 `intent` and `name` | same, "EC5: the intent and the name" | An odd `intent` is `unknown`; `name` is a string or `None`; no command that follows crashes |
| A9 | EC6 Missing | `test_stage12_parsing_rules.py`, "EC6" | Ten updates give what `validate_workflow` gives |
| A10 | EC7 Demo output | same, "EC7" | Nothing on stdout; `on_message` gets exactly two messages, request and response, also for an error response; the CLI still prints both; no call of `print` in `orchestrator.py`. The request block names the Tool and its argument and the response block holds the result or the error text; the service URL and the JSON-RPC envelope are not checked (owner's decision 2026-12-14: Stage 13 shows the service, the Tool, its arguments and its result instead of the envelope). The HTTP call is stubbed on `requests.Session.request`, the class, so the shared session is left as it was found |
| A11 | EC8, EC9 The rule (Q1) | `test_stage12_sources.py`, "resolve_sources" | Each row of the source table is refused with its field, keys and values; a repeat is refused in each way a run can leave co-docking unasked (absent, false) and the message names the ligand; everything else is resolved; the GUI shares `SOURCE_KEYS`; standard library only |
| A12 | EC8, EC9 Parser, Session, Step 1 (Q2) | same, "WorkflowParser", "The Session", "Step 1" | Each raises or fails with the rule's message, repeats included while co-docking is unasked or off; the parsed Workflow, Revisions, draft and pending keys are unchanged; no tool is called (Step 1: the Tool fake's recorded calls stay empty) |
| A13 | EC8, EC9 The CLI (Q3) | `test_stage12_front_ends.py`, "a CLI request", "a clarification answer", "a CLI Session command" | Refused as the callers table says, for what the LLM read (with co-docking unasked and with it read as false), a flag against it, two flags, and a name that resolves to a repeat; nothing downloaded, no Job folder or Revision left; after the criterion's `['ATP', 'ATP']` the results can still be saved, and a command chain stops without running; a flag's path wins over the LLM's for the same key. Two ligand flags without an LLM: Stage 8's `test_valid_local_file_flags_pass_the_startup_check` stays green. Amended 2026-12-24: the requests whose reply carries the box are `BOXED_REQUEST`, and the two refused-Session-command rows read the change through `read_change` on a scripted LLM reply |
| A14 | EC8, EC9 The GUI (Q3) | same, "the GUI's form", "the GUI's chat" | Run, box picker, redock and Save Session give the error (today's two texts kept), for a form that asks for no co-docking; the chat says `Sorry, …` and logs no traceback; nothing changes |
| A15 | EC10 Follow-ups replace (Q3) | `test_stage12_sources.py`, "EC10"; `test_stage12_front_ends.py`, the `..._replace...` checks | The criterion's `--protein-file` example; the same for ligands, a ligand search, a clarification answer and the chat |
| A16 | EC11 Old Jobs | `test_stage12_front_ends.py`, "EC11" | Duplicates load, and with co-docking off (which is what a Job saved without it loads as) Run refuses until corrected; a contradiction loads view only; undo to either is no error; after both, a message is a new request |
| A17 | EC12 Characterisation (at close) | `python3 -m pytest tests/characterization -p no:cacheprovider` | Green |
| A18 | Scope: "the LLM prompts, which stay as they are" | Manual at close: `git diff stage-12-start -- services/llm_orchestrator/workflow_llm_parser.py services/llm_orchestrator/intent.py` (the session-intent functions and the segment-split prompt now live in `intent.py`; text moved there unchanged counts as unchanged) | No prompt text changed |

## Harness needed

Added by `/amend-acceptance 12` (2026-12-14). The checks use the functions of
`docs/stages/13/stage.md` ("Harness functions" and "Harness for the migration") as written, plus one
the design lacks (`harness.call_tool`), and import nothing Stage 13 adds or removes (no port class,
fake, adapter or port error, no `call_tool`, no `orchestrator.services`). Used, and the behaviour the
checks rely on:

- `harness.cli_tools(monkeypatch, tools: ToolServices) -> None`, called by Stage 11's `run_cli` before
  every in-process `nlp_orchestrator.main()`; `stage12_support.cli` passes Stage 9's
  `session_driver.FakeTools` as `tools` (A2, A4, A13, A15). Relied on: every Tool call of the run,
  the CLI's ligand search included, goes to `tools.call(service, tool, arguments, timeout=...)`, and
  the returned dict is the Tool's result, unchanged (A13: `tools.calls == ["search_ligands"]` after a
  clarification answer, `[]` when a request is refused); `main()` needs no `MCP_SHARED_SECRET` and
  opens no socket; `main()` still builds its LLM client through `LLM_PROVIDERS` as the test patched it.
- `harness.service_env() -> dict[str, str]`: added to the environment of the CLI run as a program
  (`test_stage12_llm_replies.py::test_the_terminal_shows_no_traceback`, A2), which a `monkeypatch` in
  the test process cannot reach. Relied on to hold what the CLI's `main()` needs to build its real
  Tool services adapter (`MCP_SHARED_SECRET`); the run is refused before any Tool call, so the adapter
  opens no socket.
- `harness.fake_tools(handlers=None, *, healthy=True)`, with no handlers, for Step 1
  (`test_stage12_sources.py::test_step_1_refuses_it`, A12). Relied on: every call is appended to
  `calls` before the fake answers (a call to a Tool with no handler is recorded, then raises), so `tools.calls == []` proves no Tool was called.
- `harness.orchestrator(root: Path, tools: ToolServices, **kwargs) -> WorkflowOrchestrator`, over
  `harness.fake_tools()` with `on_message=` (A12), and over `harness.http_tools()` with `verbosity=` and
  optionally `on_message=` (A10). Relied on: `kwargs` reach the orchestrator's constructor; the default
  `on_message` stays `print`.
- `harness.http_tools(urls: Mapping[str, str] | None = None)`, with no URLs (the default service URLs),
  for the EC7 checks (A10), together with `harness.orchestrator`. Relied on: the orchestrator's own
  tool-call method runs around the real HTTP call, so its MCP-demo blocks reach `on_message` at
  `VERBOSITY_MCP_DEMO` (one request block naming the Tool and its arguments, one response block
  holding the result or the error message) and none at the other verbosities. Before Stage 13 the
  harness does not reroute `call_mcp_tool` for an `http_tools` adapter, so the call is today's
  `call_mcp_tool` over `common.mcp_client`; after it, `HttpToolServices` with `TEST_SECRET`. Either
  way the request goes out through `requests.Session.request` (the checks' stub), a JSON-RPC
  `result` is returned as the Tool's result, and a JSON-RPC `error` on HTTP 200 raises a
  `RuntimeError` whose message holds the server's message.
- **`harness.call_tool(orchestrator, service: str, tool: str, arguments: dict) -> dict`** (not in the
  design). Before Stage 13: `orchestrator.call_mcp_tool(<the URL of service>, tool, arguments)`;
  after: `orchestrator.call_tool(service, tool, arguments)`. Why: the EC7 checks are about one Tool
  call's demo output, and only a direct call observes it alone. Every public path that reaches a Tool
  (a Workflow Step, the CLI's ligand search) also prints its own progress, so "nothing on stdout but
  the demo" and "no messages at the other verbosities" cannot be checked through them. Relied on:
  it returns the Tool's result and adds no output of its own.

Not used: `harness.bridge` (the GUI checks stop at `ui/core` and pass their own bridge factory,
`Bridges`, which `run_control.run_docking` and `box_picker.start_box_picker_prep` call with no
arguments today). `session_driver.FakeTools` (Stage 9) is used only through its port shape (`call`,
`healthy`, `calls`); no Stage 12 file uses its old `__call__` any more.

## What the amended rows need from the code (2026-12-24)

Nothing of Stage 12 is rebuilt; these are Stage 23's. Until it is built, the amended rows fail for
these reasons and no other:

- **`read_change`**: `services.llm_orchestrator.workflow_llm_parser.read_change(user_input, *, llm,
  current)`, imported into `nlp_orchestrator` and called there for a Session command's Parameter
  change. Until it exists, A13's two refused-command rows fail inside `_reads_the_change` (nothing to
  import, nothing to patch) — that is their intended reason, not a missing module at collection. The
  other Session-command rows of A13 and A15 drive the CLI with an LLM reply (`_session`,
  `updates_reply`), so they hold with either reader.
- **`read_change` reads today's `{"parameter_updates": {...}}` reply**, as
  `extract_updates_from_command_with_llm` does. A13's `_session` rows already rely on that reply shape
  (`updates_reply`), and `_reads_the_change` relies on it too. Stage 23 pins only `read_change`'s
  failure path, so a different reply shape would need another amendment here.
- **The table, not a prompt's allowed-field list, decides what is kept.** The replies of A13's refused
  rows name `protein_id`, `protein_file`, `ligand_ids`, `ligand_folder`, `ph` and `co_dock`, all of
  which the parameter table holds (they are in `DEFAULT_PARAMETERS` or `CORE_PARAMS`), so the reader
  keeps them and the source rule still sees the contradiction. Dropping a source key because it is not
  LLM-settable would redden these rows.
- **The box rule is per number.** A reply's box survives when the request text holds each of its
  numbers, sign included, compared as numbers and not as text (`20` answers "20.0"), as
  `tests/acceptance/23/test_stage23_parameters.py` pins it. A `center`/`box_size` of `[]` carries no
  invented number, so characterisation's `{"center": []}` row still passes it on.

## Real-data run (performed by the owner)
With `gemma3:4b` in the local Ollama, in Git Bash at the repository root. `<name>` is the
`dockingtest-…` project that `up` prints; both `-f` files are needed, so that nothing touches the
running stack.
```
python3 tools/stack_harness.py up --tag <tag>
export DOCKING_IMAGE_TAG=<tag>
run="docker compose -p <name> -f docker-compose.yml -f docker/compose.harness.yml run --rm --no-deps script-runner"
gemma="python nlp_orchestrator.py --llm-provider ollama --llm-model gemma3:4b --llm-endpoint http://host.docker.internal:11434"

$run $gemma "dock HEM into 6LU7 with center 10 10 10 and box 10 10 10"

$run python tests/acceptance/12/stand_in_llm.py python nlp_orchestrator.py --llm-provider ollama --llm-model any "dock HEM into 6LU7 with center 10 10 10 and box 10 10 10"; echo "exit code $?"

$run $gemma --protein-file tests/fixtures/mini_protein.pdb "download protein 6lu7 and ligand ATP, prepare and dock"; echo "exit code $?"

python3 tools/stack_harness.py down --project <name>
```
Expected:
1. The summary shows 6LU7 (in either case) and HEM; answer `n`, and it says `Workflow cancelled.`
2. One line beginning `❌ Failed to process workflow:` that names `parameters`; exit code 1; no traceback.
3. One line beginning `❌ Failed to process workflow: Protein:` that names 6lu7 and `mini_protein.pdb`; exit code 1.

The stand-in LLM (`stand_in_llm.py`) listens inside its own container only and stops with the command.

## Negative and edge cases
- `services: []` → accepted, as today.
- `true` for a number (`ph`, `cpu`, …) or as a `name` → not a number.
- A list with one bad entry (`["ATP", null]`) → the whole Parameter is left out.
- A split that turns `-5` into `5`, `1.5` into `15`, `.5` into `5`, or `1,23,4` into `12,3,4` → not accepted.
- "surrender", "imagine", "photon" → no visualize Step.
- An update that makes a valid Parameter invalid → it becomes missing.
- A key the parameter table does not hold → dropped by all four readers, whatever its shape (amended
  2026-12-24); a key the table does hold (`remove_waters`) → kept beside it.
- `ATP`, ` atp ` → one ligand twice, refused while co-docking is unasked or false; the same file twice,
  or `ATP` beside `ATP.sdf` → not a repeat.
- Contradictory Parameters that are only in the Job's latest checkpoint → Step 1 refuses them too.
- An update that is partly refused → none of it is applied.
- A later message that contradicts itself → refused, not resolved by replacing.

## Not covered
- What a real model invents beyond these replies.
- The box-number rule itself and the parameter table (Stage 23's EC4 and EC5, checked in
  `tests/acceptance/23/test_stage23_parameters.py`): the rows here only stop carrying a box the
  request never gave. `ParameterChange`'s fields, and whether an `LLMError` in `read_change` reaches
  the user, are Stage 23's criteria, not pinned here.
- Anything about co-docking: a run that asks to co-dock, the message that names co-docking as the way to
  dock copies, the `co_dock` Parameter and the form's co-dock choice are Stage 12b's criteria, checked in
  `tests/acceptance/12b/`. The checks here only hold the refusal in place for a run that does not ask for
  it. While the prompts still ask for `['ATP', 'ATP']` and no `co_dock` reaches them, "two ATP" is refused.
- The NiceGUI page (the GUI tier); these checks stop at `ui/core`.
- An object nested in another (`{"result": {"services": …}}`) and an unclosed outer object: the design does
  not say which one is read.
- Whether a clarification answer whose ligand name resolves to a repeat is asked again or ends the request:
  the check accepts both, and requires that nothing runs.
- The docs listed under "Files".
