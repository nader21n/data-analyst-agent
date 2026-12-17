import asyncio

import pytest
from app.llm import ChatMessage, FakeLLM, LLMBadResponseError


def test_fake_llm_returns_result_and_records_call():
    llm = FakeLLM(["hello world", "second answer"], latency_ms=1.5)

    result = asyncio.run(
        llm.complete(
            [
                ChatMessage(role="system", content="You are helpful."),
                ChatMessage(role="user", content="Say hello"),
            ]
        )
    )

    assert result.text == "hello world"
    assert result.provider == "fake"
    assert result.model == "fake-model"
    assert result.prompt_tokens == 5
    assert result.completion_tokens == 2
    assert result.total_tokens == 7
    assert result.latency_ms == 1.5
    assert len(llm.calls) == 1
    assert llm.calls[0][1].content == "Say hello"


def test_fake_llm_script_exhausted():
    llm = FakeLLM(["only one"])

    asyncio.run(llm.complete([ChatMessage(role="user", content="first")]))

    with pytest.raises(LLMBadResponseError, match="exhausted"):
        asyncio.run(llm.complete([ChatMessage(role="user", content="second")]))


def test_fake_llm_empty_script():
    llm = FakeLLM([])

    with pytest.raises(LLMBadResponseError, match="no scripted responses|exhausted"):
        asyncio.run(llm.complete([ChatMessage(role="user", content="first")]))
