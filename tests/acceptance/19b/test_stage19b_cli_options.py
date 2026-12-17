"""Stage 19b, EC5 (the `--llm-endpoint` help names `LLM_ENDPOINT`) and EC6 (every option of
the service parsers is documented in `docs/INSTALLATION.md` or `docs/install.md`).

Host tier. The CLI's and each service's `--help` run in a fresh `python -B` from a temp folder
(argparse prints the help and exits before anything is built or served);
`common.mcp_bootstrap.build_service_arg_parser` is also read in process.

    python3 -m pytest tests/acceptance/19b/test_stage19b_cli_options.py -p no:cacheprovider
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

import pytest
from stage19b_support import REPO

pytestmark = pytest.mark.acceptance

LLM_ENV = ("LLM_PROVIDER", "LLM_ENDPOINT", "LLM_MODEL", "LLM_API_KEY", "LLM_BASE_URL", "CLARIFICATION_MODE")
SERVICES = ("rcsb_downloader", "ligand_preparer", "protein_preparer", "moldina_runner")
OPTION_PAGES = ("docs/INSTALLATION.md", "docs/install.md")


def _help(tmp_path, *command) -> str:
    env = {k: v for k, v in os.environ.items() if k not in LLM_ENV}
    env["PYTHONPATH"] = str(REPO)
    env["PYTHONIOENCODING"] = "utf-8"
    done = subprocess.run([sys.executable, "-B", *command, "--help"], cwd=str(tmp_path), env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def _option_help(text: str, option: str) -> str:
    """The help text of *option*: its block in `--help` without the option and its metavar."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if re.match(rf"\s+{re.escape(option)}\b", line):
            block = [line]
            for following in lines[index + 1:]:
                if re.match(r"\s{2,}-", following) or not following.startswith(" "):
                    break
                block.append(following)
            joined = " ".join(part.strip() for part in block)
            return re.sub(rf"^{re.escape(option)}(?:[ =][A-Z_]+)?", "", joined).strip()
    raise AssertionError(f"{option} is not in the help:\n{text}")


# ---------------------------------------------------------------------------
# EC5
# ---------------------------------------------------------------------------

def test_the_llm_endpoint_help_names_llm_endpoint(tmp_path):
    """EC5: "The `--llm-endpoint` help names `LLM_ENDPOINT`" (the default comes from it first).
    The option's metavar is not its help, so the name must be in the text after it."""
    text = _option_help(_help(tmp_path, str(REPO / "nlp_orchestrator.py")), "--llm-endpoint")

    assert "LLM_ENDPOINT" in text, text


def test_the_help_reader_drops_the_metavar():
    """Guard for EC5's check: `--llm-endpoint LLM_ENDPOINT` alone does not count."""
    sample = "options:\n  --llm-endpoint LLM_ENDPOINT\n                        LLM API endpoint URL\n  --x X\n"

    assert _option_help(sample, "--llm-endpoint") == "LLM API endpoint URL"


# ---------------------------------------------------------------------------
# EC6
# ---------------------------------------------------------------------------

def _documented(option: str) -> bool:
    text = "\n".join((REPO / page).read_text(encoding="utf-8") for page in OPTION_PAGES)
    return re.search(rf"(?<![\w-]){re.escape(option)}(?![\w-])", text) is not None


def _options_in_help(text: str) -> set:
    return set(re.findall(r"(?<![\w-])(--[a-z][a-z0-9-]*)", text)) - {"--help"}


def test_every_option_of_the_shared_service_parser_is_documented():
    """EC6: every option `common.mcp_bootstrap.build_service_arg_parser` gives a service
    appears in `docs/INSTALLATION.md` or `docs/install.md`."""
    from common.mcp_bootstrap import build_service_arg_parser

    parser = build_service_arg_parser("rcsb_downloader", "probe")
    options = {option for action in parser._actions for option in action.option_strings
               if option.startswith("--") and option != "--help"}

    assert options, "the shared parser has no options"
    assert sorted(o for o in options if not _documented(o)) == []


@pytest.mark.parametrize("service", SERVICES)
def test_every_option_of_each_service_is_documented(tmp_path, service):
    """EC6: "Every option of the service parsers (`common/mcp_bootstrap.py`, moldina-runner's)
    appears in `docs/INSTALLATION.md` or `docs/install.md`", read from each service's `--help`
    (moldina-runner adds `--moldina-path` and `--wsl-distro`)."""
    options = _options_in_help(_help(tmp_path, "-m", f"services.{service}.server"))

    assert {"--host", "--port", "--cache-dir"} <= options, options
    assert sorted(o for o in options if not _documented(o)) == []
