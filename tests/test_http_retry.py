"""Tests for the shared HTTP retry/backoff session builders.

Two kinds: the configured Retry policy itself, and behaviour -- one POST sent through
urllib3's real retry loop with ``HTTPConnectionPool._make_request`` replaced, so each
attempt's outcome is scripted and no socket is opened.
"""
from __future__ import annotations

import io
from unittest import mock

import urllib3
from urllib3.connectionpool import HTTPConnectionPool
from urllib3.exceptions import NewConnectionError

from common.http_retry import build_llm_retry_session, build_mcp_retry_session


def _post_through_retry_loop(session, outcomes):
    """POST once; attempt n gets outcomes[n] ("refused" or an HTTP status).
    Returns (final status, number of attempts)."""
    attempts = []

    def fake_make_request(self, conn, method, url, *args, **kwargs):
        attempts.append(method)
        outcome = outcomes[len(attempts) - 1]
        if outcome == "refused":
            raise NewConnectionError(conn, "connection refused")
        return urllib3.HTTPResponse(body=io.BytesIO(b"{}"), status=outcome, preload_content=False,
                                    request_method=method)

    with mock.patch.object(HTTPConnectionPool, "_make_request", fake_make_request):
        response = session.post("http://mcp.invalid:1/mcp", json={}, timeout=5)
    return response.status_code, len(attempts)


def _retry_config(session):
    adapter = session.get_adapter("https://example.com")
    return adapter.max_retries


class TestLlmRetrySession:
    def test_retries_connection_and_read_failures(self):
        retry = _retry_config(build_llm_retry_session())
        assert retry.total == 3
        assert retry.connect == 3
        assert retry.read == 3

    def test_retries_transient_status_codes_not_client_errors(self):
        retry = _retry_config(build_llm_retry_session())
        assert 503 in retry.status_forcelist
        assert 502 in retry.status_forcelist
        assert 504 in retry.status_forcelist
        # 4xx must never be in the retry set -- retrying a bad request/auth
        # failure just wastes time, it will never succeed.
        assert 400 not in retry.status_forcelist
        assert 401 not in retry.status_forcelist
        assert 404 not in retry.status_forcelist

    def test_a_server_cannot_make_the_call_wait(self):
        # urllib3 otherwise retries a 429 that says Retry-After, and sleeps that long.
        outcomes = [429, 200]

        def refuse(self, conn, method, url, *args, **kwargs):
            return urllib3.HTTPResponse(body=io.BytesIO(b"{}"), status=outcomes.pop(0), preload_content=False,
                                        headers={"Retry-After": "3600"}, request_method=method)

        with mock.patch.object(HTTPConnectionPool, "_make_request", refuse), mock.patch("time.sleep") as sleep:
            assert build_llm_retry_session().post("http://llm.invalid:1/", json={}).status_code == 429
        sleep.assert_not_called()

    def test_custom_retry_count_is_respected(self):
        retry = _retry_config(build_llm_retry_session(retries=5))
        assert retry.total == 5
        assert retry.connect == 5


class TestLlmRetryBehaviour:
    def test_allowed_methods_include_post(self):
        assert "POST" in _retry_config(build_llm_retry_session()).allowed_methods

    def test_a_post_is_retried_after_a_refused_connection_and_a_503(self):
        session = build_llm_retry_session(backoff_factor=0)
        assert _post_through_retry_loop(session, ["refused", 503, 200]) == (200, 3)

    def test_allowed_methods_include_get(self):
        assert "GET" in _retry_config(build_llm_retry_session()).allowed_methods

    def test_an_exhausted_503_is_returned_not_raised(self):
        session = build_llm_retry_session(retries=2, backoff_factor=0)
        assert _post_through_retry_loop(session, [503, 503, 503]) == (503, 3)

    def test_a_400_is_not_retried(self):
        session = build_llm_retry_session(backoff_factor=0)
        assert _post_through_retry_loop(session, [400, 200]) == (400, 1)


class TestBackoff:
    def test_each_session_uses_the_given_backoff(self):
        assert _retry_config(build_llm_retry_session(backoff_factor=0.25)).backoff_factor == 0.25
        assert _retry_config(build_mcp_retry_session(backoff_factor=0.25)).backoff_factor == 0.25


class TestMcpRetryBehaviour:
    def test_a_refused_connection_is_retried(self):
        session = build_mcp_retry_session(backoff_factor=0)
        assert _post_through_retry_loop(session, ["refused", 200]) == (200, 2)

    def test_a_503_is_not_retried(self):
        """The request reached the server, which may already be acting on it."""
        session = build_mcp_retry_session(backoff_factor=0)
        assert _post_through_retry_loop(session, [503, 200]) == (503, 1)


class TestMcpRetrySession:
    def test_retries_only_connection_failures(self):
        """A tool call can trigger a real side-effecting action (e.g.
        run_docking); retrying a read timeout or 5xx risks firing it twice,
        so only connection-establishment failures (request never reached
        the server) are retried here."""
        retry = _retry_config(build_mcp_retry_session())
        assert retry.total == 3
        assert retry.connect == 3
        assert retry.read == 0
        assert retry.status == 0

    def test_does_not_retry_any_status_code(self):
        retry = _retry_config(build_mcp_retry_session())
        assert not retry.status_forcelist


class TestSessionsAreIndependent:
    def test_each_call_returns_a_fresh_session(self):
        """Sessions carry connection pools -- callers must each get their
        own, not share mutable state."""
        a = build_mcp_retry_session()
        b = build_mcp_retry_session()
        assert a is not b
