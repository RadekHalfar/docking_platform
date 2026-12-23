# The Windows host tier loses one service build of the parallel PowerShell build

Status: closed — fixed in `cf310c6` (`fix-docker-stub-append-race`, `docs/devlog.md`)
Severity: medium (reddens the Windows host tier; no shipped code involved)
Found in: CI run 51311448691, `test (windows-latest)`, 2026-12-23.

## Evidence
`tests/acceptance/19/test_stage19_build_scripts.py::test_parallel_jobs_build_from_the_scripts_folder`
failed on the Windows runner only:

```
assert len(built) == len(ALL_SERVICES)
E   assert 5 == 6
```

The five logged builds are `base`, `ligand-preparer`, `moldina-runner`, `protein-preparer`,
`rcsb-downloader`; `ui` is missing from the stub's log. The script's own output in the same
failure says `Successfully built ui`, `Successful: 6`, `Failed: 0`, and the script exited 0.

## Cause
`tests/docker_stub.py` writes each invocation's line with one `os.write` to a descriptor opened
`O_WRONLY | O_APPEND`, and its docstring states that this keeps concurrent invocations
(PowerShell's `Start-Job`) from interleaving. That holds on POSIX, where the append is atomic, and
not on Windows, whose C runtime seeks to the end and then writes: two processes can take the same
offset and one line overwrites the other. A whole line is lost, not corrupted, which is why
`read_log` parses the file and simply returns one entry fewer.

Measured on this Windows host (`python3 -I probe_barrier.py`, six and twelve writers running the
stub's exact logger):

| writers | start | platform | rounds | lines lost |
|---|---|---|---|---|
| 6 | unaligned | Windows | 90 | 1 |
| 12 | aligned on a start time | Windows | 15 | 126 of 180 |
| 12 | aligned on a start time | Windows, append under an `O_EXCL` lock file | 15 | 0 of 180 |
| 12 | aligned on a start time | Linux (`python:3.12-slim`) | 15 | 0 of 180 |

The unaligned Windows rate, roughly one lost line in ninety six-writer rounds, matches a failure
that appears on one push and not the next. The Linux row is why only `test (windows-latest)` is
red.

`docker_build.ps1 -Parallel` is not at fault: a job counts as successful only when its last emitted
value is `0`, which the stub emits, so the `ui` build did run — only its log line was overwritten.

## Recommendation
Serialise the append in the stub's generated logger: take an `O_CREAT | O_EXCL` lock file (retry
with a short sleep, with a deadline), append, release. The fix sits in the harness
(`tests/docker_stub.py`), not in the frozen spec test, so it needs no `/amend-acceptance 19`. A
regression test can drive the stub's logger from several processes at once and assert that every
line arrives; on Linux it would pass before the fix, so it is a Windows-only guard and should say
so.
