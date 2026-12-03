"""tools/build_status_page.py: the standalone status page carries its data inline."""

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location("build_status_page_under_test", REPO / "tools" / "build_status_page.py")
build_status_page = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_status_page)

TEMPLATE = "<html><script>\nconst LABEL = {};\nrender(window.__STATUS__);\n</script></html>"


@pytest.fixture
def status_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(build_status_page, "TEMPLATE", tmp_path / "index.html")
    monkeypatch.setattr(build_status_page, "DATA", tmp_path / "status.json")
    monkeypatch.setattr(build_status_page, "OUTPUT", tmp_path / "status.html")
    (tmp_path / "index.html").write_text(TEMPLATE, encoding="utf-8")
    return tmp_path


def test_the_data_is_inlined_before_the_page_script(status_dir):
    (status_dir / "status.json").write_text(json.dumps({"stages": [{"id": "4"}]}), encoding="utf-8")

    out = build_status_page.build().read_text(encoding="utf-8")

    assert out.index("window.__STATUS__ = ") < out.index("const LABEL =")
    inlined = out.split("window.__STATUS__ = ", 1)[1].split(";\n", 1)[0]
    assert json.loads(inlined) == {"stages": [{"id": "4"}]}


def test_a_closing_script_tag_in_the_data_cannot_end_the_block(status_dir):
    (status_dir / "status.json").write_text(json.dumps({"note": "</script><b>"}), encoding="utf-8")

    out = build_status_page.build().read_text(encoding="utf-8")

    assert out.count("</script>") == TEMPLATE.count("</script>")
    inlined = out.split("window.__STATUS__ = ", 1)[1].split(";\n", 1)[0]
    assert json.loads(inlined) == {"note": "</script><b>"}


def test_malformed_data_fails_the_build_and_writes_nothing(status_dir):
    (status_dir / "status.json").write_text('{"stages": [', encoding="utf-8")

    with pytest.raises(json.JSONDecodeError):
        build_status_page.build()
    assert not (status_dir / "status.html").exists()


def test_a_template_without_the_anchor_is_refused(status_dir):
    (status_dir / "index.html").write_text("<html><script>render();</script></html>", encoding="utf-8")
    (status_dir / "status.json").write_text("{}", encoding="utf-8")

    with pytest.raises(SystemExit, match="const LABEL ="):
        build_status_page.build()
    assert not (status_dir / "status.html").exists()


def test_the_checked_in_page_and_data_build_together():
    """The real template still has the anchor and the real data parses."""
    template = build_status_page.TEMPLATE.read_text(encoding="utf-8")
    data = json.loads(build_status_page.DATA.read_text(encoding="utf-8"))

    assert build_status_page.ANCHOR in template
    assert {s["status"] for s in data["stages"]} <= {"done", "progress", "todo"}


def test_the_built_page_is_ignored_by_git():
    """A rebuilt status.html must never leave the working tree dirty before /plan-stage."""
    result = subprocess.run(
        ["git", "check-ignore", "-q", "docs/status/status.html"], cwd=REPO, check=False
    )
    assert result.returncode == 0
