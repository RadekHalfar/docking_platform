"""tests/harness/images.py: what each helper asks Docker to do, with a recording runner in place
of `subprocess.run` (the host tier starts no real `docker`)."""

import json
import subprocess

from tests.harness import images


class Recorder:
    def __init__(self, stdout=""):
        self.stdout = stdout
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, stdout=self.stdout, stderr="")


def test_image_size_reads_the_size_docker_reports():
    runner = Recorder("123456\n")

    assert images.image_size("mcp-x:t", runner=runner) == 123456
    assert runner.calls == [["docker", "image", "inspect", "--format", "{{.Size}}", "mcp-x:t"]]


def test_run_in_image_runs_a_throwaway_container_without_network():
    runner = Recorder("out")

    done = images.run_in_image("mcp-x:t", "python", "-c", "print(1)", runner=runner)

    assert done.stdout == "out"
    assert runner.calls == [[
        "docker", "run", "--rm", "--network", "none", "--entrypoint", "python",
        "mcp-x:t", "-c", "print(1)",
    ]]


def test_installed_packages_reads_pip_list_as_json():
    runner = Recorder(json.dumps([{"name": "Flask", "version": "3.1.3"},
                                  {"name": "pytest", "version": "9.2.0"}]))

    assert images.installed_packages("mcp-x:t", runner=runner) == {"Flask": "3.1.3", "pytest": "9.2.0"}
    assert runner.calls[0][-5:] == ["mcp-x:t", "-m", "pip", "list", "--format=json"]
    assert "python" in runner.calls[0]


def test_which_maps_a_missing_program_to_none():
    runner = Recorder("gcc=\ncurl=/usr/bin/curl\n")

    assert images.which("mcp-x:t", "gcc", "curl", runner=runner) == {"gcc": None, "curl": "/usr/bin/curl"}
    argv = runner.calls[0]
    assert argv[argv.index("mcp-x:t") - 1] == "sh"
    assert argv[-2:] == ["gcc", "curl"]


def test_image_inputs_are_repository_paths():
    inputs = images.image_inputs("mcp-docking-base")

    assert all(not p.is_absolute() for p in inputs)
    assert any(p.as_posix() == "docker/base.Dockerfile" for p in inputs)


def test_stack_of_names_the_tag_and_services_and_does_not_start_them():
    stack = images.stack_of("t18", "rcsb-downloader", "ui")

    assert stack.tag == "t18"
    assert stack.services == ("rcsb-downloader", "ui")
    assert stack.commands == []
