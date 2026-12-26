"""The orchestrator's checked-in policy values: the LLM's sampling temperature and the timeouts
its calls use, read from ``llm_policy.json`` beside this module.

The file is read once (:func:`policy`); a missing value, or one of the wrong type or sign, is
refused with the file's name, so a bad edit fails at start-up rather than mid-run.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict

POLICY_FILE = Path(__file__).with_name("llm_policy.json")


@dataclass(frozen=True)
class Policy:
    """The values of ``llm_policy.json``."""

    temperature: float
    provider_http_timeout_seconds: float
    pose_conversion_floor_seconds: float
    pose_conversion_seconds_per_pose: float
    #: A hosted provider's health check, and a local Ollama's (which answers at once or not at all).
    health_check_timeout_seconds: float
    local_health_check_timeout_seconds: float
    #: Listing a local Ollama's models, and pulling one (a download of gigabytes).
    model_list_timeout_seconds: float
    model_pull_timeout_seconds: float

    def pose_conversion_timeout(self, poses: int) -> float:
        """The pose conversion's timeout for *poses* Poses: a per-Pose budget, never below the
        floor (the ligand preparer converts one ligand at a time)."""
        return max(self.pose_conversion_floor_seconds, math.ceil(self.pose_conversion_seconds_per_pose * poses))


def _number(data: Dict[str, Any], key: str, path: Path) -> float:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ValueError(f"{path.name}: {key!r} must be a number of at least 0, not {value!r}")
    return value


def load(path: Path = POLICY_FILE) -> Policy:
    """The policy in *path*; raises ``ValueError`` naming the file for a value it lacks or
    cannot use."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{Path(path).name} cannot be read: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{Path(path).name}: not a JSON object")
    conversion = data.get("pose_conversion_timeout")
    if not isinstance(conversion, dict):
        raise ValueError(f"{Path(path).name}: 'pose_conversion_timeout' must be an object")
    return Policy(
        temperature=_number(data, "temperature", path),
        provider_http_timeout_seconds=_number(data, "provider_http_timeout_seconds", path),
        pose_conversion_floor_seconds=_number(conversion, "floor_seconds", path),
        pose_conversion_seconds_per_pose=_number(conversion, "seconds_per_pose", path),
        health_check_timeout_seconds=_number(data, "health_check_timeout_seconds", path),
        local_health_check_timeout_seconds=_number(data, "local_health_check_timeout_seconds", path),
        model_list_timeout_seconds=_number(data, "model_list_timeout_seconds", path),
        model_pull_timeout_seconds=_number(data, "model_pull_timeout_seconds", path),
    )


@lru_cache(maxsize=1)
def policy() -> Policy:
    """The checked-in policy, read once."""
    return load()
