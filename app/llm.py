from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol


class LLMError(RuntimeError):
    def __init__(self, message: str, *, provider: str | None = None) -> None:
        super().__init__(message)
        self.provider = provider


class LLMNotConfigured(LLMError):
    pass


class LLMTimeoutError(LLMError):
    pass


class LLMRateLimitError(LLMError):
    def __init__(
        self,
        message: str,
        *,
        retry_after: float | None = None,
        provider: str | None = None,
    ) -> None:
        super().__init__(message, provider=provider)
        self.retry_after = retry_after


class LLMAuthError(LLMError):
    pass


class LLMBadResponseError(LLMError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        provider: str | None = None,
    ) -> None:
        super().__init__(message, provider=provider)
        self.status_code = status_code


Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str


@dataclass(frozen=True)
class LLMResult:
    text: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class LLMClient(Protocol):
    async def complete(self, messages: Sequence[ChatMessage]) -> LLMResult: ...

    async def aclose(self) -> None: ...


def _fake_token_count(text: str) -> int:
    return len(text.split())


@dataclass
class FakeLLM:
    responses: Sequence[str]
    provider: str = "fake"
    model: str = "fake-model"
    latency_ms: float = 0.0
    calls: list[tuple[ChatMessage, ...]] = field(default_factory=list)

    _responses: tuple[str, ...] = field(init=False, repr=False)
    _index: int = field(init=False, default=0, repr=False)

    def __post_init__(self) -> None:
        self._responses = tuple(self.responses)

    async def complete(self, messages: Sequence[ChatMessage]) -> LLMResult:
        self.calls.append(tuple(messages))
        if self._index >= len(self._responses):
            raise LLMBadResponseError("FakeLLM script exhausted")
        text = self._responses[self._index]
        self._index += 1
        prompt_tokens = sum(_fake_token_count(message.content) for message in messages)
        completion_tokens = _fake_token_count(text)
        return LLMResult(
            text=text,
            provider=self.provider,
            model=self.model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=self.latency_ms,
        )

    async def aclose(self) -> None:
        return None
