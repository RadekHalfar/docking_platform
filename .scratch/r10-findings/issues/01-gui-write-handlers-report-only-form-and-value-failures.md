# The GUI's write handlers report only form and value failures

Status: open (needs triage)
Severity: low (an I/O failure reaches the page as a raw traceback, or as "couldn't parse")
Found in: review R10, 2026-12-22 (`docs/reviews/R10-2026-12-22.md`, R10-26 to R10-30).

## Evidence
- Run, Confirm redock, Save Session and Restore catch only `FormError` and `ValueError`
  (`ui_nice/setup_tab.py:508-540`, `ui_nice/sessions_tab.py:502-510`, `ui/core/run_control.py`);
  an `OSError`, a `TimeoutError` or an unreadable manifest escapes the handler. The read paths
  were fixed in this review (commit `4caf3b9`); these are the write paths.
- `start_job` sits outside the try in the Run handler (`ui/core/run_control.py:142`).
- `except Exception` in the chat drawer wraps the whole of `chat.submit`, so a failed docking start,
  save or prep is shown as "couldn't parse" (`ui_nice/chat_drawer.py:134-144`), against Stage 7 EC12.
- `parse_failed` is logged at WARNING for every cause (`ui/core/chat.py:354-357`); Stage 7's design
  asked for ERROR on the unexpected ones, and typed LLM errors now exist to tell them apart.
- `SAVE_REFUSALS[RUNNING]`'s text describes another refusal code (`nlp_orchestrator.py:617-619`);
  the entry is unreachable today.
- Answering "n" at the Execute prompt in single-command mode leaves a Parameters-only Job folder
  with no Session (`nlp_orchestrator.py:1665-1685,1734-1737`).

## Recommendation
Convert at the handlers, as the read paths now do: a typed failure per boundary and a message that
names what failed. Worth doing with the Stage 23 pass that moves the Session rules out of the CLI,
because the duplicated `SAVE_REFUSALS` table goes away in the same move.
