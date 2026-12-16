# Stage <id> — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance <id>`, or as a rewire by the
builder (playbook rule P-1.10, commit footer `Rewire: <id>`).

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | <criterion, quoted from the stage file> | `tests/acceptance/<id>/test_<name>` | <observable result> |
| A2 | <criterion> | Manual: `<exact command>` | <observable result> |

## Real-data run (performed by the owner)
```
<exact command against the real system>
```
Expected: <what the owner should see>

## Negative and edge cases
- <case> → <expected behaviour>

## Harness needed
Functions in `tests/harness/` these checks call that do not exist yet; the builder adds them.
- `<name>(<parameters>) -> <what it returns>`: <what it builds or wires>

## Conflicts with frozen checks
Earlier stages' frozen spec tests this stage's promise contradicts; the owner decides each at
approval (amend the earlier stage, or change this design).
- none | <stage id>: `<test>`: <what contradicts it>

## Not covered
- <what these checks cannot show, and why>
