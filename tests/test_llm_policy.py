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
    assert policy.health_check_timeout_seconds == on_disk["health_check_timeout_seconds"]
    assert policy.local_health_check_timeout_seconds == on_disk["local_health_check_timeout_seconds"]
    assert policy.model_list_timeout_seconds == on_disk["model_list_timeout_seconds"]
    assert policy.model_pull_timeout_seconds == on_disk["model_pull_timeout_seconds"]


def test_the_adapters_take_their_inline_timeouts_from_the_policy(monkeypatch):
    from unittest import mock

    from services.llm_orchestrator import llm_adapters

    chosen = llm_policy.Policy(temperature=0, provider_http_timeout_seconds=1,
                               pose_conversion_floor_seconds=0, pose_conversion_seconds_per_pose=0,
                               health_check_timeout_seconds=11, local_health_check_timeout_seconds=12,
                               model_list_timeout_seconds=13, model_pull_timeout_seconds=14)
    monkeypatch.setattr(llm_adapters, "policy", lambda: chosen)
    with mock.patch("services.llm_orchestrator.llm_adapters.requests.Session.get") as get:
        get.side_effect = llm_adapters.requests.ConnectionError("down")
        llm_adapters.OpenAIAdapter(api_key="k").check_health()
        llm_adapters.OllamaAdapter().check_health()
        timeouts = [call.kwargs["timeout"] for call in get.call_args_list]
    with mock.patch("services.llm_orchestrator.llm_adapters.requests.get") as get:
        get.side_effect = llm_adapters.requests.ConnectionError("down")
        llm_adapters.list_ollama_models("http://ollama.invalid")
        timeouts.append(get.call_args.kwargs["timeout"])
    with mock.patch("services.llm_orchestrator.llm_adapters.requests.post") as post:
        post.side_effect = llm_adapters.requests.ConnectionError("down")
        with pytest.raises(llm_adapters.LLMTransportError):
            llm_adapters.pull_ollama_model("http://ollama.invalid", "m")
        timeouts.append(post.call_args.kwargs["timeout"])

    assert timeouts == [11, 12, 13, 14]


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


def _write(tmp_path, data):
    path = tmp_path / "policy_x.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


GOOD = {"temperature": 0, "provider_http_timeout_seconds": 0, "health_check_timeout_seconds": 0,
        "local_health_check_timeout_seconds": 0, "model_list_timeout_seconds": 0,
        "model_pull_timeout_seconds": 0,
        "pose_conversion_timeout": {"floor_seconds": 0, "seconds_per_pose": 0}}


def test_every_value_may_be_zero(tmp_path):
    policy = llm_policy.load(_write(tmp_path, GOOD))

    assert (policy.temperature, policy.provider_http_timeout_seconds,
            policy.pose_conversion_floor_seconds, policy.pose_conversion_seconds_per_pose) == (0, 0, 0, 0)


@pytest.mark.parametrize("where, key", [(None, "temperature"), (None, "provider_http_timeout_seconds"),
                                        ("pose_conversion_timeout", "floor_seconds"),
                                        ("pose_conversion_timeout", "seconds_per_pose")])
@pytest.mark.parametrize("value", [-0.5, True, "1", None])
def test_each_value_must_be_a_number_of_at_least_zero_and_the_refusal_names_file_and_key(tmp_path, where, key, value):
    data = json.loads(json.dumps(GOOD))
    (data[where] if where else data)[key] = value

    with pytest.raises(ValueError) as refused:
        llm_policy.load(_write(tmp_path, data))

    assert str(refused.value) == f"policy_x.json: {key!r} must be a number of at least 0, not {value!r}"


def test_an_unreadable_or_non_object_file_is_refused_by_name(tmp_path):
    path = tmp_path / "policy_x.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match=r"^policy_x\.json cannot be read: "):
        llm_policy.load(path)
    with pytest.raises(ValueError, match=r"^policy_x\.json: not a JSON object$"):
        llm_policy.load(_write(tmp_path, [1]))


def test_the_file_is_read_as_utf8(tmp_path):
    path = tmp_path / "policy_x.json"
    path.write_bytes(json.dumps({**GOOD, "note": "Ł"}, ensure_ascii=False).encode("utf-8"))

    assert llm_policy.load(path).temperature == 0
