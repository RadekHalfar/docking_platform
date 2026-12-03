"""The test and check workflows run on branch pushes only, so pushing a tag starts no run.

`git push --follow-tags` sends the branch and the stage's two tags at once. With an unfiltered
`on: push:` that started one run per workflow per ref, and the run for `stage-<id>-start` --
the commit where the frozen acceptance checks are committed and none of the stage's code is
built -- failed by design, leaving a permanently red entry in the Actions list for every stage.

Nothing is lost by not running on tags: the commit a stage tag points at is always also on the
branch, where both workflows have already run it.

`build-installer.yml` is the exception these checks protect: it releases on a `v*` tag and must
keep its tag trigger.
"""

from pathlib import Path
from typing import Any, Dict

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"

#: The workflows that run the suite and the checks, on branches only.
BRANCH_ONLY = ("tests.yml", "ci.yml")


def _triggers(name: str) -> Dict[str, Any]:
    """One workflow's `on:` block as a mapping of event name to its filters.

    YAML 1.1 reads a bare `on` key as the boolean true, so the key is looked up both ways. A
    short form (`on: [push, pull_request]`, or `on: push`) names events without filters, and is
    normalised to a mapping with `None` for each.
    """
    document = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    block = document.get("on", document.get(True))
    if isinstance(block, dict):
        return block
    if isinstance(block, list):
        return {event: None for event in block}
    return {block: None}


@pytest.mark.parametrize("name", BRANCH_ONLY)
def test_the_push_trigger_names_branches(name: str) -> None:
    push = _triggers(name).get("push")
    assert isinstance(push, dict), f"{name}: `on.push` has no filters, so a tag push runs it"
    assert push.get("branches"), f"{name}: `on.push` does not restrict the branches it runs on"


@pytest.mark.parametrize("name", BRANCH_ONLY)
def test_the_push_trigger_names_no_tags(name: str) -> None:
    push = _triggers(name).get("push") or {}
    assert "tags" not in push, f"{name}: `on.push.tags` would run this workflow on a tag push"


@pytest.mark.parametrize("name", BRANCH_ONLY)
def test_a_pull_request_still_runs_it(name: str) -> None:
    assert "pull_request" in _triggers(name), f"{name}: no longer runs on a pull request"


def test_the_installer_workflow_keeps_its_version_tag_trigger() -> None:
    """The one workflow a tag push should start: it builds the release executables."""
    push = _triggers("build-installer.yml").get("push") or {}
    assert push.get("tags") == ["v*"]
