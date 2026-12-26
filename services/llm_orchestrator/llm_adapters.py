"""
LLM adapters.

The LLM port (``llm_base``) over each provider's HTTP API.
"""
import json
import logging
import re
from abc import abstractmethod
from typing import Any, Callable, Optional

import requests

from common.http_retry import build_llm_retry_session

from .llm_base import (
    BaseLLMClient,
    LLMAuthError,
    LLMEmptyResponseError,
    LLMError,
    LLMRequestError,
    LLMResponseError,
    LLMTransportError,
    ModelServer,
    ProgressCallback,
)
from .llm_policy import policy

logger = logging.getLogger(__name__)

# Default per-request timeout (seconds) for adapters that don't override it.
# Cloud-hosted providers with slower/larger models (e.g. MetaCentrum) pass a
# higher value explicitly -- see MetaCentrumAdapter.
DEFAULT_LLM_TIMEOUT_SECONDS = 120.0

# A provider's message is shown in the chat: one line, at most this long.
MAX_PROVIDER_MESSAGE = 300

# What sending a request can raise: requests' errors, and a ValueError for a
# URL or header that Python's own HTTP code refuses.
_SEND_ERRORS = (requests.RequestException, ValueError)


def _status_error(status: int) -> type[LLMError]:
    """The port's error for an HTTP error status."""
    if status in (401, 403):
        return LLMAuthError
    return LLMTransportError if status >= 500 else LLMRequestError


def _error_type(error: Exception) -> type[LLMError]:
    """The port's error for one of :data:`_SEND_ERRORS`."""
    if isinstance(error, requests.HTTPError) and error.response is not None:
        return _status_error(error.response.status_code)
    # requests' errors about a malformed URL or header are ValueErrors too.
    return LLMRequestError if isinstance(error, ValueError) else LLMTransportError


def _one_line(text: str, api_key: Optional[str]) -> str:
    """*text* on one line, with *api_key* and a URL's user and password left out."""
    key = (api_key or "").strip()
    if key:
        text = text.replace(key, "[API key]")
    return " ".join(re.sub(r"://[^/\s@]+@", "://", text).split())


def _failure_text(error: Exception, api_key: Optional[str]) -> str:
    """*error* in words, with the provider's own message after it when the
    response has one: "400 Client Error: Bad Request for url: ..." alone
    doesn't say what was wrong. *api_key* is never shown."""
    if isinstance(error, (requests.exceptions.InvalidHeader, UnicodeError)):
        # These quote the header, key included, in an escaped form.
        return "the API key contains characters that cannot be sent"
    text = _one_line(str(error), api_key) or type(error).__name__
    response = getattr(error, "response", None)
    message = "" if response is None else _shown_message(_provider_message(_json_or_none(response)), api_key)
    return f"{text} — {message}" if message else text


def _shown_message(message: str, api_key: Optional[str]) -> str:
    message = _one_line(message, api_key)
    if len(message) > MAX_PROVIDER_MESSAGE:
        message = message[: MAX_PROVIDER_MESSAGE - 1] + "…"
    return message


def _json(response: requests.Response) -> Any:
    """The body, or ValueError when it is not JSON this process can read."""
    try:
        return response.json()
    except RecursionError:
        raise ValueError("the JSON is nested too deeply") from None


def _json_or_none(response: requests.Response) -> Any:
    try:
        return _json(response)
    except ValueError:
        return None


def _provider_message(data: Any) -> str:
    """The message of an error body, or "" if it has none:
    ``{"error": {"message": ...}}`` (OpenAI, Anthropic), ``{"error": ...}``
    (Ollama), ``{"message": ...}`` or ``{"detail": ...}`` (other servers)."""
    if not isinstance(data, dict):
        return ""
    error = data.get("error")
    candidates = (error.get("message") if isinstance(error, dict) else error, data.get("message"), data.get("detail"))
    return next((c for c in candidates if isinstance(c, str) and c.strip()), "")


def _model_ids(data: Any) -> list[str]:
    """The model ids of an OpenAI-style ``{"data": [{"id": ...}, ...]}`` listing.

    Raises ValueError for any other shape, so callers treat a proxy's or
    gateway's unexpected body like an unreachable server.
    """
    entries = data.get("data") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not all(
        isinstance(m, dict) and isinstance(m.get("id"), str) for m in entries
    ):
        raise ValueError("unexpected model listing")
    return [m["id"] for m in entries]


class _HTTPLLMClient(BaseLLMClient):
    """What the adapters share: sending the request, translating every
    failure into the port's errors, and checking the reply. An adapter
    supplies its URLs, headers, payload and where the text is."""

    provider_name: str

    @property
    def health_timeout(self) -> float:
        return policy().health_check_timeout_seconds

    def __init__(
        self,
        endpoint: str,
        model: str,
        api_key: Optional[str] = None,
        timeout: float = DEFAULT_LLM_TIMEOUT_SECONDS,
    ):
        super().__init__(endpoint=endpoint.rstrip("/"), model=model)
        self.api_key = api_key
        self.timeout = timeout
        # Retries connection failures/read timeouts/transient 5xx with
        # backoff -- see common/http_retry.py for why LLM calls can afford
        # a more liberal retry policy than MCP tool calls.
        self._session = build_llm_retry_session()

    @property
    @abstractmethod
    def generate_url(self) -> str: ...

    @property
    @abstractmethod
    def models_url(self) -> str: ...

    @abstractmethod
    def _headers(self) -> dict: ...

    @abstractmethod
    def _payload(self, prompt: str, system: Optional[str], temperature: float) -> dict: ...

    @abstractmethod
    def _reply_field(self, data: Any) -> Any:
        """The value where this provider puts the text of a reply, None for
        an empty reply. A KeyError, IndexError or TypeError means *data* has
        no such place."""

    def generate(self, prompt: str, system: Optional[str] = None, temperature: float = 0.1) -> str:
        payload = self._payload(prompt, system, temperature)
        logger.info("Calling %s with model: %s", self.provider_name, self.model)
        try:
            response = self._send(payload)
        except _SEND_ERRORS as e:
            # "from None": the original may quote the API key.
            raise self._failed(_error_type(e), _failure_text(e, self.api_key)) from None
        return self._reply_text(response)

    def _send(self, payload: dict) -> requests.Response:
        response = self._session.post(self.generate_url, headers=self._headers(), json=payload, timeout=self.timeout)
        response.raise_for_status()
        return response

    def _reply_text(self, response: requests.Response) -> str:
        try:
            data = _json(response)
        except ValueError:
            raise self._failed(LLMResponseError, "the reply is not JSON") from None
        if isinstance(data, dict) and data.get("error"):
            raise self._failed(LLMResponseError, self._with_message("the provider answered with an error", data))
        try:
            text = self._reply_field(data)
        except (KeyError, IndexError, TypeError):
            raise self._failed(LLMResponseError, self._with_message("the reply has no text field", data)) from None
        if text is None or (isinstance(text, str) and not text.strip()):
            raise self._failed(LLMEmptyResponseError, "the reply is empty")
        if not isinstance(text, str):
            raise self._failed(LLMResponseError, "the reply is not text")
        return text

    def _with_message(self, reason: str, data: Any) -> str:
        message = _shown_message(_provider_message(data), self.api_key)
        return f"{reason} — {message}" if message else reason

    def _failed(self, error: type[LLMError], reason: str) -> LLMError:
        logger.error("%s API error: %s", self.provider_name, reason)
        return error(f"Failed to generate response: {reason}")

    def check_health(self) -> bool:
        try:
            response = self._session.get(self.models_url, headers=self._headers(), timeout=self.health_timeout)
            return response.status_code == 200
        except _SEND_ERRORS as e:
            logger.error("%s health check failed: %s", self.provider_name, _failure_text(e, self.api_key))
            return False

    def list_models(self) -> list[str]:
        try:
            response = self._session.get(self.models_url, headers=self._headers(), timeout=policy().provider_http_timeout_seconds)
            response.raise_for_status()
            return _model_ids(_json(response))
        except _SEND_ERRORS as e:
            logger.error("Failed to list %s models: %s", self.provider_name, _failure_text(e, self.api_key))
            return []


class OllamaAdapter(_HTTPLLMClient):
    """LLM adapter for Ollama API."""

    provider_name = "Ollama"

    @property
    def health_timeout(self) -> float:
        return policy().local_health_check_timeout_seconds

    def __init__(
        self,
        endpoint: str = "http://localhost:11434",
        model: str = "llama2",
        api_key: Optional[str] = None,
        timeout: float = DEFAULT_LLM_TIMEOUT_SECONDS,
    ):
        super().__init__(endpoint=endpoint, model=model, api_key=api_key, timeout=timeout)

    @property
    def generate_url(self) -> str:
        return f"{self.endpoint}/api/generate"

    @property
    def models_url(self) -> str:
        return f"{self.endpoint}/api/tags"

    def _headers(self) -> dict:
        return {}

    def _payload(self, prompt: str, system: Optional[str], temperature: float) -> dict:
        payload: dict = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if system:
            payload["system"] = system
        return payload

    def _reply_field(self, data: Any) -> Any:
        return data["response"]

    def _send(self, payload: dict) -> requests.Response:
        """Pulls the model and asks once more when this Ollama lacks it."""
        try:
            return super()._send(payload)
        except requests.HTTPError as e:
            if e.response is None or e.response.status_code != 404 or self._model_available():
                raise
        logger.info(f"Model {self.model} not found in Ollama; pulling it now")
        self._pull_model()
        return super()._send(payload)

    def list_models(self) -> list[str]:
        """List models available in Ollama ([] if it can't be reached)."""
        models = list_ollama_models(self.endpoint, timeout=policy().provider_http_timeout_seconds, session=self._session)
        if models is None:
            logger.error("Failed to list models at %s", _one_line(self.endpoint, None))
        return models or []

    def _model_available(self) -> bool:
        return self.model in self.list_models()

    def _pull_model(self) -> None:
        """Pull the configured model into the Ollama instance."""
        pull_ollama_model(self.endpoint, self.model, session=self._session)


class OllamaModelServer(ModelServer):
    """The models of one Ollama. Single requests, without the LLM retry
    session: the settings dialog waits for every address it tries."""

    def __init__(self, endpoint: str):
        self.endpoint = endpoint

    def installed_models(self, *, timeout: float = 3.0) -> Optional[list[str]]:
        return list_ollama_models(self.endpoint, timeout=timeout)

    def pull_model(
        self,
        name: str,
        *,
        on_progress: Optional[ProgressCallback] = None,
        should_cancel: Optional[Callable[[], bool]] = None,
    ) -> bool:
        return pull_ollama_model(self.endpoint, name, on_progress=on_progress, should_cancel=should_cancel)


def list_ollama_models(
    endpoint: str, *, timeout: Optional[float] = None, session: Optional[requests.Session] = None,
) -> Optional[list[str]]:
    """Sorted model names at an Ollama's ``/api/tags``.

    None if *endpoint* is unreachable or doesn't answer like Ollama, and an
    empty list if it answers with no models -- so a caller can tell "isn't
    running" from "nothing downloaded".
    """
    get = (session or requests).get
    try:
        response = get(f"{endpoint.rstrip('/')}/api/tags",
                       timeout=policy().model_list_timeout_seconds if timeout is None else timeout)
        response.raise_for_status()
        data = _json(response)
    except _SEND_ERRORS as e:
        logger.debug("No Ollama answered at %s: %s", _one_line(endpoint, None), type(e).__name__)
        return None
    entries = (data.get("models") or []) if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return None
    names = (m.get("name") for m in entries if isinstance(m, dict))
    return sorted({name for name in names if isinstance(name, str) and name})


def pull_ollama_model(
    endpoint: str,
    name: str,
    *,
    on_progress: Optional[ProgressCallback] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
    session: Optional[requests.Session] = None,
    timeout: Optional[float] = None,
) -> bool:
    """Download model *name* into the Ollama at *endpoint* (``/api/pull``).

    Each streamed line is passed to ``on_progress(status, completed, total)``
    (the byte counts are 0 for lines without them). ``should_cancel`` is
    checked after each line (see the note in the loop); when it returns
    True the stream is closed and
    False is returned -- Ollama keeps the layers it has, so a later pull
    resumes. Returns True once the pull finishes.

    Raises LLMError when Ollama reports an error (an ``error`` line in the
    stream, or an HTTP error), can't be reached, or stops answering before it
    reports ``success``. *timeout* is per read,
    not for the whole download.
    """
    failed = f"Failed to pull Ollama model {name}: "
    finished = False
    post = (session or requests).post
    try:
        response = post(
            f"{endpoint.rstrip('/')}/api/pull", json={"name": name, "stream": True}, stream=True,
            timeout=policy().model_pull_timeout_seconds if timeout is None else timeout,
        )
    except _SEND_ERRORS as e:
        text = f"{failed}{_one_line(str(e), None)}"
        logger.error(text)
        raise _error_type(e)(text) from None
    try:
        if not response.ok:
            reason = _ollama_error(response) or response.status_code
            raise _status_error(response.status_code)(f"{failed}{reason}")
        for line in response.iter_lines():
            data = _pull_line(line)
            if data is None:
                continue
            # Ollama reports a failed pull as an {"error": ...} line.
            if data.get("error"):
                raise LLMRequestError(f"{failed}{data['error']}")
            finished = finished or data.get("status") == "success"
            if on_progress is not None:
                on_progress(data.get("status", ""), data.get("completed") or 0, data.get("total") or 0)
            # Revisit (docs/plan.md, Future Work "A model download's Cancel waits"): checked per line
            # only, so while Ollama sends none a Cancel waits for the next line,
            # up to *timeout*. Fix: let the canceller close the response from its
            # own thread. Trigger: a Cancel seen to hang in real use.
            if should_cancel is not None and should_cancel():
                return False
    except requests.RequestException as e:
        text = f"{failed}{_one_line(str(e), None)}"
        logger.error(text)
        raise LLMTransportError(text) from None
    finally:
        response.close()
    if not finished:
        raise LLMTransportError(f"{failed}the download ended early")
    return True


def _pull_line(line: Any) -> Optional[dict]:
    """One line of a pull's stream, None if it isn't a JSON object."""
    if not line:
        return None
    try:
        data = json.loads(line)
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _ollama_error(response: requests.Response) -> str:
    """The ``error`` text of an Ollama error response, or "" if it has none."""
    data = _json_or_none(response)
    return data.get("error", "") if isinstance(data, dict) else ""


class _ChatCompletionsClient(_HTTPLLMClient):
    """The OpenAI chat-completions schema."""

    @property
    def generate_url(self) -> str:
        return f"{self.endpoint}/chat/completions"

    @property
    def models_url(self) -> str:
        return f"{self.endpoint}/models"

    def _payload(self, prompt: str, system: Optional[str], temperature: float) -> dict:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        return {"model": self.model, "messages": messages, "temperature": temperature}

    def _reply_field(self, data: Any) -> Any:
        return data["choices"][0]["message"]["content"]


class OpenAIAdapter(_ChatCompletionsClient):
    """LLM adapter for the OpenAI API (https://api.openai.com/v1)."""

    provider_name = "OpenAI"
    _BASE = "https://api.openai.com/v1"

    def __init__(self, api_key: str, model: str = "gpt-4o-mini", timeout: float = DEFAULT_LLM_TIMEOUT_SECONDS):
        super().__init__(endpoint=self._BASE, model=model, api_key=api_key, timeout=timeout)

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}


class AnthropicAdapter(_HTTPLLMClient):
    """LLM adapter for the Anthropic API (https://api.anthropic.com)."""

    provider_name = "Anthropic"
    _BASE = "https://api.anthropic.com"
    _API_VERSION = "2023-06-01"

    def __init__(
        self,
        api_key: str,
        model: str = "claude-haiku-4-5-20251001",
        timeout: float = DEFAULT_LLM_TIMEOUT_SECONDS,
    ):
        super().__init__(endpoint=self._BASE, model=model, api_key=api_key, timeout=timeout)

    @property
    def generate_url(self) -> str:
        return f"{self.endpoint}/v1/messages"

    @property
    def models_url(self) -> str:
        return f"{self.endpoint}/v1/models"

    def _headers(self) -> dict:
        return {
            "x-api-key": self.api_key,
            "anthropic-version": self._API_VERSION,
            "Content-Type": "application/json",
        }

    def _payload(self, prompt: str, system: Optional[str], temperature: float) -> dict:
        payload: dict = {
            "model": self.model,
            "max_tokens": 4096,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
        }
        if system:
            payload["system"] = system
        return payload

    def _reply_field(self, data: Any) -> Any:
        content = data["content"]
        # Claude says nothing with an empty list of content blocks.
        return None if content is None or content == [] else content[0]["text"]


class OpenAICompatibleAdapter(_ChatCompletionsClient):
    """LLM adapter for any server that speaks the OpenAI chat-completions API.

    Works with LM Studio, vLLM, llama.cpp server, Jan, Groq, Together AI, etc.
    Set base_url to the server's base URL including /v1 where applicable.
    api_key is optional — pass an empty string or a placeholder for servers that
    don't require authentication.
    """

    provider_name = "OpenAI-compatible"

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str = "",
        timeout: float = DEFAULT_LLM_TIMEOUT_SECONDS,
    ):
        super().__init__(endpoint=base_url, model=model, api_key=api_key, timeout=timeout)

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers


class MetaCentrumAdapter(OpenAICompatibleAdapter):
    """LLM adapter for MetaCentrum's e-INFRA CZ hosted LLM gateway.

    The gateway (https://llm.ai.e-infra.cz/v1) speaks the same OpenAI
    chat-completions schema as OpenAICompatibleAdapter, so this class adds
    nothing but MetaCentrum-friendly defaults on top of it: a default
    base_url and a longer default timeout (cloud-hosted large models are
    slower than a local LM Studio/vLLM instance).

    Known caveat (verified against the real gateway): non-streaming requests
    have a hard, non-overridable ~30-minute server-side timeout. This
    project only ever sends short parameter-extraction prompts, so a shorter
    client-side timeout is used instead of implementing SSE streaming --
    increase `timeout` (or add a streaming path) if a future caller ever
    needs to generate long-form text against MetaCentrum.
    """

    provider_name = "MetaCentrum"
    _DEFAULT_BASE_URL = "https://llm.ai.e-infra.cz/v1"
    _DEFAULT_TIMEOUT_SECONDS = 300.0

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: Optional[str] = None,
        timeout: float = _DEFAULT_TIMEOUT_SECONDS,
    ):
        super().__init__(
            base_url=base_url or self._DEFAULT_BASE_URL,
            model=model,
            api_key=api_key,
            timeout=timeout,
        )
