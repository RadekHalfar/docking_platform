# FileLock: a stale holder that releases inside the breaker's window can lose its release

Status: open (low; no failure seen)
Found in: Stage 19b, 2026-12-17, moving the gap out of `FileLock`'s docstring (R0-96).

`common/file_io.py` `FileLock`: breaking a stale lock re-reads the holder's token and renames the
lock file away only while it still holds that token; `release()` removes the lock only while it
holds its own token. The remaining window: a holder that outlives `stale_after` and releases
between the breaker's re-read and its rename. The breaker then moves away a lock that was just
released (harmless), or, if a third process took the lock in that window, moves the third
process's fresh lock away, so two holders run the section at once.

Observed: by reading the code; no test or run has shown it. `stale_after` is far longer than any
locked section, so a holder outliving it means the holder is already stuck.

Recommendation: leave until a lock is seen broken under a live holder; then compare the token
after the rename and move the lock back when it is not the stale one.

## Comments
