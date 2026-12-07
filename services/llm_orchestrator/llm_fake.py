"""
In-memory fakes of the LLM port, for tests.

They pass the same contract suite as the real adapters and are not providers
a user can pick.
"""
from typing import Any, Callable, Iterable, Optional

from .llm_base import (
    BaseLLMClient,
    LLMEmptyResponseError,
    LLMError,
    LLMResponseError,
    LLMTransportError,
    ModelServer,
    ProgressCallback,
)


class FakeLLMClient(BaseLLMClient):
    """Replays *replies* in turn: an LLMError is raised, anything else is
    treated as what a provider put in its reply field. ``calls`` lists each
    ``generate`` call as ``(prompt, system, temperature)``."""

    def __init__(
        self,
        replies: Iterable[Any] = (),
        *,
        endpoint: str = "fake://llm",
        model: str = "fake",
        models: Iterable[str] = ("fake",),
        healthy: bool = True,
    ):
        super().__init__(endpoint=endpoint, model=model)
        self.calls: list[tuple[str, Optional[str], float]] = []
        self._replies = list(replies)
        self._models = list(models)
        self._healthy = healthy

    def generate(self, prompt: str, system: Optional[str] = None, temperature: float = 0.1) -> str:
        self.calls.append((prompt, system, temperature))
        if not self._replies:
            raise AssertionError(f"FakeLLMClient has no reply left for: {prompt!r}")
        reply = self._replies.pop(0)
        if isinstance(reply, LLMError):
            raise reply
        if reply is None or (isinstance(reply, str) and not reply.strip()):
            raise LLMEmptyResponseError("Failed to generate response: the reply is empty")
        if not isinstance(reply, str):
            raise LLMResponseError("Failed to generate response: the reply is not text")
        return reply

    def check_health(self) -> bool:
        return self._healthy

    def list_models(self) -> list[str]:
        return list(self._models) if self._healthy else []


class FakeModelServer(ModelServer):
    """A model server whose downloads finish at once."""

    def __init__(self, models: Iterable[str] = (), *, reachable: bool = True):
        self._models = set(models)
        self._reachable = reachable

    def installed_models(self, *, timeout: float = 3.0) -> Optional[list[str]]:
        return sorted(self._models) if self._reachable else None

    def pull_model(
        self,
        name: str,
        *,
        on_progress: Optional[ProgressCallback] = None,
        should_cancel: Optional[Callable[[], bool]] = None,
    ) -> bool:
        if not self._reachable:
            raise LLMTransportError(f"Failed to pull Ollama model {name}: unreachable")
        if on_progress is not None:
            on_progress("success", 0, 0)
        if should_cancel is not None and should_cancel():
            return False
        self._models.add(name)
        return True
