# The ratchet does not read every place a lint rule can be switched off

Status: open
Severity: low (each needs a new config file or a mypy setting in a reviewed diff)
Found in: review R13, 2026-12-26 (R13-d, the part left after `cead6fc`).

## Evidence
`tools/ratchet.py` reads `ruff.toml`, inline comments and `.importlinter`. It does not see a
`.ruff.toml` (which ruff prefers over `ruff.toml`), a `ruff.toml` or `pyproject.toml` with
`[tool.ruff]` in a subfolder (which replaces the root's rules there), or a relaxed `[tool.mypy]`
setting or override in `pyproject.toml`.

## Proposed fix
Refuse any second ruff configuration outright, one check over `git ls-files`, and add
`[tool.mypy]`'s relaxing keys as a growth kind.
