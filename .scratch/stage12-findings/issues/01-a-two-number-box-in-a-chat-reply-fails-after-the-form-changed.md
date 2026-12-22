# A chat message whose box or centre has fewer than three numbers is half applied

Status: closed (the GUI half, review R10, 2026-12-22)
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

## Comments

- 2026-12-22 (R10): the GUI half is fixed. `apply_parsed_message` applies no key the parser named
  in `missing_required`, and the reply echoes a box only when it has three values
  (`tests/test_ui_core_chat.py::test_a_box_of_fewer_than_three_numbers_is_not_applied`). The CLI
  half -- LLM-read Session values saved unchecked (`_handle_update_parameters` validates only
  `docking_algorithm`) -- is R9-4's normalisation at the LLM boundary, in Stage 23.
