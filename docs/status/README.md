# Development status page

A one-page summary of the project for a non-developer reader: the goal, what each stage delivers in
plain language, its status, and a step-by-step manual for testing it from the user's side.

- `status.json` — the only file to edit. One entry per stage.
- `index.html` — the page. Reads `status.json`, so it needs to be served over HTTP.
- `status.html` — a standalone copy that opens by double-click. Not committed; rebuild it with
  `python3 tools/build_status_page.py`.

## Updating it after a stage

1. In `status.json`, set the stage's `"status"` to `"done"`, `"progress"` or `"todo"`, and its
   `"date"` when it is done.
2. Reword its `"plain"`, `"testSummary"` and `"steps"` if the stage ended up delivering something
   different from what it promised — the steps are what the reader will actually try.
3. Update `"updated"`, `"nowHappening"` and `"nextStep"` at the top.
4. Run `python3 tools/build_status_page.py` and open `status.html`.
5. Commit the change (`git add docs/status && git commit -m "docs(status): <what changed>"`).
   `/plan-stage` needs a clean working tree, so don't leave the update uncommitted.

The headline counts and the progress bar are derived from the stage entries, so they need no
editing. The authoritative plan stays `docs/plan.md`; this page is its plain-language view.
