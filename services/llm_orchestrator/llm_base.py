"""
The LLM port.

What every LLM client promises, and the errors it raises, without any HTTP.
The adapters are in ``llm_adapters``, the in-memory fakes in ``llm_fake``.
"""
from abc import ABC, abstractmethod
from typing import Callable, Optional

# Called with (status, completed bytes, total bytes) while a model downloads.
ProgressCallback = Callable[[str, int, int], None]


class LLMError(RuntimeError):
    """An LLM provider did not give a usable reply."""


class LLMTransportError(LLMError):
    """The provider is unreachable, timed out or is broken (HTTP 5xx)."""


class LLMAuthError(LLMError):
    """The provider refused the API key (HTTP 401 or 403)."""


class LLMRequestError(LLMError):
    """The provider refused the request, or the request could not be sent."""


class LLMResponseError(LLMError):
    """The provider's reply is not what its API promises."""


class LLMEmptyResponseError(LLMError):
    """The provider replied with no text."""


class BaseLLMClient(ABC):
    """One model of one LLM provider."""

    def __init__(self, endpoint: str, model: str):
        self.endpoint = endpoint
        self.model = model

    @abstractmethod
    def generate(self, prompt: str, system: Optional[str] = None, temperature: float = 0.1) -> str:
        """The model's reply: non-blank text, exactly as the provider sent it.

        Raises LLMError."""

    @abstractmethod
    def check_health(self) -> bool:
        """Whether the provider answers. Never raises."""

    @abstractmethod
    def list_models(self) -> list[str]:
        """The provider's models, [] on any failure. Never raises."""


class ModelServer(ABC):
    """A server whose models can be downloaded."""

    @abstractmethod
    def installed_models(self, *, timeout: float = 3.0) -> Optional[list[str]]:
        """The sorted names of the installed models.

        [] when there are none, and None when the server cannot be reached
        or does not answer like a model server -- so a caller can tell
        "nothing downloaded" from "isn't running". Never raises."""

    @abstractmethod
    def pull_model(
        self,
        name: str,
        *,
        on_progress: Optional[ProgressCallback] = None,
        should_cancel: Optional[Callable[[], bool]] = None,
    ) -> bool:
        """Download model *name*: True when finished, False when cancelled.

        Raises LLMError."""
