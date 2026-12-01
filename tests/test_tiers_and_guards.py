"""The suite's own pytest plugin: opt-in tier selection, the default-tier guards, --fail-on-skip.

Each test runs an inner pytest session through ``pytester`` with the repo's ``pytest.ini``
markers and ``tests.conftest`` loaded as a plugin, so the hooks are observed as a user sees them.
"""

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

PROBE = """
import pytest

def test_plain():
    assert True

@pytest.mark.slow
def test_slow():
    assert True

@pytest.mark.integration
def test_integration():
    assert True

@pytest.mark.validation
def test_validation():
    assert True

@pytest.mark.docker
def test_docker():
    assert True

@pytest.mark.image
def test_image():
    assert True
"""


@pytest.fixture
def inner(pytester):
    """An inner project with the repo's ini and the suite plugin."""
    pytester.makeini((REPO / "pytest.ini").read_text(encoding="utf-8"))
    pytester.makeconftest("pytest_plugins = ['tests.conftest']")
    return pytester


def _passed(rec) -> set[str]:
    return {r.nodeid.split("::")[-1] for r in rec.getreports("pytest_runtest_logreport")
            if r.when == "call" and r.passed}


def _run(pytester, *args):
    return pytester.inline_run(*args)


class TestOptInSelection:
    @pytest.mark.parametrize(
        "args, expected",
        [
            ((), {"test_plain", "test_slow"}),
            (("-m", "not integration"), {"test_plain", "test_slow"}),
            (("-m", "not slow"), {"test_plain"}),
            (("-m", "integration"), {"test_integration"}),
            (("-m", "validation"), {"test_validation"}),
            (("-m", "docker"), {"test_docker"}),
            (("-m", "image"), {"test_image"}),
            (("-m", "docker or image"), {"test_docker", "test_image"}),
            (("-k", "test_docker or test_plain"), {"test_plain"}),
        ],
    )
    def test_an_opt_in_test_runs_only_when_its_tier_is_named_in_m(self, inner, args, expected):
        inner.makepyfile(test_probe=PROBE)
        result = _run(inner, *args)
        assert _passed(result) == expected

    def test_deselected_opt_in_tests_are_reported_as_deselected_not_skipped(self, inner):
        inner.makepyfile(test_probe=PROBE)
        result = _run(inner)
        assert len(result.getcalls("pytest_deselected")[0].items) == 4
        assert not result.listoutcomes()[1]  # nothing skipped
