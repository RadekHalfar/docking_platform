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


# Paid providers and LLM keys written in other forms.

def test_a_paid_provider_set_inside_a_run_line_is_found(tmp_path):
    found = _findings(tmp_path, "jobs:\n  t:\n    steps:\n      - run: LLM_PROVIDER=openai python -m pytest\n")
    assert found == ["w.yml: jobs.t.steps[0].run sets LLM_PROVIDER=openai (only none or ollama in CI)"]


def test_a_provider_passed_to_docker_with_e_is_found(tmp_path):
    assert _findings(tmp_path, "jobs:\n  t:\n    steps:\n      - run: docker run -e LLM_PROVIDER=anthropic img\n")


def test_a_local_provider_inside_a_run_line_passes(tmp_path):
    assert _findings(tmp_path, "jobs:\n  t:\n    steps:\n      - run: LLM_PROVIDER=none python -m pytest\n") == []


def test_an_llm_variable_bound_to_any_secret_is_found(tmp_path):
    found = _findings(tmp_path, "env:\n  LLM_API_KEY: ${{ secrets.MODEL_TOKEN }}\n")
    assert found == ["w.yml: env.LLM_API_KEY is bound to a secret or variable"]


def test_an_llm_variable_bound_to_a_repository_variable_is_found(tmp_path):
    assert _findings(tmp_path, "env:\n  LLM_API_KEY: ${{ vars.KEY }}\n")


def test_allow_paid_llm_is_found_as_a_key_and_in_a_run_line(tmp_path):
    assert _findings(tmp_path, "env:\n  ALLOW_PAID_LLM: '1'\n")
    assert _findings(tmp_path, "jobs:\n  t:\n    steps:\n      - run: ALLOW_PAID_LLM=1 python -m pytest\n")


def test_a_provider_named_secret_is_found(tmp_path):
    for name in ("GROQ_TOKEN", "MISTRAL", "GEMINI_KEY", "LLM_TOKEN", "METACENTRUM_TOKEN"):
        assert _findings(tmp_path, f"env:\n  X: ${{{{ secrets.{name} }}}}\n"), name


def test_an_unrelated_secret_still_passes(tmp_path):
    assert _findings(tmp_path, "env:\n  CODECOV: ${{ secrets.CODECOV_UPLOAD }}\n") == []
