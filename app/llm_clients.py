import asyncio
import logging
import time
from collections.abc import Sequence

import httpx
from app.llm import (
    ChatMessage,
    LLMAuthError,
    LLMBadResponseError,
    LLMClient,
    LLMError,
    LLMNotConfigured,
    LLMRateLimitError,
    LLMResult,
    LLMTimeoutError,
)

logger = logging.getLogger("app.llm_clients")

_BASE_URLS = {
    "groq": "https://api.groq.com/openai/v1",
    "google": "https://generativelanguage.googleapis.com/v1beta/openai",
}


def build_llm_client(settings, *, transport: httpx.AsyncBaseTransport | None = None) -> LLMClient:
    from app.config import Settings

    if not isinstance(settings, Settings):
        raise TypeError("settings must be an app.config.Settings instance")

    clients: list[OpenAICompatibleClient] = []
    for provider, model_key in (
        (settings.llm_primary_provider, "groq_model"),
        (settings.llm_backup_provider, "google_model"),
    ):
        try:
            api_key = settings.require_llm_api_key(provider)
        except LLMNotConfigured:
            continue
        clients.append(
            OpenAICompatibleClient(
                base_url=_BASE_URLS[provider],
                api_key=api_key,
                model=getattr(settings, model_key),
                timeout_seconds=settings.llm_timeout_seconds,
                max_tokens=settings.llm_max_tokens,
                provider=provider,
                retry_attempts=settings.llm_retry_attempts,
                retry_base_seconds=settings.llm_retry_base_seconds,
                transport=transport,
            )
        )

    if not clients:
        raise LLMNotConfigured("No LLM provider is configured")
    if len(clients) == 1:
        return clients[0]
    return FallbackLLMClient(clients[0], clients[1])


class OpenAICompatibleClient:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float,
        max_tokens: int,
        provider: str,
        retry_attempts: int = 1,
        retry_base_seconds: float = 0.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/") + "/"
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._max_tokens = max_tokens
        self._provider = provider
        self._retry_attempts = max(1, retry_attempts)
        self._retry_base_seconds = retry_base_seconds
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            timeout=timeout_seconds,
            transport=transport,
        )

    async def complete(self, messages: Sequence[ChatMessage]) -> LLMResult:  # type: ignore[name-defined]
        if not self._api_key:
            raise LLMNotConfigured(f"{self._provider.upper()}_API_KEY is not configured")

        payload = {
            "model": self._model,
            "messages": [
                {"role": message.role, "content": message.content} for message in messages
            ],
            "max_tokens": self._max_tokens,
        }
        last_error: LLMError | None = None
        for attempt in range(self._retry_attempts):
            started = time.perf_counter()
            try:
                response = await self._client.post(
                    "chat/completions",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json=payload,
                )
            except httpx.TimeoutException as exc:
                last_error = LLMTimeoutError("LLM request timed out", provider=self._provider)
                if attempt < self._retry_attempts - 1:
                    await asyncio.sleep(self._retry_base_seconds * (2**attempt))
                    continue
                raise last_error from exc
            except httpx.HTTPError as exc:
                last_error = LLMBadResponseError("LLM request failed", provider=self._provider)
                if attempt < self._retry_attempts - 1:
                    await asyncio.sleep(self._retry_base_seconds * (2**attempt))
                    continue
                raise last_error from exc

            latency_ms = round((time.perf_counter() - started) * 1000, 2)

            if response.status_code in (401, 403):
                raise LLMAuthError(
                    f"LLM authentication failed ({response.status_code})",
                    provider=self._provider,
                )
            if response.status_code == 429:
                retry_after = self._retry_after(response)
                if attempt < self._retry_attempts - 1:
                    await asyncio.sleep(
                        min(
                            retry_after if retry_after is not None else self._retry_base_seconds,
                            5.0,
                        )
                        * (2**attempt)
                    )
                    continue
                raise LLMRateLimitError(
                    "LLM rate limit exceeded",
                    retry_after=retry_after,
                    provider=self._provider,
                )
            if response.status_code >= 500:
                last_error = LLMBadResponseError(
                    f"LLM server error ({response.status_code})",
                    status_code=response.status_code,
                    provider=self._provider,
                )
                if attempt < self._retry_attempts - 1:
                    await asyncio.sleep(self._retry_base_seconds * (2**attempt))
                    continue
                raise last_error
            if response.status_code != 200:
                raise LLMBadResponseError(
                    f"LLM request failed ({response.status_code})",
                    status_code=response.status_code,
                    provider=self._provider,
                )

        try:
            data = response.json()
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
            prompt_tokens = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
            completion_tokens = int(
                usage.get("completion_tokens") or usage.get("output_tokens") or 0
            )
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMBadResponseError(
                "Invalid chat completion response",
                status_code=response.status_code,
                provider=self._provider,
            ) from exc

        if not isinstance(text, str):
            raise LLMBadResponseError(
                "Invalid chat completion content",
                status_code=response.status_code,
                provider=self._provider,
            )

        return LLMResult(
            text=text,
            provider=self._provider,
            model=self._model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
        )

    @staticmethod
    def _retry_after(response: httpx.Response) -> float | None:
        value = response.headers.get("retry-after")
        if value is None:
            return None
        try:
            return float(value)
        except ValueError:
            return None

    async def aclose(self) -> None:
        await self._client.aclose()


class FallbackLLMClient:
    def __init__(self, primary: LLMClient, backup: LLMClient) -> None:  # type: ignore[name-defined]
        self._primary = primary
        self._backup = backup

    async def complete(self, messages: Sequence[ChatMessage]) -> LLMResult:  # type: ignore[name-defined]
        last_error: LLMError | None = None
        for name, client in (("primary", self._primary), ("backup", self._backup)):
            try:
                result = await client.complete(messages)
                logger.info(
                    "llm_success attempt=%s provider=%s model=%s prompt_tokens=%d "
                    "completion_tokens=%d latency_ms=%.2f",
                    name,
                    result.provider,
                    result.model,
                    result.prompt_tokens,
                    result.completion_tokens,
                    result.latency_ms,
                )
                return result
            except LLMNotConfigured as exc:
                last_error = exc
                logger.warning("llm_unconfigured attempt=%s provider=%s", name, exc.provider)
                continue
            except (LLMTimeoutError, LLMRateLimitError, LLMBadResponseError) as exc:
                if (
                    isinstance(exc, LLMBadResponseError)
                    and exc.status_code is not None
                    and exc.status_code < 500
                ):
                    raise
                last_error = exc
                logger.warning(
                    "llm_transient_error attempt=%s provider=%s error=%s status=%s",
                    name,
                    exc.provider,
                    type(exc).__name__,
                    getattr(exc, "status_code", None),
                )
                continue
            except LLMError:
                raise

        assert last_error is not None
        logger.error("llm_all_providers_failed error=%s", type(last_error).__name__)
        raise last_error

    async def aclose(self) -> None:
        await self._primary.aclose()
        await self._backup.aclose()
