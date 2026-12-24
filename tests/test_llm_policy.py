"""The checked-in policy values the orchestrator's calls use (`services/llm_orchestrator/llm_policy.json`)."""

from __future__ import annotations

import json

import pytest

from services.llm_orchestrator import llm_policy


def test_the_policy_is_read_from_the_checked_in_file():
    on_disk = json.loads(llm_policy.POLICY_FILE.read_text(encoding="utf-8"))

    policy = llm_policy.load()

    assert policy.temperature == on_disk["temperature"]
    assert policy.provider_http_timeout_seconds == on_disk["provider_http_timeout_seconds"]


def test_the_pose_conversion_timeout_grows_with_the_poses_above_its_floor():
    policy = llm_policy.load()
    floor = policy.pose_conversion_floor_seconds

    assert policy.pose_conversion_timeout(0) == floor
    assert policy.pose_conversion_timeout(1000) == 1000 * policy.pose_conversion_seconds_per_pose


@pytest.mark.parametrize("broken", [{}, {"temperature": "hot"}, {"temperature": -1}])
def test_a_broken_policy_file_is_refused_by_name(tmp_path, broken):
    path = tmp_path / "llm_policy.json"
    path.write_text(json.dumps(broken), encoding="utf-8")

    with pytest.raises(ValueError, match="llm_policy.json"):
        llm_policy.load(path)
