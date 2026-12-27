"""Stage 8, the CLI's startup and output (R0-34, R0-88, R0-89): EC6, EC9 and EC10.

Hermetic. `main()` runs in-process with `sys.argv`, the environment and `capsys`, its tool
services built through `harness.cli_tools` on a Tool fake; building an LLM client, `input()` and
the orchestrator fail the test if reached. Import-time logging, the tool services' logging and the
cp1250 pipe run in a fresh `python` subprocess (no socket, no Docker, `__pycache__` only), because
the test process's own root logger already carries pytest's handlers; a server is built there by
`harness.tool_server`, and a service's `main()` gets `harness.service_env()`.

    python3 -m pytest tests/acceptance/8/test_stage8_startup.py -p no:cacheprovider
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from unittest.mock import Mock

import pytest
from stage8_support import REPO, script

import nlp_orchestrator as cli
from tests import harness

pytestmark = pytest.mark.acceptance


@pytest.fixture
def guarded(monkeypatch, tmp_path):
    """An LLM is configured, so a client *would* be built; building one, asking a question or
    building the orchestrator fails the test. The tool services `main()` would build come from
    `harness.cli_tools` (a Tool fake), set before the orchestrator guard so the guard wins."""
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_MODEL", "gemma3:4b")
    monkeypatch.delenv("CLARIFICATION_MODE", raising=False)
    harness.cli_tools(monkeypatch, harness.fake_tools())
    monkeypatch.setattr(cli, "create_llm_client", Mock(side_effect=AssertionError("an LLM client was built")))
    monkeypatch.setattr(cli, "WorkflowOrchestrator", Mock(side_effect=AssertionError("an orchestrator was built")))
    script(monkeypatch)  # no answers: any input() fails the test
    return tmp_path


def _run_main(monkeypatch, output_dir, *argv):
    monkeypatch.setattr("sys.argv", ["nlp_orchestrator.py", "--output-dir", str(output_dir), *argv])
    try:
        return cli.main()
    except SystemExit as exc:  # argparse's exit
        return exc.code


def _lines(captured) -> list:
    return [line for line in (captured.out + captured.err).splitlines() if line.strip()]


def _python(code: str, *, cwd, env_extra=None, args=()):
    env = dict(os.environ)
    env.pop("CLARIFICATION_MODE", None)
    env["PYTHONPATH"] = str(REPO)
    env.update(env_extra or {})
    return subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code), *args],
        cwd=str(cwd), env=env, capture_output=True, timeout=180,
    )


# ---------------------------------------------------------------------------
# EC6: invalid local-file flags are reported at startup
# ---------------------------------------------------------------------------

def _inputs(tmp_path):
    good = tmp_path / "inputs"
    good.mkdir()
    (good / "receptor.pdb").write_text("ATOM\n")
    (good / "receptor.txt").write_text("ATOM\n")
    (good / "a.sdf").write_text("x\n$$$$\n")
    (good / "a.xyz").write_text("x\n")
    (good / "ligands").mkdir()
    (good / "ligands" / "b.sdf").write_text("x\n$$$$\n")
    return good


BAD_FLAGS = {
    "--protein-file missing": ("--protein-file", "missing.pdb"),
    "--protein-file wrong extension": ("--protein-file", "receptor.txt"),
    "--ligand-files missing": ("--ligand-files", "missing.sdf"),
    "--ligand-files wrong extension": ("--ligand-files", "a.xyz"),
    "--ligand-folder missing": ("--ligand-folder", "no_such_folder"),
    "--ligand-folder is a file": ("--ligand-folder", "a.sdf"),
}
MODES = {"single-command": ["Download 6lu7 and ATP, prepare and dock"], "--interactive": ["--interactive"]}


@pytest.mark.parametrize("mode", list(MODES))
@pytest.mark.parametrize("case", list(BAD_FLAGS))
def test_an_invalid_local_file_flag_is_one_message_and_exit_1(monkeypatch, capsys, guarded, case, mode):
    """EC6: "An invalid `--protein-file` …, `--ligand-files` entry … or `--ligand-folder` (not a
    directory) makes `main()` print one message naming the flag and the path and return 1. This
    happens before any LLM client is built, before any `input()` and before any Job folder exists,
    in single-command and `--interactive` mode alike." The defect this guards against
    (R0-34): an LLM client is built first, then the legacy clarification prompts forever."""
    inputs = _inputs(guarded)
    flag, name = BAD_FLAGS[case]
    path = str(inputs / name)
    output_dir = guarded / "out"

    rc = _run_main(monkeypatch, output_dir, flag, path, *MODES[mode])

    assert rc == 1
    lines = _lines(capsys.readouterr())
    assert len(lines) == 1, lines
    assert flag in lines[0] and path in lines[0]
    assert not output_dir.exists() or not any(output_dir.iterdir())


def test_one_bad_entry_among_good_ligand_files_is_the_one_named(monkeypatch, capsys, guarded):
    """EC6: a repeated `--ligand-files` with one bad entry names that entry only."""
    inputs = _inputs(guarded)
    good, bad = str(inputs / "a.sdf"), str(inputs / "gone.sdf")

    rc = _run_main(monkeypatch, guarded / "out", "--ligand-files", good, "--ligand-files", bad, "--interactive")

    assert rc == 1
    lines = _lines(capsys.readouterr())
    assert len(lines) == 1 and "--ligand-files" in lines[0] and bad in lines[0]
    assert good not in lines[0]


def test_valid_local_file_flags_pass_the_startup_check(monkeypatch, capsys, tmp_path):
    """EC6, the other side: valid flags (an upper-case `.PDB` too) are not refused; with no LLM
    configured, `main()` goes on to the no-LLM message."""
    inputs = _inputs(tmp_path)
    (inputs / "upper.PDB").write_text("ATOM\n")
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("CLARIFICATION_MODE", raising=False)
    monkeypatch.setattr(cli, "create_llm_client", Mock(side_effect=AssertionError("no client for 'none'")))
    harness.cli_tools(monkeypatch, harness.fake_tools())

    rc = _run_main(monkeypatch, tmp_path / "out", "--protein-file", str(inputs / "upper.PDB"),
                   "--ligand-files", str(inputs / "a.sdf"), "--ligand-folder", str(inputs / "ligands"),
                   "Download ATP, prepare and dock")

    assert rc == 1
    assert capsys.readouterr().out.strip() == cli.NO_LLM_MESSAGE


@pytest.mark.parametrize("path_name, kind, expected", [
    ("receptor.pdb", "protein", None),
    ("receptor.txt", "protein", "invalid"),
    ("missing.pdb", "protein", "invalid"),
    ("a.sdf", "ligand", None),
    ("a.xyz", "ligand", "invalid"),
    ("receptor.pdb", "ligand", "invalid"),
    ("", "protein", "missing"),
])
def test_validate_local_file_is_the_parsers_rule(tmp_path, path_name, kind, expected):
    """EC6 (design: `main()` uses `WorkflowParser`'s own file rule, made public as
    `validate_local_file(path, kind)`): None, "missing" or "invalid"."""
    from services.llm_orchestrator.workflow_parser import validate_local_file

    inputs = _inputs(tmp_path)
    path = str(inputs / path_name) if path_name else ""

    assert validate_local_file(path, kind) == expected


@pytest.mark.parametrize("path_name, expected", [
    ("ligands", None), ("a.sdf", "invalid"), ("no_such_folder", "invalid"), ("", "missing"),
])
def test_validate_local_folder(tmp_path, path_name, expected):
    """EC6 (design: "a folder check sits next to it"): None, "missing" or "invalid"."""
    from services.llm_orchestrator.workflow_parser import validate_local_folder

    inputs = _inputs(tmp_path)
    path = str(inputs / path_name) if path_name else ""

    assert validate_local_folder(path) == expected


# ---------------------------------------------------------------------------
# EC9: CLARIFICATION_MODE and logging
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mode", list(MODES))
def test_an_unknown_clarification_mode_exits_2_naming_it(monkeypatch, capsys, guarded, mode):
    """EC9: "An unknown `CLARIFICATION_MODE` makes `main()` exit 2 with a message naming
    `CLARIFICATION_MODE` and the value, before any LLM client is built." The defect this guards
    against (R0-88): it silently becomes hybrid."""
    monkeypatch.setenv("CLARIFICATION_MODE", "fancy")

    rc = _run_main(monkeypatch, guarded / "out", *MODES[mode])

    assert rc == 2
    captured = capsys.readouterr()
    text = captured.out + captured.err
    assert "CLARIFICATION_MODE" in text and "fancy" in text


@pytest.mark.parametrize("value", ["hybrid", "legacy"])
def test_a_known_clarification_mode_passes_the_startup_check(monkeypatch, capsys, tmp_path, value):
    """EC9, the other side: `hybrid` and `legacy` pass; with no LLM configured, `main()` goes on
    to the no-LLM message."""
    monkeypatch.setenv("CLARIFICATION_MODE", value)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.setattr(cli, "create_llm_client", Mock(side_effect=AssertionError("no client for 'none'")))
    harness.cli_tools(monkeypatch, harness.fake_tools())

    assert _run_main(monkeypatch, tmp_path / "out", "Download ATP") == 1
    assert capsys.readouterr().out.strip() == cli.NO_LLM_MESSAGE


def test_importing_the_cli_leaves_the_root_logger_alone(tmp_path):
    """EC9: "Importing `nlp_orchestrator` adds no handler to the root logger and leaves its level
    alone." Fresh interpreter, so nothing else configured logging first."""
    result = _python(
        """
        import logging
        root = logging.getLogger()
        handlers, level = list(root.handlers), root.level
        import nlp_orchestrator
        print("HANDLERS_ADDED", len(root.handlers) - len(handlers))
        print("LEVEL_KEPT", root.level == level)
        """,
        cwd=tmp_path,
    )

    out = result.stdout.decode("utf-8", "replace")
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    assert "HANDLERS_ADDED 0" in out
    assert "LEVEL_KEPT True" in out


def test_main_configures_the_cli_logging(tmp_path):
    """EC9: "`main()` configures logging": after `main()` runs (here `compare` with no folder,
    which configures logging before the subcommand), the root logger has a handler carrying the
    verbosity filter; `configure_cli_logging(debug=True)` sets DEBUG."""
    result = _python(
        """
        import logging, sys
        import nlp_orchestrator as cli
        sys.argv = ["nlp_orchestrator.py", "compare"]
        rc = cli.main()
        root = logging.getLogger()
        print("RC", rc)
        print("HANDLERS", len(root.handlers))
        print("FILTERED", any(isinstance(f, cli.VerbosityFilter) for h in root.handlers for f in h.filters))
        cli.configure_cli_logging(debug=True)
        print("DEBUG", root.level == logging.DEBUG)
        """,
        cwd=tmp_path,
    )

    out = result.stdout.decode("utf-8", "replace")
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    assert "RC 1" in out
    assert "HANDLERS 0" not in out and "HANDLERS " in out
    assert "FILTERED True" in out
    assert "DEBUG True" in out


def test_constructing_an_mcp_server_configures_no_logging(tmp_path):
    """EC9: "Constructing an `MCPServer` configures no logging." The defect this guards
    against (R0-88): `MCPServer.__init__` calls `basicConfig`. The RCSB downloader's
    server is built by `harness.tool_server` (no socket); the harness and the service module are imported first, so
    only the construction is measured."""
    result = _python(
        """
        import logging, sys
        from pathlib import Path
        import services.rcsb_downloader.server
        from tests import harness
        root = logging.getLogger()
        handlers, level = len(root.handlers), root.level
        harness.tool_server("rcsb_downloader", Path(sys.argv[1]))
        print("HANDLERS_ADDED", len(root.handlers) - handlers)
        print("LEVEL_KEPT", root.level == level)
        """,
        cwd=tmp_path, args=(str(tmp_path),),
    )

    out = result.stdout.decode("utf-8", "replace")
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    assert "HANDLERS_ADDED 0" in out
    assert "LEVEL_KEPT True" in out


SERVICES = {
    "rcsb_downloader": "RCSBDownloaderServer",
    "ligand_preparer": "LigandPreparerServer",
    "protein_preparer": "ProteinPreparerServer",
    "moldina_runner": "MoldinaRunnerServer",
}


@pytest.mark.parametrize("service", list(SERVICES))
def test_each_tool_services_main_configures_logging(tmp_path, service):
    """EC9: "each tool service's `main()` does" configure logging, in the format `MCPServer` used
    (`[<name>] …`). The server class is replaced by a stand-in that only records it was built,
    so nothing listens; the environment carries `harness.service_env()`, what a service's
    `main()` needs beyond the test's own."""
    result = _python(
        f"""
        import logging, sys
        import services.{service}.server as module
        class Stub:
            def __init__(self, *a, **k):
                print("BUILT")
            def run(self):
                print("RUN")
        setattr(module, "{SERVICES[service]}", Stub)
        sys.argv = ["server.py", "--port", "18999", "--cache-dir", sys.argv[1]]
        module.main()
        root = logging.getLogger()
        fmts = [getattr(h.formatter, "_fmt", "") or "" for h in root.handlers]
        print("FORMATS", fmts)
        print("NAMED", any(f.startswith("[{service}]") for f in fmts))
        print("LEVEL_INFO", root.level == logging.INFO)
        """,
        cwd=tmp_path, env_extra=harness.service_env(), args=(str(tmp_path / "cache"),),
    )

    out = result.stdout.decode("utf-8", "replace")
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    assert "BUILT" in out and "RUN" in out
    assert "NAMED True" in out, out
    assert "LEVEL_INFO True" in out


def test_configure_service_logging_uses_the_format_mcpserver_used(tmp_path):
    """EC9 (design: `common/mcp_bootstrap.configure_service_logging(name)` "keeps the same format"):
    `[<name>] %(asctime)s - %(levelname)s - %(message)s` at INFO."""
    result = _python(
        """
        import logging
        from common.mcp_bootstrap import configure_service_logging
        configure_service_logging("demo_service")
        root = logging.getLogger()
        print("FORMATS", [getattr(h.formatter, "_fmt", None) for h in root.handlers])
        print("LEVEL_INFO", root.level == logging.INFO)
        """,
        cwd=tmp_path,
    )

    out = result.stdout.decode("utf-8", "replace")
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    assert "'[demo_service] %(asctime)s - %(levelname)s - %(message)s'" in out
    assert "LEVEL_INFO True" in out


# ---------------------------------------------------------------------------
# EC10: output on a non-UTF-8 pipe, and `compare` parsed with argparse
# ---------------------------------------------------------------------------

def test_compare_on_a_cp1250_pipe_prints_its_error_line_and_exits_1(tmp_path):
    """EC10: "With stdout a cp1250 pipe (`PYTHONIOENCODING=cp1250`), `compare <missing folder>`
    prints its error line (emoji replaced) and exits 1 with no `UnicodeEncodeError`." The
    defect this guards against (R0-89): the `❌` raises `UnicodeEncodeError`."""
    missing = tmp_path / "missing_job_folder"
    env = dict(os.environ)
    env.pop("CLARIFICATION_MODE", None)
    env.update(PYTHONIOENCODING="cp1250")

    result = subprocess.run(
        [sys.executable, str(REPO / "nlp_orchestrator.py"), "compare", str(missing)],
        cwd=str(tmp_path), env=env, capture_output=True, timeout=180,
    )

    out = result.stdout.decode("cp1250")
    err = result.stderr.decode("cp1250", "replace")
    assert result.returncode == 1
    assert "UnicodeEncodeError" not in err and "Traceback" not in err
    error_lines = [line for line in out.splitlines() if "missing_job_folder" in line]
    assert len(error_lines) == 1, out
    assert "❌" not in error_lines[0] and error_lines[0].startswith("?")


def test_compare_help_prints_usage_and_exits_0_without_reading_a_folder(monkeypatch, capsys):
    """EC10: "`compare --help` prints usage and exits 0 without reading any folder." The defect
    this guards against (R0-89): `--help` is read as a Job folder."""
    monkeypatch.setattr(cli, "compare_jobs", Mock(side_effect=AssertionError("a folder was read")))
    monkeypatch.setattr("sys.argv", ["nlp_orchestrator.py", "compare", "--help"])

    try:
        rc = cli.main()
    except SystemExit as exc:
        rc = exc.code

    assert rc in (0, None)
    out = capsys.readouterr().out
    assert "usage: nlp_orchestrator.py compare" in out
    assert "JOB_DIR" in out


def test_compare_with_no_folder_prints_todays_usage_line_and_exits_1(monkeypatch, capsys):
    """EC10: "`compare` with no folder prints usage and exits 1 (as today)"."""
    monkeypatch.setattr(cli, "compare_jobs", Mock(side_effect=AssertionError("a folder was read")))
    monkeypatch.setattr("sys.argv", ["nlp_orchestrator.py", "compare"])

    assert cli.main() == 1
    assert "Usage: python nlp_orchestrator.py compare JOB_DIR [JOB_DIR ...]" in capsys.readouterr().out
