# Stage <id> — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance <id>`.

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

## Not covered
- <what these checks cannot show, and why>
