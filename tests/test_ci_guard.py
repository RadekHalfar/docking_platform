"""tools/ci_guard.py: no workflow may configure a paid LLM provider or pass an LLM key (Q7)."""

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("ci_guard_under_test", REPO / "tools" / "ci_guard.py")
ci_guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ci_guard)


def _findings(tmp_path, text):
    (tmp_path / "w.yml").write_text(text, encoding="utf-8")
    return ci_guard.check(tmp_path)


def test_a_paid_provider_in_a_step_env_is_found(tmp_path):
    found = _findings(tmp_path, "jobs:\n  t:\n    steps:\n      - env:\n          LLM_PROVIDER: openai\n")
    assert found == ["w.yml: jobs.t.steps[0].env.LLM_PROVIDER = 'openai' (only none or ollama in CI)"]


def test_a_provider_given_by_an_expression_is_found(tmp_path):
    assert _findings(tmp_path, "env:\n  LLM_PROVIDER: ${{ vars.P }}\n")


def test_ollama_and_none_pass(tmp_path):
    assert _findings(tmp_path, "env:\n  LLM_PROVIDER: ollama\n  OTHER: none\n") == []


def test_an_llm_key_secret_inside_a_run_line_is_found(tmp_path):
    found = _findings(tmp_path, "jobs:\n  t:\n    steps:\n      - run: echo ${{ secrets.MY_API_KEY }}\n")
    assert found == ["w.yml: jobs.t.steps[0].run references secrets.MY_API_KEY"]


def test_the_github_token_passes(tmp_path):
    assert _findings(tmp_path, "env:\n  T: ${{ secrets.GITHUB_TOKEN }}\n") == []


def test_this_repositorys_workflows_pass():
    assert ci_guard.check(REPO / ".github" / "workflows") == []
