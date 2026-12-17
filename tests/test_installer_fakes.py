"""tests/installer_fakes.py: the fake clock, URL table and module stand-ins of the installer
world."""

import subprocess
import urllib.error
import urllib.request

import pytest

from tests.installer_fakes import Proxy, World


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
    modules = world.modules({"subprocess": subprocess, "shutil": __import__("shutil"),
                             "time": __import__("time"), "urllib": urllib,
                             "platform": __import__("platform"), "webbrowser": __import__("webbrowser")})
    fake = modules["subprocess"]

    fake.run(["a"])
    fake.Popen(["b"])
    fake.call(["c"])
    fake.check_call(["d"])
    out = fake.check_output(["e"])

    assert [c[0] for c in calls] == [["a"], ["b"], ["c"], ["d"], ["e"]] and out == "out"
    assert calls[3][1]["check"] is True
    assert fake.CalledProcessError is subprocess.CalledProcessError
    assert modules["platform"].machine() == "x86_64"
    assert modules["shutil"].which("docker") is None
    assert modules["webbrowser"].open("http://x") is True


def test_the_world_makes_its_folders(tmp_path):
    world, _ = _world(tmp_path)

    assert world.temp_dir.is_dir() and world.program_files.is_dir()


def test_a_proxy_overrides_some_names_and_passes_the_rest():
    proxy = Proxy(subprocess, run="fake")

    assert proxy.run == "fake" and proxy.PIPE == subprocess.PIPE
