"""tests/installer_fakes.py: the installer world as a host -- its fake clock, URL table,
processes and the machine it says it runs on."""

import os
import subprocess
import urllib.error
import urllib.request

import pytest

from tests.installer_fakes import World


def _world(tmp_path, **kwargs):
    calls = []

    def run(args, **kw):
        calls.append((list(args), kw))
        return subprocess.CompletedProcess(args, 0, "out", "")

    defaults = dict(os_name="linux", machine="x86_64", run=run, which=lambda name: None, downloads={})
    defaults.update(kwargs)
    return World(tmp_path, **defaults), calls


def test_the_clock_moves_only_when_slept(tmp_path):
    world, _ = _world(tmp_path)
    start = world.time()

    world.sleep(2)
    world.sleep(58)

    assert world.waited == 60 and world.time() == start + 60


def test_a_known_url_answers_its_bytes_with_or_without_a_trailing_slash(tmp_path):
    world, _ = _world(tmp_path, downloads={"https://get.docker.com/": b"#!/bin/sh\n"})

    with world.urlopen("https://get.docker.com") as response:
        assert response.read() == b"#!/bin/sh\n" and response.status == 200
    target = tmp_path / "x"
    world.urlretrieve("https://get.docker.com/", target)

    assert target.read_bytes() == b"#!/bin/sh\n"
    assert world.fetched == ["https://get.docker.com", "https://get.docker.com/"]


def test_an_unknown_url_is_unreachable_and_still_recorded(tmp_path):
    world, _ = _world(tmp_path)

    with pytest.raises(urllib.error.URLError):
        world.urlopen(urllib.request.Request("https://example.org/a"))
    assert world.fetched == ["https://example.org/a"]


def test_every_way_of_starting_a_process_goes_to_run(tmp_path):
    world, calls = _world(tmp_path)

    world.run(["a"])
    world.popen(["b"])
    world.call(["c"])
    world.check_call(["d"])
    out = world.check_output(["e"])

    assert [c[0] for c in calls] == [["a"], ["b"], ["c"], ["d"], ["e"]] and out == "out"
    assert calls[3][1]["check"] is True


@pytest.mark.parametrize("os_name, system", [("linux", "Linux"), ("mac", "Darwin"),
                                             ("windows", "Windows")])
def test_the_world_answers_for_the_machine_it_stands_for(tmp_path, os_name, system):
    world, _ = _world(tmp_path, os_name=os_name, machine="arm64")

    assert world.system() == system
    assert world.machine() == "arm64"
    assert world.getenv("ProgramFiles") == str(world.program_files)
    assert world.getenv("NOTHING_SET", "fallback") == "fallback"


@pytest.mark.parametrize("wsl, named", [(True, True), (False, False)])
def test_only_a_wsl_world_names_microsoft_in_its_kernel_release(tmp_path, wsl, named):
    world, _ = _world(tmp_path, wsl=wsl)

    assert ("microsoft" in world.release().lower()) is named


def test_each_temp_folder_is_a_fresh_one_under_the_worlds_own(tmp_path):
    world, _ = _world(tmp_path)

    first = world.make_temp_dir("docking-docker-")
    second = world.make_temp_dir("docking-docker-")

    assert first.is_dir() and second.is_dir() and first != second
    assert world.temp_dir in first.parents and world.temp_dir in second.parents


def test_the_world_registers_itself_as_the_installers_host(tmp_path):
    """The frozen checks call `main([...])` with no host, so a world must be the one it finds."""
    from installer import install

    world, _ = _world(tmp_path)
    try:
        assert install.current_host() is world
    finally:
        install.use_host(None)
    assert install.current_host() is not world


def test_the_world_makes_its_folders(tmp_path):
    world, _ = _world(tmp_path)

    assert world.temp_dir.is_dir() and world.program_files.is_dir()


def test_the_browser_is_recorded_rather_than_opened(tmp_path):
    world, _ = _world(tmp_path)

    world.open_browser("http://localhost:3000")

    assert world.opened == ["http://localhost:3000"]


@pytest.mark.skipif(os.name != "posix", reason="folder modes are POSIX's")
def test_a_temp_folder_is_fresh_and_private_like_the_real_hosts(tmp_path, umask_022):
    world, _ = _world(tmp_path)

    first, second = world.make_temp_dir("x-"), world.make_temp_dir("x-")

    assert first != second
    assert [folder.stat().st_mode & 0o777 for folder in (first, second)] == [0o700, 0o700]
