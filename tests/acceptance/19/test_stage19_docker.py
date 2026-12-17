"""Stage 19 in Docker: EC11 (both example scripts exit 0 in a throwaway stack's `script-runner`)
and EC12's Linux docker-group branch run for real (the installer as a non-root user in a
container with the docker CLI and a root-owned dummy socket, never the host's socket).

Opt-in Docker tier (a throwaway stack, never the owner's; images built from this stage's code;
the examples reach RCSB through the stack's downloader):

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/19/test_stage19_docker.py -m docker -p no:cacheprovider
"""

from __future__ import annotations

import pytest
from stage19_support import DID_NOT_START, DOCKER_GROUP, USERMOD

from tests import harness

pytestmark = [pytest.mark.docker, pytest.mark.acceptance]


@pytest.mark.parametrize("script", ["example_complete_workflow.py", "example_prepare_ligand.py"])
def test_the_example_script_exits_0_in_a_throwaway_stack(throwaway_stack, script):
    """EC11: "Both example scripts exit 0 in a throwaway stack's `script-runner`"."""
    done = harness.run_example(throwaway_stack, script)

    assert done.returncode == 0, f"{script} exited {done.returncode}:\n{done.stdout}\n{done.stderr}"


def test_the_installer_names_the_docker_group_for_a_user_the_socket_refuses():
    """EC12 / EC2 for real, and the real-data example: a non-root user whose `docker info` is
    refused by a root-owned socket gets the docker-group message and exit 1 within seconds (the
    harness kills a run that reaches the 60-second wait)."""
    done = harness.run_installer_in_container()

    output = done.stdout + done.stderr
    assert done.returncode == 1, f"exit {done.returncode}:\n{output}"
    assert DOCKER_GROUP in output.lower() and USERMOD in output, output
    assert DID_NOT_START not in output.lower(), output
