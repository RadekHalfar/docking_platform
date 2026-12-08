# A chat message whose box or centre has fewer than three numbers is half applied

Status: open
Found in: Stage 12's close, 2026-12-08 (reproduced by calling `ui.core.chat.apply_parsed_message`)
Severity: low

## Evidence
With `center: [1, 2]` from the LLM, `apply_parsed_message` applies the message's Parameters (form
field `6LU7`, `state.params` including `center: [1, 2]`), then builds the reply with `c[2]` and raises
`IndexError: list index out of range` (`ui/core/chat.py`, "Center" and "Box size" lines). By reading
`ui_nice/chat_drawer.py`: the exception goes to `chat.parse_failed`, so the chat reports a failed
parse although the form changed.

## Recommendation
Print the values only when there are three, and leave out of the form what `missing_required` names.
Check the LLM-read Session values in the CLI (`_handle_update_parameters`), which are saved
unchecked, at the same time.
