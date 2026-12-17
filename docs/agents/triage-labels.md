# Triage labels

The `Status:` line near the top of each issue file under `.scratch/<feature>/issues/` starts with
one of these values; a note may follow it (a parenthesis, a colon, "in <where>", "by <whom>", a
date), e.g. `Status: fixed in Stage 17 (e6976bb)`.

| Status | Meaning |
|---|---|
| `open` | A defect or task nobody has finished; it belongs to the stage or fix its note names, or is not yet scheduled |
| `ready-for-human` | Triaged and waiting for the owner: a planned stage, an owner action or a decision |
| `claimed` | A wayfinding ticket someone has started (see `issue-tracker.md`, "Wayfinding operations") |
| `fixed` | The defect is gone; the note names the commit or stage |
| `partly fixed` | Part of it is gone; the note says what remains and where it went |
| `resolved` | Settled without a code defect being fixed: answered, a wayfinding ticket's answer written, or closed by a change elsewhere |
| `superseded` | Replaced by another issue or finding, which the note names |
| `closed` | Finished with nothing left to do (won't fix, duplicate, or done outside a fix); the note says why |
