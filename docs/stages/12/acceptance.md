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
| A4 | EC2 Parameter shape | same, "EC2" | For all 15 rows in all four functions: the wrong shapes are left out, the right ones and the other Parameters kept; in the CLI, a left-out Parameter is asked for |
| A5 | EC3 Split guard | `test_stage12_parsing_rules.py`, "EC3" | 6 faithful splits accepted, 11 unfaithful ones give the text back |
| A6 | EC4 Visualize | same, "EC4" | 28 texts add the Step and 19 do not, in both parsers; one the LLM names is kept |
| A7 | EC5 JSON | `test_stage12_llm_replies.py`, "EC5: finding the JSON" | Read by every function that reads a reply, with another object or braces before or after it; the first object with the key wins |
| A8 | EC5 `intent` and `name` | same, "EC5: the intent and the name" | An odd `intent` is `unknown`; `name` is a string or `None`; no command that follows crashes |
| A9 | EC6 Missing | `test_stage12_parsing_rules.py`, "EC6" | Ten updates give what `validate_workflow` gives |
| A10 | EC7 Demo output | same, "EC7" | Nothing on stdout; `on_message` gets exactly two messages, request and response, also for an error response; the CLI still prints both; no call of `print` in `orchestrator.py`. The HTTP call is stubbed on `requests.Session.post`, and the shared session is left as it was found |
| A11 | EC8, EC9 The rule (Q1) | `test_stage12_sources.py`, "resolve_sources" | Each row of the source table is refused with its field, keys and values; a repeat is refused in each way a run can leave co-docking unasked (absent, false) and the message names the ligand; everything else is resolved; the GUI shares `SOURCE_KEYS`; standard library only |
| A12 | EC8, EC9 Parser, Session, Step 1 (Q2) | same, "WorkflowParser", "The Session", "Step 1" | Each raises or fails with the rule's message, repeats included while co-docking is unasked or off; the parsed Workflow, Revisions, draft and pending keys are unchanged; no tool is called |
| A13 | EC8, EC9 The CLI (Q3) | `test_stage12_front_ends.py`, "a CLI request", "a clarification answer", "a CLI Session command" | Refused as the callers table says, for what the LLM read (with co-docking unasked and with it read as false), a flag against it, two flags, and a name that resolves to a repeat; nothing downloaded, no Job folder or Revision left; after the criterion's `['ATP', 'ATP']` the results can still be saved, and a command chain stops without running; a flag's path wins over the LLM's for the same key. Two ligand flags without an LLM: Stage 8's `test_valid_local_file_flags_pass_the_startup_check` stays green |
| A14 | EC8, EC9 The GUI (Q3) | same, "the GUI's form", "the GUI's chat" | Run, box picker, redock and Save Session give the error (today's two texts kept), for a form that asks for no co-docking; the chat says `Sorry, …` and logs no traceback; nothing changes |
| A15 | EC10 Follow-ups replace (Q3) | `test_stage12_sources.py`, "EC10"; `test_stage12_front_ends.py`, the `..._replace...` checks | The criterion's `--protein-file` example; the same for ligands, a ligand search, a clarification answer and the chat |
| A16 | EC11 Old Jobs | `test_stage12_front_ends.py`, "EC11" | Duplicates load, and with co-docking off (which is what a Job saved without it loads as) Run refuses until corrected; a contradiction loads view only; undo to either is no error; after both, a message is a new request |
| A17 | EC12 Characterisation (at close) | `python3 -m pytest tests/characterization -p no:cacheprovider` | Green |
| A18 | Scope: "the LLM prompts, which stay as they are" | Manual at close: `git diff stage-12-start -- services/llm_orchestrator/workflow_llm_parser.py` | No prompt text changed |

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
- `ATP`, ` atp ` → one ligand twice, refused while co-docking is unasked or false; the same file twice,
  or `ATP` beside `ATP.sdf` → not a repeat.
- Contradictory Parameters that are only in the Job's latest checkpoint → Step 1 refuses them too.
- An update that is partly refused → none of it is applied.
- A later message that contradicts itself → refused, not resolved by replacing.

## Not covered
- What a real model invents beyond these replies.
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
