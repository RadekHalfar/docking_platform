"""Stage 16, EC6 (`--llm-api-key` deprecated in favour of `LLM_API_KEY`) and EC9 (R5-10: a
service's `main()` without `MCP_SHARED_SECRET` exits non-zero with one stderr line naming it, no
traceback).

Host tier. The CLI runs in process for "still works" (its orchestrator on `harness.fake_tools()`
through `harness.cli_tools`, the LLM a registry entry that records what it was built with, as
Stage 11's checks do) and in a fresh `python -B` for what it prints. Each service's `main()`
runs in a fresh `python -B` from a temp folder and must stop before it serves anything.

    python3 -m pytest tests/acceptance/16/test_stage16_entry_points.py -p no:cacheprovider
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import textwrap

import pytest
from stage16_support import REPO, SECRET_ENV, SERVICE_NAMES, STORED_KEY

from tests import harness

pytestmark = pytest.mark.acceptance

KEY_ENV = "LLM_API_KEY"
LLM_ENV = ("LLM_PROVIDER", "LLM_ENDPOINT", "LLM_MODEL", "LLM_API_KEY", "LLM_BASE_URL", "CLARIFICATION_MODE")


# ---------------------------------------------------------------------------
# EC6: the CLI
# ---------------------------------------------------------------------------

def _recording_provider(monkeypatch) -> list:
    """A registry entry `fake` that records what each build was given."""
    from services.llm_orchestrator.llm_factory import LLM_PROVIDERS, LLMProvider
    from services.llm_orchestrator.llm_fake import FakeLLMClient

    built: list = []

    def build(*, endpoint, model, api_key, base_url):
        built.append({"api_key": api_key})
        return FakeLLMClient(models=("m",))

    monkeypatch.setitem(LLM_PROVIDERS, "fake", LLMProvider(label="A fake", takes_api_key=True, build=build))
    return built


def _no_input(*_args):
    raise EOFError


def _run_cli_in_process(monkeypatch, tmp_path, *args) -> int:
    import nlp_orchestrator

    harness.cli_tools(monkeypatch, harness.fake_tools())
    for name in LLM_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("builtins.input", _no_input)
    monkeypatch.setattr("sys.argv", ["nlp_orchestrator.py", "--output-dir", str(tmp_path / "out"), *args])
    return nlp_orchestrator.main()


def test_the_flag_still_reaches_the_llm_client(monkeypatch, tmp_path):
    """EC6: "`nlp_orchestrator.py --llm-api-key X` still works"."""
    built = _recording_provider(monkeypatch)

    _run_cli_in_process(monkeypatch, tmp_path, "--llm-provider", "fake", "--llm-model", "m",
                        "--llm-api-key", STORED_KEY, "--list-models")

    assert built and built[0]["api_key"] == STORED_KEY, built


def test_llm_api_key_reaches_the_llm_client_without_the_flag(monkeypatch, tmp_path):
    """EC6: `LLM_API_KEY` is the way to pass a key."""
    built = _recording_provider(monkeypatch)
    import nlp_orchestrator

    harness.cli_tools(monkeypatch, harness.fake_tools())
    for name in LLM_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(KEY_ENV, STORED_KEY)
    monkeypatch.setattr("builtins.input", _no_input)
    monkeypatch.setattr("sys.argv", ["nlp_orchestrator.py", "--output-dir", str(tmp_path / "out"),
                                     "--llm-provider", "fake", "--llm-model", "m", "--list-models"])
    nlp_orchestrator.main()

    assert built and built[0]["api_key"] == STORED_KEY, built


def _cli(tmp_path, *args, env_extra=None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in LLM_ENV}
    env.update(harness.service_env())
    env["PYTHONPATH"] = str(REPO)
    env["PYTHONIOENCODING"] = "utf-8"
    env.update(env_extra or {})
    return subprocess.run([sys.executable, "-B", str(REPO / "nlp_orchestrator.py"),
                           "--output-dir", str(tmp_path / "out"), *args],
                          cwd=str(tmp_path), env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120)


def test_the_flag_prints_one_warning_to_stderr_naming_llm_api_key(tmp_path):
    """EC6: "… prints one warning to stderr naming `LLM_API_KEY`"; the key itself is never echoed."""
    done = _cli(tmp_path, "--llm-provider", "none", "--llm-api-key", STORED_KEY, "--list-models")

    naming = [line for line in done.stderr.splitlines() if KEY_ENV in line]
    assert len(naming) == 1, done.stderr
    assert STORED_KEY not in done.stdout + done.stderr
    assert "Traceback" not in done.stderr, done.stderr


def test_without_the_flag_there_is_no_warning(tmp_path):
    """Negative: a key passed the recommended way draws no deprecation warning."""
    done = _cli(tmp_path, "--llm-provider", "none", "--list-models", env_extra={KEY_ENV: STORED_KEY})

    assert KEY_ENV not in done.stderr and "deprecat" not in done.stderr.lower(), done.stderr
    assert STORED_KEY not in done.stdout + done.stderr


def _help(tmp_path) -> str:
    done = _cli(tmp_path, "--help")
    assert done.returncode == 0, done.stderr
    return done.stdout


def _option_help(text: str, option: str) -> str:
    """The help block of *option*: its line and the indented lines after it."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if re.match(rf"\s+{re.escape(option)}\b", line):
            block = [line]
            for following in lines[index + 1:]:
                if re.match(r"\s{2,}-", following) or not following.startswith(" "):
                    break
                block.append(following)
            return " ".join(part.strip() for part in block)
    raise AssertionError(f"{option} is not in the help:\n{text}")


def test_the_help_says_the_flag_is_deprecated(tmp_path):
    """EC6: "… its help says it is deprecated"."""
    assert "deprecated" in _option_help(_help(tmp_path), "--llm-api-key").lower()


def test_the_help_epilog_names_llm_api_key(tmp_path):
    """EC6: "the help epilog … name[s] `LLM_API_KEY` as the way to pass a key". The epilog is
    what argparse prints after the options."""
    text = _help(tmp_path)
    paragraphs = text.split("\n\n")
    options = next(i for i, p in enumerate(paragraphs) if p.lstrip().lower().startswith("options:"))
    epilog = "\n\n".join(paragraphs[options + 1:])

    assert KEY_ENV in epilog, epilog
    assert "--llm-api-key" not in epilog, epilog


def test_the_no_llm_message_names_llm_api_key_not_the_flag():
    """EC6: "no CLI message (the help epilog, `NO_LLM_MESSAGE`) … recommends the flag, and they
    name `LLM_API_KEY` as the way to pass a key"."""
    import nlp_orchestrator

    assert "--llm-api-key" not in nlp_orchestrator.NO_LLM_MESSAGE, nlp_orchestrator.NO_LLM_MESSAGE
    assert KEY_ENV in nlp_orchestrator.NO_LLM_MESSAGE, nlp_orchestrator.NO_LLM_MESSAGE


#: Docs that record history or plans rather than describe how to use the platform.
HISTORY = ("archive", "reviews", "stages", "status", "agents", "adr")
HISTORY_FILES = ("devlog.md", "plan.md", "security.md")


def _user_docs():
    yield REPO / "README.md"
    for path in sorted((REPO / "docs").rglob("*.md")):
        relative = path.relative_to(REPO / "docs")
        if relative.parts[0] in HISTORY or relative.name in HISTORY_FILES:
            continue
        yield path


def test_the_docs_name_llm_api_key_and_never_teach_the_flag_as_the_way():
    """EC6: "no … `README.md` or page under `docs/` recommends the flag, and they name
    `LLM_API_KEY` as the way to pass a key": every line of README.md or a user doc that still
    shows `--llm-api-key` says it is deprecated, and README.md and some doc name `LLM_API_KEY`."""
    teaching = []
    naming = []
    for path in _user_docs():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "--llm-api-key" in line and "deprecat" not in line.lower():
                teaching.append(f"{path.relative_to(REPO)}:{number}: {line.strip()}")
            if KEY_ENV in line:
                naming.append(path)

    assert REPO / "README.md" in naming, "README.md does not name LLM_API_KEY"
    assert [p for p in naming if p != REPO / "README.md"], "no doc under docs/ names LLM_API_KEY"
    assert teaching == [], "\n".join(teaching)


# ---------------------------------------------------------------------------
# EC9: a service without its config
# ---------------------------------------------------------------------------

def _run_main(service: str, tmp_path) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != SECRET_ENV}
    env["PYTHONPATH"] = str(REPO)
    code = textwrap.dedent(f"""
        import sys
        sys.argv = ["server", "--host", "127.0.0.1", "--port", "0", "--cache-dir", {str(tmp_path / 'cache')!r}]
        from services.{service}.server import main
        main()
    """)
    return subprocess.run([sys.executable, "-B", "-c", code], cwd=str(tmp_path), env=env,
                          capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("service", SERVICE_NAMES)
def test_a_service_without_the_secret_exits_with_one_line_and_no_traceback(tmp_path, service):
    """EC9: "Each service's `main()`, with `MCP_SHARED_SECRET` unset, exits non-zero with one
    stderr line naming the variable and no traceback"."""
    done = _run_main(service, tmp_path)

    lines = [line for line in done.stderr.splitlines() if line.strip()]
    assert done.returncode != 0, done.stdout + done.stderr
    assert "Traceback" not in done.stderr + done.stdout, done.stderr
    assert len(lines) == 1, done.stderr
    assert SECRET_ENV in lines[0], lines
