import asyncio
import json
import logging

import httpx
import pytest
from app.config import Settings
from app.llm import (
    ChatMessage,
    LLMAuthError,
    LLMBadResponseError,
    LLMNotConfigured,
    LLMRateLimitError,
)
from app.llm_clients import FallbackLLMClient, OpenAICompatibleClient, build_llm_client


def _response(text: str = "hello world", prompt: int = 5, completion: int = 2):
    return {
        "id": "test",
        "object": "chat.completion",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": prompt + completion,
        },
    }


def _client(
    transport,
    provider: str,
    model: str,
    *,
    retry_attempts: int = 1,
    retry_base_seconds: float = 0.0,
):
    base_url = (
        "https://api.groq.com/openai/v1"
        if provider == "groq"
        else "https://generativelanguage.googleapis.com/v1beta/openai"
    )
    return OpenAICompatibleClient(
        base_url=base_url,
        api_key="test-key",
        model=model,
        timeout_seconds=1.0,
        max_tokens=16,
        provider=provider,
        retry_attempts=retry_attempts,
        retry_base_seconds=retry_base_seconds,
        transport=transport,
    )


@pytest.mark.parametrize(
    ("provider", "base_url", "path"),
    [
        ("groq", "https://api.groq.com/openai/v1", "/openai/v1/chat/completions"),
        (
            "google",
            "https://generativelanguage.googleapis.com/v1beta/openai",
            "/v1beta/openai/chat/completions",
        ),
    ],
)
def test_request_shape_and_response_parsing(provider, base_url, path):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"] = request.method
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_response())

    async def scenario():
        client = _client(httpx.MockTransport(handler), provider, "test-model")
        try:
            return await client.complete(
                [
                    ChatMessage(role="system", content="system prompt"),
                    ChatMessage(role="user", content="user question"),
                ]
            )
        finally:
            await client.aclose()

    result = asyncio.run(scenario())

    assert seen["method"] == "POST"
    assert seen["url"].endswith(path)
    assert seen["authorization"] == "Bearer test-key"
    assert seen["body"]["model"] == "test-model"
    assert seen["body"]["max_tokens"] == 16
    assert seen["body"]["messages"] == [
        {"role": "system", "content": "system prompt"},
        {"role": "user", "content": "user question"},
    ]
    assert result.text == "hello world"
    assert result.provider == provider
    assert result.model == "test-model"
    assert result.prompt_tokens == 5
    assert result.completion_tokens == 2
    assert result.total_tokens == 7


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (401, LLMAuthError),
        (429, LLMRateLimitError),
        (500, LLMBadResponseError),
    ],
)
def test_error_mapping(status, expected):
    async def scenario():
        def handler(request: httpx.Request) -> httpx.Response:
            headers = {"Retry-After": "2"} if status == 429 else {}
            return httpx.Response(status, json={"error": "nope"}, headers=headers)

        client = _client(httpx.MockTransport(handler), "groq", "test-model")
        try:
            await client.complete([ChatMessage(role="user", content="question")])
        finally:
            await client.aclose()

    with pytest.raises(expected) as exc_info:
        asyncio.run(scenario())

    if status == 429:
        assert exc_info.value.retry_after == 2.0
    if status == 500:
        assert exc_info.value.status_code == 500


def test_malformed_response_maps_to_bad_response():
    async def scenario():
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                content=b"not-json",
                headers={"content-type": "application/json"},
            )

        client = _client(httpx.MockTransport(handler), "groq", "test-model")
        try:
            await client.complete([ChatMessage(role="user", content="question")])
        finally:
            await client.aclose()

    with pytest.raises(LLMBadResponseError) as exc_info:
        asyncio.run(scenario())

    assert exc_info.value.status_code == 200


def test_fallback_on_500_uses_backup():
    backup_called = {"value": False}

    def primary(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "primary down"})

    def backup(request: httpx.Request) -> httpx.Response:
        backup_called["value"] = True
        return httpx.Response(200, json=_response("from backup"))

    async def scenario():
        primary_client = _client(httpx.MockTransport(primary), "groq", "primary-model")
        backup_client = _client(httpx.MockTransport(backup), "google", "backup-model")
        fallback = FallbackLLMClient(primary_client, backup_client)
        try:
            return await fallback.complete([ChatMessage(role="user", content="question")])
        finally:
            await fallback.aclose()

    result = asyncio.run(scenario())

    assert backup_called["value"] is True
    assert result.provider == "google"
    assert result.text == "from backup"


def test_fallback_on_timeout_uses_backup():
    def primary(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timeout")

    def backup(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_response("from backup"))

    async def scenario():
        primary_client = _client(httpx.MockTransport(primary), "groq", "primary-model")
        backup_client = _client(httpx.MockTransport(backup), "google", "backup-model")
        fallback = FallbackLLMClient(primary_client, backup_client)
        try:
            return await fallback.complete([ChatMessage(role="user", content="question")])
        finally:
            await fallback.aclose()

    result = asyncio.run(scenario())

    assert result.provider == "google"
    assert result.text == "from backup"


def test_fallback_on_rate_limit_uses_backup():
    def primary(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate limited"}, headers={"Retry-After": "1"})

    def backup(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_response("from backup"))

    async def scenario():
        primary_client = _client(httpx.MockTransport(primary), "groq", "primary-model")
        backup_client = _client(httpx.MockTransport(backup), "google", "backup-model")
        fallback = FallbackLLMClient(primary_client, backup_client)
        try:
            return await fallback.complete([ChatMessage(role="user", content="question")])
        finally:
            await fallback.aclose()

    result = asyncio.run(scenario())

    assert result.provider == "google"
    assert result.text == "from backup"


def test_no_fallback_on_auth_error():
    backup_called = {"value": False}

    def primary(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "unauthorized"})

    def backup(request: httpx.Request) -> httpx.Response:
        backup_called["value"] = True
        return httpx.Response(200, json=_response())

    async def scenario():
        primary_client = _client(httpx.MockTransport(primary), "groq", "primary-model")
        backup_client = _client(httpx.MockTransport(backup), "google", "backup-model")
        fallback = FallbackLLMClient(primary_client, backup_client)
        try:
            await fallback.complete([ChatMessage(role="user", content="question")])
        finally:
            await fallback.aclose()

    with pytest.raises(LLMAuthError):
        asyncio.run(scenario())

    assert backup_called["value"] is False


def test_no_secrets_in_exception_text(caplog):
    secret_key = "test-key"
    secret_prompt = "secret prompt text"
    secret_answer = "secret answer text"

    def primary(request: httpx.Request) -> httpx.Response:
        body = json.dumps(
            {
                "error": {
                    "message": f"{secret_prompt} {secret_answer}",
                }
            }
        ).encode()
        return httpx.Response(
            401,
            content=body,
            headers={"content-type": "application/json"},
        )

    def backup(request: httpx.Request) -> httpx.Response:
        raise AssertionError("backup should not be called on auth error")

    async def scenario():
        primary_client = _client(httpx.MockTransport(primary), "groq", "primary-model")
        backup_client = _client(httpx.MockTransport(backup), "google", "backup-model")
        fallback = FallbackLLMClient(primary_client, backup_client)
        try:
            await fallback.complete([ChatMessage(role="user", content=secret_prompt)])
        finally:
            await fallback.aclose()

    caplog.set_level(logging.INFO)
    with pytest.raises(LLMAuthError) as exc_info:
        asyncio.run(scenario())

    assert secret_key not in str(exc_info.value)
    assert secret_prompt not in str(exc_info.value)
    assert secret_answer not in str(exc_info.value)
    assert secret_key not in caplog.text
    assert secret_prompt not in caplog.text
    assert secret_answer not in caplog.text


def test_no_secrets_in_logs_or_exception_text(caplog):
    secret_key = "test-key"
    secret_prompt = "secret prompt text"
    secret_answer = "secret answer text"

    def primary(request: httpx.Request) -> httpx.Response:
        body = json.dumps(
            {
                "error": {
                    "message": f"{secret_prompt} {secret_answer}",
                }
            }
        ).encode()
        return httpx.Response(
            500,
            content=body,
            headers={"content-type": "application/json"},
        )

    def backup(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_response("from backup"))

    async def scenario():
        primary_client = _client(httpx.MockTransport(primary), "groq", "primary-model")
        backup_client = _client(httpx.MockTransport(backup), "google", "backup-model")
        fallback = FallbackLLMClient(primary_client, backup_client)
        try:
            return await fallback.complete([ChatMessage(role="user", content=secret_prompt)])
        finally:
            await fallback.aclose()

    caplog.set_level(logging.INFO)
    result = asyncio.run(scenario())

    assert result.text == "from backup"
    assert secret_key not in caplog.text
    assert secret_prompt not in caplog.text
    assert secret_answer not in caplog.text
    assert "Bearer" not in caplog.text


def _settings(
    *, groq: str | None = "test-groq-key", google: str | None = "test-google-key"
) -> Settings:
    return Settings(
        env="test",
        api_keys="test-key-1",
        groq_api_key=groq,
        google_api_key=google,
        llm_primary_provider="groq",
        llm_backup_provider="google",
    )


def test_build_llm_client_single_provider_uses_groq() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, json=_response("from groq"))

    client = build_llm_client(
        _settings(groq="test-groq-key", google=None), transport=httpx.MockTransport(handler)
    )
    try:
        result = asyncio.run(client.complete([ChatMessage(role="user", content="question")]))
    finally:
        asyncio.run(client.aclose())

    assert isinstance(client, OpenAICompatibleClient)
    assert result.provider == "groq"
    assert seen["url"].endswith("/openai/v1/chat/completions")


def test_build_llm_client_requires_at_least_one_provider() -> None:
    with pytest.raises(LLMNotConfigured):
        build_llm_client(_settings(groq=None, google=None))


def test_retries_500_then_success():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(500, json={"error": "temporary"})
        return httpx.Response(200, json=_response("recovered"))

    async def scenario():
        client = _client(
            httpx.MockTransport(handler),
            "groq",
            "test-model",
            retry_attempts=2,
            retry_base_seconds=0,
        )
        try:
            return await client.complete([ChatMessage(role="user", content="question")])
        finally:
            await client.aclose()

    result = asyncio.run(scenario())
    assert calls["count"] == 2
    assert result.text == "recovered"


def test_retries_429_then_success():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(429, json={"error": "rate limited"})
        return httpx.Response(200, json=_response("recovered"))

    async def scenario():
        client = _client(
            httpx.MockTransport(handler),
            "groq",
            "test-model",
            retry_attempts=2,
            retry_base_seconds=0,
        )
        try:
            return await client.complete([ChatMessage(role="user", content="question")])
        finally:
            await client.aclose()

    result = asyncio.run(scenario())
    assert calls["count"] == 2
    assert result.text == "recovered"
