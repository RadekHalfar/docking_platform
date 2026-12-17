"""Stage 19b, EC4: the literals R0-50, R0-51 and R0-94 name.

Host tier, tracked files only. The text checks read every tracked text file outside the places
history may stay (`.scratch/`, `docs/reviews/`, `docs/archive/`, `docs/stages/`, `docs/plan.md`,
`docs/devlog.md`), the frozen spec folders, the playbook's template files and vendored code.

    python3 -m pytest tests/acceptance/19b/test_stage19b_literals.py -p no:cacheprovider
"""

from __future__ import annotations

import re

import pytest
from stage19b_support import REPO, relative, text_files, tracker_statuses

pytestmark = pytest.mark.acceptance


def _lines_matching(pattern) -> list:
    found = []
    for path, text in text_files():
        for number, line in enumerate(text.splitlines(), 1):
            if pattern.search(line):
                found.append(f"{relative(path)}:{number}: {line.strip()}")
    return found


def test_no_docker_compose_v1_command():
    """EC4: "no `docker-compose ` command outside a file name" (the compose file's comments, the
    build scripts' echo lines; `docker-compose.yml` as a file name stays)."""
    found = _lines_matching(re.compile(r"docker-compose "))

    assert found == [], "\n".join(found)


def test_every_changelog_reference_points_into_the_archive():
    """EC4 (R0-51): "no `CHANGELOG.md` reference without `docs/archive/`" (a relative link from
    `docs/` reading `archive/CHANGELOG.md` points at the same file)."""
    found = []
    for path, text in text_files():
        for number, line in enumerate(text.splitlines(), 1):
            for match in re.finditer(r"(\S*?)CHANGELOG\.md", line):
                if not match.group(1).endswith("archive/"):
                    found.append(f"{relative(path)}:{number}: {line.strip()}")

    assert found == [], "\n".join(found)
    assert (REPO / "docs" / "archive" / "CHANGELOG.md").is_file()


def test_moldina_is_not_said_to_be_compiled_from_source():
    """EC4: no "compiled from source" for Moldina (the binary is checked in, `Moldina/moldina`)."""
    found = []
    for path, text in text_files():
        lines = text.splitlines()
        for index, line in enumerate(lines):
            if re.search(r"compiled from source", line, re.IGNORECASE):
                window = " ".join(lines[max(0, index - 3): index + 1])
                if re.search(r"moldina", window + " " + path.name, re.IGNORECASE):
                    found.append(f"{relative(path)}:{index + 1}: {line.strip()}")

    assert found == [], "\n".join(found)


def test_the_formats_bullet_names_the_download_format_dict():
    """EC4 (R0-50): "the `formats` bullet names `protein` and `ligand`" in
    `docs/LLM_ORCHESTRATION.md` (the Workflow's `formats` is the RCSB download dict)."""
    text = (REPO / "docs" / "LLM_ORCHESTRATION.md").read_text(encoding="utf-8")
    bullets = [line for line in text.splitlines() if re.match(r"\s*[-*]\s+`formats`", line)]

    assert bullets, "docs/LLM_ORCHESTRATION.md has no `formats` bullet"
    assert any("protein" in b and "ligand" in b for b in bullets), "\n".join(bullets)


def test_installation_md_names_where_the_installer_build_leaves_the_binary():
    """EC4 (R0-94, D-05): "`docs/INSTALLATION.md` names `installer/dist`" (where
    `installer/build.sh` writes the binary)."""
    text = (REPO / "docs" / "INSTALLATION.md").read_text(encoding="utf-8")

    assert "installer/dist" in text


def test_triage_labels_lists_every_status_value_the_tracker_uses():
    """EC4 (R0-94): "`docs/agents/triage-labels.md` exists and lists every `Status:` value the
    tracker's issues use". A value is the leading term of an issue's first `Status:` line
    (`open`, `fixed`, `partly fixed`, `ready-for-human` ...), without its note."""
    labels = REPO / "docs" / "agents" / "triage-labels.md"
    statuses = tracker_statuses()

    assert statuses, "no tracker issue with a Status: line was found"
    assert labels.is_file(), "docs/agents/triage-labels.md does not exist"
    text = labels.read_text(encoding="utf-8")
    missing = sorted({value for value in statuses.values()
                      if not re.search(rf"(?<![\w-]){re.escape(value)}(?![\w-])", text, re.IGNORECASE)})
    assert missing == [], f"triage-labels.md does not list: {missing}"


def test_the_status_reader_takes_the_leading_term():
    """Guard for the check above: the value is the term, not its note."""
    statuses = set(tracker_statuses().values())

    assert "open" in statuses, statuses
    assert all(not re.search(r"[(:]|\d", value) for value in statuses), statuses
