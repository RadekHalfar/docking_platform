"""tools/stack_harness.py through its runner seam (no Docker): naming, commands, teardown."""

import os
import subprocess

import pytest

# Imported as a module, not by file path: mutation testing only matches mutants when the tests
# import the same module path mutmut mutates (`tools.stack_harness`).
from tools import stack_harness as harness

PROJECT = "dockingtest-0000beef"


class Runner:
    """Answers each command from `replies` (matched by a substring of the joined argv)."""

    def __init__(self, replies=None):
        self.calls = []
        self.replies = replies or {}

    def __call__(self, argv, **kwargs):
        argv = [str(a) for a in argv]
        self.calls.append(argv)
        joined = " ".join(argv)
        for needle, (code, out) in self.replies.items():
            if needle in joined:
                return subprocess.CompletedProcess(argv, code, stdout=out, stderr="")
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")


def _stack(runner, **kwargs):
    return harness.ThrowawayStack(project=PROJECT, runner=runner, **kwargs)


def test_every_command_names_the_project_and_both_compose_files():
    runner = Runner({" ps ": (0, "")})
    stack = _stack(runner)
    stack.up()
    stack.health("rcsb-downloader")
    stack.down()
    for argv in runner.calls:
        assert argv[:4] == ["docker", "compose", "-p", PROJECT]
        assert "docker/compose.harness.yml" in " ".join(argv).replace("\\", "/")


def test_up_starts_only_the_requested_services_without_building_and_waits():
    runner = Runner()
    _stack(runner, services=("rcsb-downloader",)).up()
    up = runner.calls[-1]
    assert up[-5:] == ["up", "-d", "--no-build", "--wait", "rcsb-downloader"]


def test_up_passes_the_image_tag_to_compose():
    runner = Runner()
    seen = {}

    def capture(argv, **kwargs):
        seen.update(kwargs.get("env") or {})
        return runner(argv, **kwargs)

    harness.ThrowawayStack(project=PROJECT, tag="stage1", runner=capture).up()
    assert seen["DOCKING_IMAGE_TAG"] == "stage1"


def test_up_refuses_a_project_that_already_has_containers():
    runner = Runner({" ps -aq": (0, "abc123\n")})
    with pytest.raises(RuntimeError, match=PROJECT):
        _stack(runner).up()
    assert not any("up" in argv for argv in runner.calls)


def test_a_failed_up_tears_down_what_it_started():
    runner = Runner({" up -d": (1, "")})
    with pytest.raises(RuntimeError):
        _stack(runner).up()
    assert "down" in runner.calls[-1]


def test_the_context_manager_runs_down_when_the_body_raises():
    runner = Runner()
    with pytest.raises(KeyError), _stack(runner):
        assert any("--wait" in argv for argv in runner.calls)
        raise KeyError("boom")
    assert runner.calls[-1][-3:] == ["down", "-v", "--remove-orphans"]


def test_a_failed_down_raises_naming_the_project():
    runner = Runner({" down ": (1, "volume in use")})
    with pytest.raises(RuntimeError, match=PROJECT):
        _stack(runner).down()


def test_a_failed_down_does_not_replace_the_bodys_exception(capsys):
    runner = Runner({" down ": (1, "volume in use")})
    with pytest.raises(KeyError), _stack(runner):
        raise KeyError("boom")
    assert PROJECT in capsys.readouterr().err


def test_a_timed_out_down_does_not_replace_the_bodys_exception(capsys):
    def runner(argv, **kwargs):
        if "down" in argv:
            raise subprocess.TimeoutExpired(argv, 600)
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    with pytest.raises(KeyError), _stack(runner):
        raise KeyError("boom")
    assert PROJECT in capsys.readouterr().err


def test_a_failed_up_keeps_its_own_error_when_the_teardown_fails_too():
    runner = Runner({" up -d": (1, "port taken"), " down ": (1, "volume in use")})
    with pytest.raises(RuntimeError, match="port taken"):
        _stack(runner).up()


def test_cli_down_exits_1_when_the_teardown_fails(capsys):
    runner = Runner({" down ": (1, "volume in use")})
    original = harness.ThrowawayStack.__init__

    def with_runner(self, *args, **kwargs):
        original(self, *args, **{**kwargs, "runner": runner})

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(harness.ThrowawayStack, "__init__", with_runner)
        code = harness.main(["down", "--project", PROJECT])
    assert code == 1
    assert PROJECT in capsys.readouterr().err


def test_url_reads_the_published_port():
    runner = Runner({" port ": (0, "127.0.0.1:49213\n")})
    assert _stack(runner).url("moldina-runner") == "http://127.0.0.1:49213"
    assert runner.calls[-1][-2:] == ["moldina-runner", "8004"]


def test_health_is_false_when_the_probe_fails():
    assert _stack(Runner({" exec ": (7, "")})).health("ui") is False


def test_running_services_come_from_compose_ps():
    runner = Runner({"--services": (0, "rcsb-downloader\nmoldina-runner\n")})
    assert _stack(runner).running_services() == ["rcsb-downloader", "moldina-runner"]


def test_project_services_include_stopped_ones():
    runner = Runner({"ps -a --services": (0, "rcsb-downloader\nmoldina-runner\n")})
    assert _stack(runner).project_services() == ["rcsb-downloader", "moldina-runner"]


def test_cli_health_reports_a_stopped_service_and_exits_1(capsys):
    """A service the project created but that no longer runs is not healthy: health must not
    report the stack from the services that still run."""
    replies = {"ps -a --services": (0, "rcsb-downloader\nmoldina-runner\n"),
               "--status running": (0, "rcsb-downloader\n")}
    runner = Runner(replies)
    original = harness.ThrowawayStack.__init__

    def with_runner(self, *args, **kwargs):
        original(self, *args, **{**kwargs, "runner": runner})

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(harness.ThrowawayStack, "__init__", with_runner)
        code = harness.main(["health", "--project", PROJECT])
    out = capsys.readouterr().out
    assert code == 1
    assert "rcsb-downloader: healthy" in out
    assert "moldina-runner: UNHEALTHY (not running)" in out


def test_cli_health_exits_1_when_a_running_service_fails_its_probe(capsys):
    replies = {"ps -a --services": (0, "rcsb-downloader\n"),
               "--status running": (0, "rcsb-downloader\n"),
               " exec ": (7, "")}
    runner = Runner(replies)
    original = harness.ThrowawayStack.__init__

    def with_runner(self, *args, **kwargs):
        original(self, *args, **{**kwargs, "runner": runner})

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(harness.ThrowawayStack, "__init__", with_runner)
        code = harness.main(["health", "--project", PROJECT])
    assert code == 1
    assert capsys.readouterr().out == "rcsb-downloader: UNHEALTHY\n"


def test_cli_health_exits_0_when_every_created_service_runs_healthy(capsys):
    replies = {"ps -a --services": (0, "rcsb-downloader\n"),
               "--status running": (0, "rcsb-downloader\n")}
    runner = Runner(replies)
    original = harness.ThrowawayStack.__init__

    def with_runner(self, *args, **kwargs):
        original(self, *args, **{**kwargs, "runner": runner})

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(harness.ThrowawayStack, "__init__", with_runner)
        code = harness.main(["health", "--project", PROJECT])
    assert code == 0
    assert capsys.readouterr().out == "rcsb-downloader: healthy\n"


@pytest.mark.parametrize("name", ["docking_platform", "dockingtest", "xdockingtest-1"])
def test_a_name_without_the_prefix_is_refused(name):
    with pytest.raises(ValueError):
        harness.ThrowawayStack(project=name, runner=Runner())


def test_an_unknown_service_is_refused():
    with pytest.raises(ValueError):
        _stack(Runner(), services=("ollama",))


def test_run_starts_a_one_off_container_in_the_project_with_extra_env():
    runner = Runner({" run ": (0, "ok\n")})
    result = _stack(runner).run("script-runner", "python", "-V", env={"A": "1"})
    assert result.stdout == "ok\n"
    assert runner.calls[-1][-9:] == ["run", "--rm", "--no-deps", "-T", "-e", "A=1", "script-runner", "python", "-V"]


def test_run_mounts_extra_volumes_before_the_service_name():
    """The redocking tier mounts a host folder into the one-off container, so the report it
    writes survives the project's teardown (`-v` only reaches compose before the service)."""
    runner = Runner({" run ": (0, "")})
    _stack(runner).run("chem-runner", "python", "-V", volumes=("/host/out:/report",))

    assert runner.calls[-1][-9:] == [
        "run", "--rm", "--no-deps", "-T", "-v", "/host/out:/report", "chem-runner", "python", "-V",
    ]


def test_run_keeps_both_the_env_and_every_volume():
    """Two mounts and an environment variable at once: the mounts are added to what is already
    there, not put in its place."""
    runner = Runner({" run ": (0, "")})
    _stack(runner).run("chem-runner", "python", "-V", env={"A": "1"},
                       volumes=("/host/out:/report", "/host/in:/data:ro"))

    assert runner.calls[-1][-13:] == [
        "run", "--rm", "--no-deps", "-T", "-e", "A=1",
        "-v", "/host/out:/report", "-v", "/host/in:/data:ro",
        "chem-runner", "python", "-V",
    ]


def test_the_owner_snapshot_lists_only_mcp_prefixed_containers_with_id_and_start():
    runner = Runner({
        "ps -a": (0, "mcp-ui\nother-mcp-x\nmcp-llm\n"),
        "inspect": (0, "/mcp-ui abc 2026-12-01T08:07:05Z\n/mcp-llm def 2026-12-01T08:07:06Z\n"),
    })
    assert harness.owner_containers(runner=runner) == {
        "mcp-ui": "abc 2026-12-01T08:07:05Z", "mcp-llm": "def 2026-12-01T08:07:06Z",
    }
    assert "other-mcp-x" not in runner.calls[-1]


def test_the_owner_snapshot_is_empty_without_owner_containers():
    assert harness.owner_containers(runner=Runner({"ps -a": (0, "")})) == {}


def test_tree_mtimes_cover_every_entry_and_skip_pycache(tmp_path):
    (tmp_path / "out" / "job" / "__pycache__").mkdir(parents=True)
    (tmp_path / "out" / "job" / "a.json").write_text("{}", encoding="utf-8")

    found = harness.tree_mtimes(tmp_path, "missing", "out")

    assert sorted(found) == ["out", "out/job", "out/job/a.json"]
    assert found["out"] == (tmp_path / "out").stat().st_mtime_ns
    assert found["out/job/a.json"] == (tmp_path / "out" / "job" / "a.json").stat().st_mtime_ns


def test_the_owner_snapshot_asks_docker_exactly_this():
    seen = []

    def runner(argv, **kwargs):
        seen.append((list(argv), kwargs))
        out = "mcp-ui\n" if "ps" in argv else "/mcp-ui abc 2026-12-01T08:07:05Z\n"
        return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")

    harness.owner_containers(runner=runner)

    assert [argv for argv, _ in seen] == [
        ["docker", "ps", "-a", "--filter", "name=mcp-", "--format", "{{.Names}}"],
        ["docker", "inspect", "--format", "{{.Name}} {{.Id}} {{.State.StartedAt}}", "mcp-ui"],
    ]
    assert all(kw == {"capture_output": True, "text": True, "timeout": 120} for _, kw in seen)


@pytest.mark.docker
def test_no_throwaway_service_inherits_an_llm_provider_or_key_from_the_env_file(tmp_path):
    """The repository's `.env` may name a paid provider and its key; a throwaway stack must not
    pass either to any service (a run that needs an LLM passes the local one with `-e`).
    `docker compose config` renders the stack without starting anything."""
    import json

    env_file = tmp_path / "paid.env"
    env_file.write_text("LLM_PROVIDER=openai\nLLM_MODEL=gpt-4o-mini\nLLM_API_KEY=sk-test-not-a-key\n")
    argv = ["docker", "compose", "-p", PROJECT, "--env-file", str(env_file)]
    for file in harness.COMPOSE_FILES:
        argv += ["-f", str(harness.REPO / file)]
    argv += ["--profile", "*", "config", "--format", "json"]
    env = {**os.environ, "MCP_SHARED_SECRET": "s" * 64}  # compose refuses to render without one
    rendered = subprocess.run(argv, cwd=harness.REPO, env=env, capture_output=True, text=True, timeout=60,
                              check=True)

    services = json.loads(rendered.stdout)["services"]
    assert {"script-runner", "chem-runner", "ui"} <= set(services)
    leaks = {
        name: {k: v for k, v in (svc.get("environment") or {}).items()
               if (k == "LLM_API_KEY" and v) or (k == "LLM_PROVIDER" and v != "none")}
        for name, svc in services.items()
    }
    assert {name: found for name, found in leaks.items() if found} == {}


def test_a_containers_output_is_read_as_utf8_whatever_the_hosts_code_page():
    """A one-off container's output (an example script's emoji) is UTF-8; on Windows `text=True`
    alone decodes it with the ANSI code page and loses it."""
    seen = {}

    def capture(argv, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    harness.ThrowawayStack(project=PROJECT, runner=capture).run("script-runner", "python", "-V")
    assert (seen.get("encoding"), seen.get("errors")) == ("utf-8", "replace")


def test_compose_runs_from_the_repository_with_the_projects_tag_and_secret():
    seen = []

    def capture(argv, **kwargs):
        seen.append((list(argv), kwargs))
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    stack = harness.ThrowawayStack(project=PROJECT, tag="s19", runner=capture)
    stack.run("script-runner", "python", "-V")

    (argv, kwargs), = seen
    files = [str(harness.REPO / file) for file in harness.COMPOSE_FILES]
    assert argv[:4 + 2 * len(files)] == ["docker", "compose", "-p", PROJECT,
                                         *[x for f in files for x in ("-f", f)]]
    assert stack.commands == [argv]
    env = kwargs.pop("env")
    assert (env["DOCKING_IMAGE_TAG"], env["MCP_SHARED_SECRET"]) == ("s19", stack.secret)
    assert kwargs == {"cwd": str(harness.REPO), "capture_output": True, "text": True,
                      "encoding": "utf-8", "errors": "replace", "timeout": 3600}


def test_a_failed_checked_command_names_itself_and_the_error():
    runner = Runner({" port ": (1, "")})

    def failing(argv, **kwargs):
        result = runner(argv, **kwargs)
        return subprocess.CompletedProcess(argv, result.returncode, stdout="out", stderr="no such service")

    with pytest.raises(RuntimeError) as caught:
        _stack(failing).url("ui")

    assert str(caught.value) == f"`port ui 3000` failed for {PROJECT}: no such service"


def test_other_commands_time_out_after_300_seconds():
    seen = []

    def capture(argv, **kwargs):
        seen.append(kwargs["timeout"])
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    _stack(capture).running_services()

    assert seen == [300]
