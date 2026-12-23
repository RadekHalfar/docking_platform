"""
Tests for LLM adapters and provider factory.
"""
import json
import os
import pytest
import requests
from unittest.mock import Mock, patch

from services.llm_orchestrator import create_llm_client
from services.llm_orchestrator.llm_adapters import (
    AnthropicAdapter,
    MetaCentrumAdapter,
    OllamaAdapter,
    OpenAIAdapter,
    OpenAICompatibleAdapter,
    pull_ollama_model,
)
from services.llm_orchestrator.llm_base import (
    LLMAuthError,
    LLMEmptyResponseError,
    LLMError,
    LLMRequestError,
    LLMResponseError,
    LLMTransportError,
)
from services.llm_orchestrator.llm_factory import is_llm_configured


class TestOllamaAdapter:
    """Adapter-level tests for Ollama provider."""

    def test_init(self):
        adapter = OllamaAdapter(endpoint="http://test:11434", model="llama2")
        assert adapter.endpoint == "http://test:11434"
        assert adapter.model == "llama2"
        assert adapter.generate_url == "http://test:11434/api/generate"

    @patch('services.llm_orchestrator.llm_adapters.requests.Session.get')
    def test_check_health_success(self, mock_get):
        mock_get.return_value.status_code = 200
        adapter = OllamaAdapter()
        assert adapter.check_health() is True

    @patch('services.llm_orchestrator.llm_adapters.requests.Session.get')
    def test_check_health_failure(self, mock_get):
        mock_get.side_effect = requests.ConnectionError("Connection failed")
        adapter = OllamaAdapter()
        assert adapter.check_health() is False

    @patch('services.llm_orchestrator.llm_adapters.requests.Session.post')
    def test_generate(self, mock_post):
        mock_post.return_value.json.return_value = {"response": "hello"}
        mock_post.return_value.raise_for_status.return_value = None

        adapter = OllamaAdapter(model="llama2")
        response = adapter.generate("prompt")

        assert response == "hello"
        mock_post.assert_called_once()

    @patch('services.llm_orchestrator.llm_adapters.requests.Session.post')
    @patch('services.llm_orchestrator.llm_adapters.requests.Session.get')
    def test_generate_pulls_missing_model(self, mock_get, mock_post):
        model_missing_error = requests.HTTPError("404 Client Error")
        model_missing_error.response = Mock(status_code=404)

        first_generate_response = Mock()
        first_generate_response.raise_for_status.side_effect = model_missing_error

        pull_response = Mock()
        pull_response.raise_for_status.return_value = None
        pull_response.iter_lines.return_value = [b'{"status": "success"}']

        second_generate_response = Mock()
        second_generate_response.raise_for_status.return_value = None
        second_generate_response.json.return_value = {"response": "hello"}

        mock_get.return_value.raise_for_status.return_value = None
        mock_get.return_value.json.return_value = {"models": []}
        mock_post.side_effect = [first_generate_response, pull_response, second_generate_response]

        adapter = OllamaAdapter(endpoint="http://test:11434", model="qwen2.5-coder:7b-instruct-q4_K_M")
        response = adapter.generate("prompt")

        assert response == "hello"
        assert mock_post.call_count == 3

    @patch('services.llm_orchestrator.llm_adapters.requests.Session.post')
    def test_generate_raises_runtime_error_on_non_404_http_error(self, mock_post):
        """Non-404 HTTP errors should raise RuntimeError immediately without pulling."""
        http_error = requests.HTTPError("500 Internal Server Error")
        http_error.response = Mock(status_code=500)
        mock_post.return_value.raise_for_status.side_effect = http_error

        adapter = OllamaAdapter(model="llama2")
        with pytest.raises(RuntimeError, match="Failed to generate"):
            adapter.generate("prompt")

    @patch('services.llm_orchestrator.llm_adapters.requests.Session.post')
    def test_generate_raises_runtime_error_on_timeout(self, mock_post):
        """Timeout during generate should surface as RuntimeError."""
        mock_post.side_effect = requests.Timeout("timed out")

        adapter = OllamaAdapter(model="llama2")
        with pytest.raises(RuntimeError, match="Failed to generate"):
            adapter.generate("prompt")

    @patch('services.llm_orchestrator.llm_adapters.requests.Session.post')
    def test_generate_raises_runtime_error_on_connection_error(self, mock_post):
        """Connection refused during generate should surface as RuntimeError."""
        mock_post.side_effect = requests.ConnectionError("refused")

        adapter = OllamaAdapter(model="llama2")
        with pytest.raises(RuntimeError, match="Failed to generate"):
            adapter.generate("prompt")

    @patch('services.llm_orchestrator.llm_adapters.requests.Session.post')
    def test_pull_model_raises_on_an_error_line_in_stream(self, mock_post):
        """Ollama reports a failed pull as an {"error": ...} line; it must
        raise, or the retried generate fails with a bare 404."""
        pull_response = Mock()
        pull_response.iter_lines.return_value = [
            b'{"status": "pulling manifest"}',
            b'{"error": "disk full"}',
        ]
        mock_post.return_value = pull_response

        adapter = OllamaAdapter(model="llama2")
        with pytest.raises(RuntimeError, match="disk full"):
            adapter._pull_model()
        pull_response.close.assert_called_once()

    @patch('services.llm_orchestrator.llm_adapters.requests.Session.get')
    def test_list_models(self, mock_get):
        mock_get.return_value.raise_for_status.return_value = None
        mock_get.return_value.json.return_value = {
            "models": [
                {"name": "llama2"},
                {"name": "mistral"}
            ]
        }

        adapter = OllamaAdapter()
        models = adapter.list_models()

        assert models == ["llama2", "mistral"]

    @patch('services.llm_orchestrator.llm_adapters.requests.Session.get')
    def test_list_models_shares_the_listing_and_stays_a_list_when_unreachable(self, mock_get):
        # The GUI's listing and this one are one function; the adapter
        # keeps its [] for "can't be reached".
        mock_get.return_value.raise_for_status.return_value = None
        mock_get.return_value.json.return_value = {"models": [{"name": "b"}, {"digest": "x"}, {"name": "a"}]}
        assert OllamaAdapter().list_models() == ["a", "b"]

        mock_get.side_effect = requests.ConnectionError("refused")
        assert OllamaAdapter().list_models() == []


class TestOpenAIAdapter:
    """Tests for OpenAI provider."""

    def _make_chat_response(self, content: str):
        mock = Mock()
        mock.raise_for_status.return_value = None
        mock.json.return_value = {"choices": [{"message": {"content": content}}]}
        return mock

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.post")
    def test_generate_success(self, mock_post):
        mock_post.return_value = self._make_chat_response("hello from openai")
        adapter = OpenAIAdapter(api_key="sk-test", model="gpt-4o-mini")
        assert adapter.generate("prompt") == "hello from openai"

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.post")
    def test_generate_sends_system_message(self, mock_post):
        mock_post.return_value = self._make_chat_response("ok")
        adapter = OpenAIAdapter(api_key="sk-test")
        adapter.generate("user prompt", system="system prompt")
        payload = mock_post.call_args.kwargs["json"]
        assert payload["messages"][0] == {"role": "system", "content": "system prompt"}
        assert payload["messages"][1] == {"role": "user", "content": "user prompt"}

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.post")
    def test_generate_raises_on_http_error(self, mock_post):
        err = requests.HTTPError("401 Unauthorized")
        err.response = Mock(status_code=401)
        mock_post.return_value.raise_for_status.side_effect = err
        adapter = OpenAIAdapter(api_key="sk-bad")
        with pytest.raises(RuntimeError, match="Failed to generate"):
            adapter.generate("prompt")

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
    def test_check_health_success(self, mock_get):
        mock_get.return_value.status_code = 200
        assert OpenAIAdapter(api_key="sk-test").check_health() is True

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
    def test_check_health_failure(self, mock_get):
        mock_get.side_effect = requests.ConnectionError()
        assert OpenAIAdapter(api_key="sk-test").check_health() is False

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
    def test_list_models(self, mock_get):
        mock_get.return_value.raise_for_status.return_value = None
        mock_get.return_value.json.return_value = {
            "data": [{"id": "gpt-4o"}, {"id": "gpt-4o-mini"}]
        }
        models = OpenAIAdapter(api_key="sk-test").list_models()
        assert models == ["gpt-4o", "gpt-4o-mini"]

    def test_authorization_header_set(self):
        adapter = OpenAIAdapter(api_key="sk-mykey")
        assert adapter._headers()["Authorization"] == "Bearer sk-mykey"


class TestAnthropicAdapter:
    """Tests for Anthropic provider."""

    def _make_messages_response(self, text: str):
        mock = Mock()
        mock.raise_for_status.return_value = None
        mock.json.return_value = {"content": [{"text": text}]}
        return mock

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.post")
    def test_generate_success(self, mock_post):
        mock_post.return_value = self._make_messages_response("hello from claude")
        adapter = AnthropicAdapter(api_key="sk-ant-test")
        assert adapter.generate("prompt") == "hello from claude"

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.post")
    def test_generate_includes_system_field(self, mock_post):
        mock_post.return_value = self._make_messages_response("ok")
        adapter = AnthropicAdapter(api_key="sk-ant-test")
        adapter.generate("user prompt", system="system prompt")
        payload = mock_post.call_args.kwargs["json"]
        assert payload["system"] == "system prompt"
        assert payload["messages"] == [{"role": "user", "content": "user prompt"}]

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.post")
    def test_generate_raises_on_auth_error(self, mock_post):
        err = requests.HTTPError("401 Unauthorized")
        err.response = Mock(status_code=401)
        mock_post.return_value.raise_for_status.side_effect = err
        adapter = AnthropicAdapter(api_key="sk-ant-bad")
        with pytest.raises(RuntimeError, match="Failed to generate"):
            adapter.generate("prompt")

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
    def test_check_health_uses_models_endpoint(self, mock_get):
        mock_get.return_value.status_code = 200
        AnthropicAdapter(api_key="sk-ant-test").check_health()
        assert "/v1/models" in mock_get.call_args.args[0]

    def test_correct_headers_set(self):
        adapter = AnthropicAdapter(api_key="sk-ant-mykey")
        headers = adapter._headers()
        assert headers["x-api-key"] == "sk-ant-mykey"
        assert headers["anthropic-version"] == "2023-06-01"


class TestOpenAICompatibleAdapter:
    """Tests for OpenAI-compatible provider (LM Studio, vLLM, etc.)."""

    def _make_chat_response(self, content: str):
        mock = Mock()
        mock.raise_for_status.return_value = None
        mock.json.return_value = {"choices": [{"message": {"content": content}}]}
        return mock

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.post")
    def test_generate_uses_custom_base_url(self, mock_post):
        mock_post.return_value = self._make_chat_response("ok")
        adapter = OpenAICompatibleAdapter(
            base_url="http://localhost:1234/v1", model="local-model"
        )
        adapter.generate("prompt")
        assert "http://localhost:1234/v1/chat/completions" in mock_post.call_args.args[0]

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.post")
    def test_generate_works_without_api_key(self, mock_post):
        mock_post.return_value = self._make_chat_response("ok")
        adapter = OpenAICompatibleAdapter(base_url="http://localhost:1234/v1", model="m")
        adapter.generate("prompt")
        headers = mock_post.call_args.kwargs["headers"]
        assert "Authorization" not in headers

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.post")
    def test_generate_sends_auth_when_api_key_provided(self, mock_post):
        mock_post.return_value = self._make_chat_response("ok")
        adapter = OpenAICompatibleAdapter(
            base_url="http://localhost:1234/v1", model="m", api_key="my-key"
        )
        adapter.generate("prompt")
        headers = mock_post.call_args.kwargs["headers"]
        assert headers["Authorization"] == "Bearer my-key"

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
    def test_check_health_hits_models_endpoint(self, mock_get):
        mock_get.return_value.status_code = 200
        adapter = OpenAICompatibleAdapter(base_url="http://localhost:8000/v1", model="m")
        assert adapter.check_health() is True
        assert "http://localhost:8000/v1/models" in mock_get.call_args.args[0]

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.post")
    def test_generate_raises_on_http_error(self, mock_post):
        err = requests.HTTPError("500 Internal Server Error")
        err.response = Mock(status_code=500)
        mock_post.return_value.raise_for_status.side_effect = err
        adapter = OpenAICompatibleAdapter(base_url="http://localhost:1234/v1", model="m")
        with pytest.raises(RuntimeError, match="Failed to generate"):
            adapter.generate("prompt")


class TestMetaCentrumAdapter:
    """Tests for the MetaCentrum (e-INFRA CZ) hosted LLM gateway provider."""

    def _make_chat_response(self, content: str):
        mock = Mock()
        mock.raise_for_status.return_value = None
        mock.json.return_value = {"choices": [{"message": {"content": content}}]}
        return mock

    def test_defaults_to_e_infra_base_url(self):
        adapter = MetaCentrumAdapter(api_key="token", model="m")
        assert adapter.endpoint == "https://llm.ai.e-infra.cz/v1"

    def test_default_timeout_is_longer_than_local_providers(self):
        adapter = MetaCentrumAdapter(api_key="token", model="m")
        assert adapter.timeout == 300.0

    def test_base_url_override(self):
        adapter = MetaCentrumAdapter(
            api_key="token", model="m", base_url="https://custom.example/v1"
        )
        assert adapter.endpoint == "https://custom.example/v1"

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.post")
    def test_generate_success(self, mock_post):
        mock_post.return_value = self._make_chat_response("hello from metacentrum")
        adapter = MetaCentrumAdapter(api_key="token", model="m")
        assert adapter.generate("prompt") == "hello from metacentrum"
        assert "https://llm.ai.e-infra.cz/v1/chat/completions" in mock_post.call_args.args[0]
        assert mock_post.call_args.kwargs["timeout"] == 300.0

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.post")
    def test_generate_sends_bearer_auth(self, mock_post):
        mock_post.return_value = self._make_chat_response("ok")
        adapter = MetaCentrumAdapter(api_key="e-infra-token", model="m")
        adapter.generate("prompt")
        headers = mock_post.call_args.kwargs["headers"]
        assert headers["Authorization"] == "Bearer e-infra-token"

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.post")
    def test_generate_raises_on_http_error(self, mock_post):
        err = requests.HTTPError("401 Unauthorized")
        err.response = Mock(status_code=401)
        mock_post.return_value.raise_for_status.side_effect = err
        adapter = MetaCentrumAdapter(api_key="bad-token", model="m")
        with pytest.raises(RuntimeError, match="Failed to generate"):
            adapter.generate("prompt")

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
    def test_check_health_success(self, mock_get):
        mock_get.return_value.status_code = 200
        adapter = MetaCentrumAdapter(api_key="token", model="m")
        assert adapter.check_health() is True
        assert "https://llm.ai.e-infra.cz/v1/models" in mock_get.call_args.args[0]

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
    def test_check_health_failure(self, mock_get):
        mock_get.side_effect = requests.ConnectionError()
        adapter = MetaCentrumAdapter(api_key="token", model="m")
        assert adapter.check_health() is False

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
    def test_list_models(self, mock_get):
        mock_get.return_value.raise_for_status.return_value = None
        mock_get.return_value.json.return_value = {
            "data": [{"id": "llama-3.3-70b-instruct"}]
        }
        models = MetaCentrumAdapter(api_key="token", model="m").list_models()
        assert models == ["llama-3.3-70b-instruct"]


class TestLLMFactory:
    """Tests for provider factory behavior."""

    def test_create_ollama_client(self):
        client = create_llm_client("ollama", "http://test:11434", "llama2")
        assert isinstance(client, OllamaAdapter)

    def test_create_openai_client(self):
        client = create_llm_client("openai", "", "gpt-4o-mini", api_key="sk-test")
        assert isinstance(client, OpenAIAdapter)
        assert client.model == "gpt-4o-mini"

    def test_create_anthropic_client(self):
        client = create_llm_client("anthropic", "", "claude-haiku-4-5-20251001", api_key="sk-ant-test")
        assert isinstance(client, AnthropicAdapter)
        assert client.api_key == "sk-ant-test"

    def test_create_openai_compatible_uses_base_url(self):
        client = create_llm_client(
            "openai_compatible", "http://fallback:11434", "local-model",
            base_url="http://localhost:1234/v1",
        )
        assert isinstance(client, OpenAICompatibleAdapter)
        assert client.endpoint == "http://localhost:1234/v1"

    def test_create_openai_compatible_falls_back_to_endpoint_when_no_base_url(self):
        client = create_llm_client("openai_compatible", "http://localhost:8000/v1", "model")
        assert isinstance(client, OpenAICompatibleAdapter)
        assert client.endpoint == "http://localhost:8000/v1"

    def test_create_metacentrum_client_defaults_base_url(self):
        client = create_llm_client("metacentrum", "", "model", api_key="e-infra-token")
        assert isinstance(client, MetaCentrumAdapter)
        assert client.endpoint == "https://llm.ai.e-infra.cz/v1"
        assert client.api_key == "e-infra-token"

    def test_create_metacentrum_client_honors_base_url_override(self):
        client = create_llm_client(
            "metacentrum", "", "model",
            api_key="e-infra-token", base_url="https://custom.example/v1",
        )
        assert isinstance(client, MetaCentrumAdapter)
        assert client.endpoint == "https://custom.example/v1"

    def test_create_llm_client_raises_on_unknown_provider(self):
        with pytest.raises(ValueError, match="Unsupported LLM provider"):
            create_llm_client("unknown_provider", "http://x", "model")

    @pytest.mark.parametrize("provider,expected_type", [
        ("ollama", OllamaAdapter),
        ("openai", OpenAIAdapter),
        ("anthropic", AnthropicAdapter),
        ("openai_compatible", OpenAICompatibleAdapter),
        ("metacentrum", MetaCentrumAdapter),
    ])
    def test_factory_returns_correct_type_per_provider(self, provider, expected_type):
        client = create_llm_client(
            provider, "http://localhost:11434", "model",
            api_key="test-key", base_url="http://localhost:1234/v1",
        )
        assert isinstance(client, expected_type)


# Providers the live tier may call without the owner's say-so (plan Q7: local Ollama by default).
FREE_LLM_PROVIDERS = {"ollama"}


@pytest.mark.integration
def test_llm_env_wiring_health_smoke():
    """Non-mocked smoke test for provider/endpoint wiring via environment: a configured
    endpoint must answer its health check. A paid provider runs only with ALLOW_PAID_LLM=1."""
    provider = os.getenv("LLM_PROVIDER")
    endpoint = os.getenv("LLM_ENDPOINT")
    model = os.getenv("LLM_MODEL")

    if not is_llm_configured(provider) or not endpoint or not model:
        pytest.skip("LLM_PROVIDER/LLM_ENDPOINT/LLM_MODEL not set; skipping runtime wiring smoke test")
    if provider not in FREE_LLM_PROVIDERS and (os.getenv("ALLOW_PAID_LLM") != "1" or os.getenv("CI")):
        pytest.skip(f"{provider} is a paid provider; set ALLOW_PAID_LLM=1 to call it (never in CI)")

    client = create_llm_client(provider=provider, endpoint=endpoint, model=model)
    assert client.check_health() is True, f"{provider} at {endpoint} is configured but unhealthy"


class TestPullOllamaModel:
    """The shared /api/pull helper."""

    @staticmethod
    def _response(lines, ok=True, status_code=200, body=None):
        response = Mock(ok=ok, status_code=status_code)
        response.iter_lines.return_value = [line.encode() if isinstance(line, str) else line for line in lines]
        response.json.return_value = body if body is not None else {}
        return response

    @patch('services.llm_orchestrator.llm_adapters.requests.post')
    def test_reports_progress_and_finishes(self, mock_post):
        mock_post.return_value = self._response([
            '{"status": "pulling manifest"}',
            '',
            'not json',
            '{"status": "pulling abc", "digest": "abc", "total": 100, "completed": 40}',
            '{"status": "success"}',
        ])
        progress = []

        assert pull_ollama_model("http://ollama:11434/", "gemma3:4b", on_progress=lambda *p: progress.append(p))

        assert progress == [("pulling manifest", 0, 0), ("pulling abc", 40, 100), ("success", 0, 0)]
        assert mock_post.call_args[0][0] == "http://ollama:11434/api/pull"
        assert mock_post.call_args[1]["json"] == {"name": "gemma3:4b", "stream": True}
        mock_post.return_value.close.assert_called_once()

    @patch('services.llm_orchestrator.llm_adapters.requests.post')
    def test_cancel_stops_reading_and_closes(self, mock_post):
        mock_post.return_value = self._response(['{"status": "a"}', '{"status": "b"}', '{"status": "success"}'])
        progress = []

        done = pull_ollama_model(
            "http://ollama:11434", "m", on_progress=lambda *p: progress.append(p[0]),
            should_cancel=lambda: len(progress) >= 2,
        )

        assert done is False and progress == ["a", "b"]
        mock_post.return_value.close.assert_called_once()

    @patch('services.llm_orchestrator.llm_adapters.requests.post')
    def test_an_http_error_carries_ollamas_message(self, mock_post):
        mock_post.return_value = self._response([], ok=False, status_code=500, body={"error": "pull model manifest: file does not exist"})
        with pytest.raises(RuntimeError, match="file does not exist"):
            pull_ollama_model("http://ollama:11434", "no-such-model")

    @patch('services.llm_orchestrator.llm_adapters.requests.post')
    def test_unreachable_is_a_runtime_error(self, mock_post):
        mock_post.side_effect = requests.ConnectionError("refused")
        with pytest.raises(RuntimeError, match="refused"):
            pull_ollama_model("http://ollama:11434", "m")


def _http_response(status: int, body: bytes) -> requests.Response:
    """A real requests.Response, so raise_for_status() and json() behave as in production."""
    response = requests.Response()
    response.status_code = status
    response._content = body
    response.url = "https://example.invalid/models"
    response.encoding = "utf-8"
    return response


# OpenAI, Anthropic and OpenAI-compatible servers share the model-listing contract: GET <models URL> with the
# provider's auth headers and a 10s timeout; True/ids on success, False/[] otherwise.
_HOSTED = [
    pytest.param(
        lambda: OpenAIAdapter(api_key="sk-test"),
        "https://api.openai.com/v1/models",
        {"Authorization": "Bearer sk-test"},
        id="openai",
    ),
    pytest.param(
        lambda: AnthropicAdapter(api_key="sk-ant-test"),
        "https://api.anthropic.com/v1/models",
        {"x-api-key": "sk-ant-test", "anthropic-version": "2023-06-01"},
        id="anthropic",
    ),
    pytest.param(
        lambda: OpenAICompatibleAdapter(base_url="http://llm.example:8000/v1/", model="m", api_key="k"),
        "http://llm.example:8000/v1/models",
        {"Authorization": "Bearer k"},
        id="openai-compatible",
    ),
]


@pytest.mark.parametrize("make, url, auth", _HOSTED)
class TestHostedProviderModelListing:

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
    def test_health_is_true_on_200_and_sends_the_auth_headers(self, mock_get, make, url, auth):
        mock_get.return_value = _http_response(200, b'{"data": []}')

        assert make().check_health() is True

        args, kwargs = mock_get.call_args
        assert args[0] == url
        assert kwargs["timeout"] == 10
        assert auth.items() <= kwargs["headers"].items()

    @pytest.mark.parametrize("status", [401, 403, 500])
    @patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
    def test_health_is_false_on_an_error_status(self, mock_get, status, make, url, auth):
        mock_get.return_value = _http_response(status, b'{"error": "nope"}')
        assert make().check_health() is False

    @pytest.mark.parametrize("error", [requests.ConnectionError, requests.Timeout])
    @patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
    def test_health_is_false_when_unreachable(self, mock_get, error, make, url, auth):
        mock_get.side_effect = error("down")
        assert make().check_health() is False

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
    def test_list_models_returns_the_ids(self, mock_get, make, url, auth):
        mock_get.return_value = _http_response(200, b'{"data": [{"id": "m-1"}, {"id": "m-2"}]}')

        assert make().list_models() == ["m-1", "m-2"]

        args, kwargs = mock_get.call_args
        assert args[0] == url
        assert kwargs["timeout"] == 10
        assert auth.items() <= kwargs["headers"].items()

    @patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
    def test_list_models_is_empty_on_an_auth_error(self, mock_get, make, url, auth):
        mock_get.return_value = _http_response(401, b'{"error": "invalid api key"}')
        assert make().list_models() == []

    @pytest.mark.parametrize("error", [requests.ConnectionError, requests.Timeout])
    @patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
    def test_list_models_is_empty_when_unreachable(self, mock_get, error, make, url, auth):
        mock_get.side_effect = error("down")
        assert make().list_models() == []

    @pytest.mark.parametrize(
        "body",
        [
            b"<html>gateway error</html>",          # not JSON at all
            b'["m-1", "m-2"]',                       # a list, not an object
            b'{"data": [{"name": "m-1"}]}',          # entries without an id
            b'{"data": "m-1"}',                      # data is not a list
            b'{"data": null}',
        ],
    )
    @patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
    def test_list_models_is_empty_on_an_unexpected_body(self, mock_get, body, make, url, auth):
        mock_get.return_value = _http_response(200, body)
        assert make().list_models() == []


_GENERATING = [
    pytest.param(lambda key: OllamaAdapter(model="m", api_key=key), id="ollama"),
    pytest.param(lambda key: OpenAIAdapter(api_key=key, model="m"), id="openai"),
    pytest.param(lambda key: AnthropicAdapter(api_key=key, model="m"), id="anthropic"),
    pytest.param(lambda key: OpenAICompatibleAdapter("http://llm.example/v1", "m", api_key=key), id="compatible"),
    pytest.param(lambda key: MetaCentrumAdapter(api_key=key, model="m"), id="metacentrum"),
]


@pytest.mark.parametrize("make", _GENERATING)
class TestRefusedRequest:
    """A refused generate() says why, in the provider's own words."""

    def _error(self, make, body: bytes, key="sk-secret-key") -> str:
        with patch("services.llm_orchestrator.llm_adapters.requests.Session.post") as post:
            post.return_value = _http_response(400, body)
            with pytest.raises(RuntimeError) as caught:
                make(key).generate("hi")
        return str(caught.value)

    @pytest.mark.parametrize("body", [
        b'{"error": {"message": "invalid model ID", "type": "invalid_request_error"}}',  # OpenAI, Anthropic
        b'{"error": "invalid model ID"}',                                                # Ollama
        b'{"detail": "invalid model ID"}',                                               # FastAPI gateways
        b'{"message": "invalid model ID"}',                                              # vLLM
    ])
    def test_the_providers_message_is_shown_with_the_status(self, make, body):
        message = self._error(make, body)
        assert message.startswith("Failed to generate response: 400 Client Error")
        assert message.endswith(" — invalid model ID")

    @pytest.mark.parametrize("body", [
        b"", b"<html>bad gateway</html>", b"[1]", b'{"error": null}', b'{"error": {"message": 7}}', b'{"error": " "}',
    ])
    def test_a_body_without_a_message_leaves_the_status_alone(self, make, body):
        message = self._error(make, body)
        assert message.startswith("Failed to generate response: 400 Client Error")
        assert "—" not in message

    def test_the_api_key_is_never_shown(self, make):
        message = self._error(make, b'{"error": {"message": "bad key sk-secret-key given"}}')
        assert message.endswith("bad key [API key] given")

    def test_a_long_message_is_one_short_line(self, make):
        message = self._error(make, json.dumps({"error": "first" + chr(10) + "second " + "x" * 2000}).encode())
        detail = message.partition(" — ")[2]
        assert detail.startswith("first second xxx") and len(detail) == 300

    def test_no_key_shows_the_message_unchanged(self, make):
        assert self._error(make, b'{"error": "no key"}', key="").endswith(" — no key")


@pytest.mark.parametrize("make", _GENERATING)
def test_an_unreachable_provider_keeps_its_error(make):
    with patch("services.llm_orchestrator.llm_adapters.requests.Session.post", side_effect=requests.Timeout("slow")):
        with pytest.raises(RuntimeError, match="^Failed to generate response: slow$"):
            make("k").generate("hi")


def _generate_error(make, answer, key="sk-secret-key"):
    """The error of a generate() whose HTTP call returns or raises *answer*."""
    with patch("services.llm_orchestrator.llm_adapters.requests.Session.post", side_effect=[answer]):
        with pytest.raises(LLMError) as caught:
            make(key).generate("hi")
    return caught.value


@pytest.mark.parametrize("make", _GENERATING)
class TestUnusableReply:
    @pytest.mark.parametrize("body, error, reason", [
        (b"<html>", LLMResponseError, "the reply is not JSON"),
        (b'{"other": 1}', LLMResponseError, "the reply has no text field"),
        (b'{"error": {"message": "no sk-secret-key"}}', LLMResponseError,
         "the provider answered with an error — no [API key]"),
        (b'{"error": {"code": 7}}', LLMResponseError, "the provider answered with an error"),
    ])
    def test_a_200_that_is_no_reply_says_what_is_wrong(self, make, body, error, reason):
        raised = _generate_error(make, _http_response(200, body))
        assert type(raised) is error and str(raised) == f"Failed to generate response: {reason}"

    @pytest.mark.parametrize("refusal, error, reason", [
        (requests.exceptions.InvalidURL("no host"), LLMRequestError, "no host"),
        (requests.exceptions.InvalidHeader("'Bearer sk-secret-key'"), LLMRequestError,
         "the API key contains characters that cannot be sent"),
        (requests.ConnectionError("refused sk-secret-key"), LLMTransportError, "refused [API key]"),
        (requests.ConnectionError(), LLMTransportError, "ConnectionError"),
    ])
    def test_a_request_that_gets_no_answer(self, make, refusal, error, reason):
        raised = _generate_error(make, refusal)
        assert type(raised) is error and str(raised) == f"Failed to generate response: {reason}"


@pytest.mark.parametrize("value, error, reason", [
    (None, LLMEmptyResponseError, "the reply is empty"),
    (" ", LLMEmptyResponseError, "the reply is empty"),
    (5, LLMResponseError, "the reply is not text"),
])
def test_a_reply_field_without_text(value, error, reason):
    answer = _http_response(200, json.dumps({"response": value}).encode())
    raised = _generate_error(lambda key: OllamaAdapter(api_key=key), answer)
    assert type(raised) is error and str(raised) == f"Failed to generate response: {reason}"


@pytest.mark.parametrize("make", [
    lambda: OllamaAdapter(timeout=7.0),
    lambda: OpenAIAdapter(api_key="k", timeout=7.0),
    lambda: AnthropicAdapter(api_key="k", timeout=7.0),
    lambda: OpenAICompatibleAdapter("http://llm.example/v1", "m", timeout=7.0),
], ids=["ollama", "openai", "anthropic", "compatible"])
def test_generate_uses_the_given_timeout(make):
    with patch("services.llm_orchestrator.llm_adapters.requests.Session.post") as post:
        post.return_value = _http_response(200, b'{"error": "x"}')
        with pytest.raises(LLMError):
            make().generate("hi")
    assert post.call_args.kwargs["timeout"] == 7.0


@pytest.mark.parametrize("call", ["check_health", "list_models"])
@pytest.mark.parametrize("make", [p for p in _GENERATING if p.id != "ollama"])
def test_health_and_listing_log_the_reason_without_the_key(make, call, caplog):
    refused = requests.ConnectionError("refused sk-secret-key")
    with patch("services.llm_orchestrator.llm_adapters.requests.Session.get", side_effect=refused):
        getattr(make("sk-secret-key"), call)()
    assert "refused [API key]" in caplog.text


class TestPullFailures:
    """The type and message of a pull that fails."""

    def _failure(self, **post):
        with patch("services.llm_orchestrator.llm_adapters.requests.post", **post):
            with pytest.raises(LLMError) as caught:
                pull_ollama_model("http://ollama:11434", "m")
        return type(caught.value), str(caught.value)

    def test_a_malformed_endpoint(self):
        assert self._failure(side_effect=requests.exceptions.InvalidURL("no host")) == (
            LLMRequestError, "Failed to pull Ollama model m: no host")

    def test_a_connection_that_drops(self):
        response = Mock(ok=True)
        response.iter_lines.side_effect = requests.exceptions.ChunkedEncodingError("cut off")
        assert self._failure(return_value=response) == (LLMTransportError, "Failed to pull Ollama model m: cut off")
        response.close.assert_called_once()

    def test_an_error_body_that_is_no_object(self):
        assert self._failure(return_value=_http_response(403, b"[1]")) == (
            LLMAuthError, "Failed to pull Ollama model m: 403")

    @pytest.mark.parametrize("lines", [[], [b"<html></html>"], [b'{"status": "pulling manifest"}']])
    def test_a_stream_that_ends_before_the_model_is_there(self, lines):
        response = Mock(ok=True)
        response.iter_lines.return_value = lines
        assert self._failure(return_value=response) == (
            LLMTransportError, "Failed to pull Ollama model m: the download ended early")

    def test_a_line_that_is_no_object_is_skipped(self):
        response = Mock(ok=True)
        response.iter_lines.return_value = [b"[1]", b"{}", b'{"status": "success"}']
        progress = []
        with patch("services.llm_orchestrator.llm_adapters.requests.post", return_value=response):
            assert pull_ollama_model("http://ollama:11434", "m", on_progress=lambda *p: progress.append(p))
        assert progress == [("", 0, 0), ("success", 0, 0)]


@patch("services.llm_orchestrator.llm_adapters.requests.Session.get")
def test_ollama_entries_whose_name_is_no_text_are_skipped(mock_get):
    mock_get.return_value = _http_response(200, b'{"models": [{"name": 5}, {"name": ""}, {"name": "a"}]}')
    assert OllamaAdapter().list_models() == ["a"]


class TestPullEnd:
    """A pull whose answer is a stream of its own."""

    def test_an_unknown_charset_does_not_matter(self):
        response = _http_response(200, b'{"status": "success"}\n')
        response.encoding = "no-such-charset"
        response._content_consumed = True
        response.raw = Mock()
        with patch("services.llm_orchestrator.llm_adapters.requests.post", return_value=response):
            assert pull_ollama_model("http://ollama:11434", "m") is True


_NESTED = b"[" * 200_000


@pytest.mark.parametrize("make", _GENERATING)
def test_a_body_nested_too_deeply_is_not_json(make):
    error = _generate_error(make, _http_response(200, _NESTED))
    assert (type(error), str(error)) == (LLMResponseError, "Failed to generate response: the reply is not JSON")
    with patch("services.llm_orchestrator.llm_adapters.requests.Session.get", return_value=_http_response(200, _NESTED)):
        assert make("k").list_models() == []


@pytest.mark.parametrize("make", _GENERATING)
@pytest.mark.parametrize("field", ["message", "detail"])
def test_an_error_body_without_an_error_field_shows_its_reason(make, field):
    error = _generate_error(make, _http_response(200, json.dumps({field: "model not loaded"}).encode()))
    assert (type(error), str(error)) == (
        LLMResponseError, "Failed to generate response: the reply has no text field — model not loaded")


def test_a_password_in_the_endpoint_is_never_shown(caplog):
    endpoint = "http://me:hunter2@gateway"
    answer = _http_response(404, b"{}")
    answer.url = f"{endpoint}/v1/chat/completions"
    error = _generate_error(lambda key: OpenAICompatibleAdapter(f"{endpoint}/v1", "m", api_key=key), answer)
    with patch("services.llm_orchestrator.llm_adapters.requests.post",
               side_effect=requests.HTTPError(f"404 for url: {endpoint}/api/pull")):
        with pytest.raises(LLMError) as caught:
            pull_ollama_model(endpoint, "m")
    with patch("services.llm_orchestrator.llm_adapters.requests.Session.get", side_effect=requests.ConnectionError()):
        OllamaAdapter(endpoint=endpoint).list_models()

    assert "http://gateway" in str(error) and "http://gateway" in str(caught.value)
    assert "hunter2" not in f"{error}{caught.value}{caught.value.__cause__}{caplog.text}"
