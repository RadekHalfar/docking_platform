# build_status_page.py ignores its arguments, so `--help` rebuilds the page

Status: open (low; the page it writes is git-ignored)
Found in: Stage 19b, 2026-12-17, during the docs audit.

`tools/build_status_page.py` reads no arguments. Running it with `--help` (or any typo) does not
print usage; it rebuilds `docs/status/status.html` from `status.json` straight away.

Observed: the docs audit ran `python3 tools/build_status_page.py --help` to learn its options and
the page was rewritten. `git status` stayed clean because `status.html` is ignored.

Recommendation: parse arguments with `argparse` (no options yet), so `--help` prints a usage line
and an unknown argument exits 2 without writing.

## Comments
