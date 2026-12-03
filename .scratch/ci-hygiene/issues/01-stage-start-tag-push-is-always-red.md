# Every stage leaves one permanently red CI run: the `stage-N-start` tag push

Status: fixed in fix-ci-tag-trigger (838082a)
Found in: `/accept-stage 3`, 2026-12-03. The runs were `Tests` 47081640046 (red, `stage-3-start`),
`Tests` 47081641563 and `ci` 47081641425 (both green, `main`).
Severity: low — nothing is broken, and the accepted commit is green. It is reporting noise, but it
makes "is CI green?" ambiguous for anyone reading the Actions list, and it recurs every stage.

## What happens

Both workflows trigger on an unfiltered `on: push:`, so a tag push runs them. `/accept-stage` ends
in `git push --follow-tags`, which pushes the branch plus both of the stage's tags, so **one accept
produces six runs** (2 workflows x 3 refs):

| Run | Ref | Result |
|---|---|---|
| `Tests` 47081641563 | `main` @ `c1713d2` | success (all 6 jobs) |
| `ci` 47081641425 | `main` @ `c1713d2` | success |
| `Tests` 47081640046 | `stage-3-start` @ `59a38ab` | **failure** — `test (ubuntu-latest)` and `test (windows-latest)` |
| `ci` 47081640046's sibling | `stage-3-start` | success |
| `Tests` | `stage-3-done` @ `c1713d2` | success |
| `ci` | `stage-3-done` | success |

The red one is **correct behaviour**. `stage-3-start` points at `59a38ab docs(plan): approve
stage 3`: the commit where the design and the frozen acceptance checks are committed and none of
the code is built yet. The stage file records that state as "host-tier acceptance 15 failed / 10
passed, which is the work this stage does". CI running the host tier there reports exactly those
failures. The run going red is evidence the frozen checks were real, not a defect.

The image-tier jobs (`gui-tier`, `chemistry`, `receptor-chemistry`, `real-docking`) passed on that
tag, because the CI legs did not yet name the stage's files at that commit — those lists were added
later in `30aeb83`. Only the host tier, which auto-collects `tests/acceptance/3/`, saw the frozen
failures.

## Why it recurs

The playbook tags `stage-N-start` at the pre-build commit of **every** stage, and `/accept-stage`
always pushes with `--follow-tags`. So every stage from here on leaves one permanently red run in
the Actions list, at a commit nobody will ever fix, by design. Stage 1 and Stage 2 did the same;
their start tags were pushed before this was noticed.

## The fix

Both workflows restrict their push trigger to branches, so tags start no run:

```yaml
on:
  push:
    branches: ['**']
  pull_request:
```

`build-installer.yml` keeps its `v*` tag trigger, and ci.yml's accepted-push backstop was
already gated to the default branch's ref. Nothing is lost: the commit a
tag points at is always also on `main` and has already been tested there — `stage-N-done` points at
the same commit as the branch tip, and `stage-N-start` points at a commit that was green when it was
pushed for its own sake or that is deliberately red.

Alternatives considered:

- **Accept the noise and document it.** Cheapest, but it costs a reader's trust in the Actions list
  every stage, and the one thing CI must do is answer "is this green?" unambiguously.
- **Tag the start commit without pushing it.** The playbook's G1 pushes with `--follow-tags` once
  the stage is accepted; holding one tag back would mean a local-only tag that no clone can see,
  which defeats the point of recording where the stage began.
- **Skip the acceptance directory on a tag ref.** Hides the symptom in the test suite rather than in
  the trigger, and would weaken a real check for every other ref.

## Verification

1. `git push --follow-tags` for the next accepted stage produces runs for the branch only — two, not
   six — and the Actions list holds no red entry for that stage's start tag.
2. A push of `main` still runs both workflows in full.
3. A pull request still runs both workflows.

## Comments

- 2026-12-03, agent: filed at Stage 3's acceptance. Stage 3's own commit is green on both workflows
  (all six jobs), so this did not gate the stage. Related but closed:
  `.scratch/stage1-findings/issues/02-ci-red-after-stage1-push.md`, which was about real CI
  failures on Stage 1's first push and is fixed.
- 2026-12-03, agent: fixed under `/approve-fix ci-tag-trigger`, commit `838082a`.
  `tests/test_workflow_triggers.py` holds both triggers in place and asserts the installer
  workflow keeps its tag trigger; it failed on exactly the two unfiltered triggers before the
  change. Verification items 2 and 3 are covered by that file; item 1 is observable at the next
  `/accept-stage`, which should produce two runs rather than six.
