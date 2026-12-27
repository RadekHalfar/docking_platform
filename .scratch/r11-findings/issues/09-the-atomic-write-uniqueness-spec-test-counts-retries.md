# The atomic-write uniqueness spec test counts retries, so a busy replace reddens it

Status: resolved (`/amend-acceptance 6` 2026-12-27, `5d63e80`; re-frozen the same day)

## What
`tests/acceptance/6/test_stage6_atomic_write.py::test_the_temp_file_is_unique_per_call_and_beside_the_target`
records every `os.replace` call and asserts `len(sources) == 3` for three writes. Since
`fix-atomic-write-retry-budget` (accepted 2026-12-23) `atomic_write_bytes` retries a busy replace,
so on Windows under load one write can call `os.replace` twice and the count becomes 4.

## Where
`tests/acceptance/6/test_stage6_atomic_write.py:31-56` (the assertion at line 49), against
`common/file_io.atomic_write_bytes`'s retry loop.

## Observed how
The R11 close run of the full host suite (`python3 -m pytest -q -p no:cacheprovider`, 18:16):

```
tests/acceptance/6/test_stage6_atomic_write.py:49: in test_..._unique_per_call_and_beside_the_target
    assert len(sources) == 3, sources
E   AssertionError: ... assert 4 == 3
```

The same test passes on its own and in a run of its own file; only the loaded full run hits a busy
replace. The product behaviour is correct: each call still published a unique temp file beside the
target, and the target held `{"n": 3}`.

## Recommendation
The check that belongs here is "three distinct temp files, each beside the target", not "exactly
three `os.replace` calls". It is a frozen spec test, so changing it needs `/amend-acceptance 6`:
count distinct `src` paths and assert each `dst` is the target, dropping the call count. Until
then the test is flaky on Windows whenever a replace is retried.

## Seen again 2026-12-27
In the full run of `fix-ci-after-r13`, and on an idle machine too: 2 of 11 runs of the test alone failed.
With each replace recorded: one write's replace was refused (`winerror 5`) and the retry of the same temp
file succeeded, so the product behaved as designed.
