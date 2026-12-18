"""docker_build.sh's argument parsing: an option that takes a value, given last without one, stops
with a message and exit 1 instead of looping (`shift 2` with one argument left shifts nothing)."""
import pytest

from tests import docker_stub


def _bounded(tmp_path):
    """A wrapper that runs docker_build.sh under `timeout 20` where the shell has it: on Windows a
    timeout of the outer process leaves Git Bash's inner shell running, so a looping script must
    end itself. Elsewhere (no `timeout` on the stub's PATH) run_script's own timeout ends it."""
    script = (docker_stub.REPO / "docker_build.sh").as_posix()
    wrapper = tmp_path / "bounded.sh"
    wrapper.write_text(f'if command -v timeout >/dev/null; then exec timeout 20 "$BASH" "{script}" "$@"; fi\n'
                       f'exec "$BASH" "{script}" "$@"\n', encoding="utf-8", newline="\n")
    return str(wrapper)


@pytest.mark.parametrize("option", ["--service", "--tag"])
def test_an_option_missing_its_value_exits_1_and_says_which(tmp_path, option):
    log = docker_stub.write_stub(tmp_path / "bin")

    done = docker_stub.run_script(_bounded(tmp_path), ["--test", option], tmp_path / "bin", timeout=60)

    assert done.returncode == 1, done.stdout + done.stderr
    assert f"{option} needs a value" in done.stdout
    assert docker_stub.read_log(log) == []


def test_an_option_with_its_value_still_builds(tmp_path):
    log = docker_stub.write_stub(tmp_path / "bin")

    done = docker_stub.run_script(_bounded(tmp_path), ["--tag", "t1", "--service", "base"], tmp_path / "bin",
                                  timeout=90)

    assert done.returncode == 0, done.stdout + done.stderr
    builds = docker_stub.read_log(log)
    assert len(builds) == 1 and "mcp-docking-base:t1" in builds[0]["argv"], builds
