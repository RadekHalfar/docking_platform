"""CI guard (plan Q7): no workflow configures a paid LLM provider or hands a job an LLM key.

    python3 tools/ci_guard.py [WORKFLOW_DIR]     (default: .github/workflows)

Fails (exit 1) when any workflow
- sets `LLM_PROVIDER` to anything but `none` or `ollama`, as a key (an expression counts as
  anything) or as `LLM_PROVIDER=<value>` inside a string such as a `run:` line;
- binds any `LLM_*` variable to a secret or a repository variable (`${{ secrets.* }}`,
  `${{ vars.* }}`);
- mentions `ALLOW_PAID_LLM`, the switch the paid-provider tests wait for;
- references a secret whose name names an LLM key or provider (API_KEY, LLM, OPENAI, ANTHROPIC,
  GROQ, MISTRAL, GEMINI, COHERE, METACENTRUM).
Other secrets (GITHUB_TOKEN, an upload token) pass. One line per finding:
`<file>: <path in the workflow> ...`. A lint for honest mistakes, not a sandbox: a workflow can
always hide a value from a text check.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
ALLOWED_PROVIDERS = {"none", "ollama"}
_SECRET = re.compile(r"secrets\.([A-Za-z0-9_]+)")
_LLM_SECRET = re.compile(r"API_KEY|LLM|OPENAI|ANTHROPIC|GROQ|MISTRAL|GEMINI|COHERE|METACENTRUM", re.IGNORECASE)
_PROVIDER_IN_TEXT = re.compile(r"\bLLM_PROVIDER=[\"']?([^\s\"';]*)")
_BOUND = re.compile(r"\$\{\{.*\b(secrets|vars)\.")
PAID_SWITCH = "ALLOW_PAID_LLM"


def _walk(node, path: str, findings: list[str], file: str) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            child = f"{path}.{key}" if path else str(key)
            if key == "LLM_PROVIDER" and str(value).strip().lower() not in ALLOWED_PROVIDERS:
                findings.append(f"{file}: {child} = {value!r} (only none or ollama in CI)")
            elif str(key).startswith("LLM_") and _BOUND.search(str(value)):
                findings.append(f"{file}: {child} is bound to a secret or variable")
            if str(key) == PAID_SWITCH:
                findings.append(f"{file}: {child} sets {PAID_SWITCH} (paid-provider tests never run in CI)")
            _walk(value, child, findings, file)
    elif isinstance(node, list):
        for i, value in enumerate(node):
            _walk(value, f"{path}[{i}]", findings, file)
    elif isinstance(node, str):
        for provider in _PROVIDER_IN_TEXT.findall(node):
            if provider.lower() not in ALLOWED_PROVIDERS:
                findings.append(f"{file}: {path} sets LLM_PROVIDER={provider} (only none or ollama in CI)")
        if PAID_SWITCH in node:
            findings.append(f"{file}: {path} mentions {PAID_SWITCH} (paid-provider tests never run in CI)")
        for name in _SECRET.findall(node):
            if _LLM_SECRET.search(name):
                findings.append(f"{file}: {path} references secrets.{name}")


def check(workflow_dir: Path) -> list[str]:
    findings: list[str] = []
    for path in sorted(list(workflow_dir.glob("*.yml")) + list(workflow_dir.glob("*.yaml"))):
        _walk(yaml.safe_load(path.read_text(encoding="utf-8")), "", findings, path.name)
    return findings


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    workflow_dir = Path(args[0]) if args else REPO / ".github" / "workflows"
    findings = check(workflow_dir)
    for line in findings:
        print(line)
    if not findings:
        print(f"ci-guard: no paid LLM provider or LLM key in {workflow_dir}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
