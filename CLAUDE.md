# <Project name>
<!-- Project facts only; the playbook's rules load from .claude/rules or ~/.claude/rules.
     Shared with other agents? Keep these facts in AGENTS.md and replace this file with: @AGENTS.md -->

## Facts
- Plan: `docs/plan.md` (authoritative; continue from its "Next step")
- Playbook: see `.claude/.playbook-version` or `~/.claude/.playbook-version`; deviations: none
- Stack: <language and version, package manager, frameworks, database>
- Architecture level: <L0–L3> — `docs/adr/0001-architecture-level.md`
- Coding standards for review: `CODING_STANDARDS.md` · vocabulary: `GLOSSARY.md`

## Commands
- Full suite: `<e.g. uv run pytest -q -m "not live">`
- Lint and types: `<e.g. uv run ruff check . && uv run mypy src>`
- Architecture tests: `<e.g. uv run lint-imports>`
- Secrets scan: pre-commit runs gitleaks on every commit; whole stage: `gitleaks git --log-opts="stage-<id>-start..HEAD"`
- Live tier (opt-in, may cost money): `<e.g. RUN_LIVE=1 uv run pytest -m live>`
- Spec tests of a stage: `<e.g. uv run pytest tests/acceptance/<id> tests/characterization/<id> tests/contract/<id>>`; evals: `<e.g. uv run python evals/run.py evals/<id>>`
- Mutation testing on given files: `<e.g. Python: mutmut (paths_to_mutate) · JS/TS: npx stryker run --mutate <files> · Java: PIT scmMutationCoverage · Rust: cargo mutants --in-diff <diff> · .NET: dotnet stryker --since:<ref>>`

## Project-specific notes
- <only what the agent cannot discover from the repo: unwritten conventions, gotchas, reasons>

## Agent skills

### Issue tracker

Issues are local markdown files under `.scratch/<feature>/`; open defects go there instead of the plan's Known issues table. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
