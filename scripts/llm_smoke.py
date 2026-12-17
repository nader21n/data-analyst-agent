# smoke: not collected by CI
import asyncio

from app.config import get_settings
from app.llm import ChatMessage
from app.llm_clients import FallbackLLMClient, OpenAICompatibleClient

PROMPT = "Reply with exactly: OK"
SHORT = 200


def _client(base_url, api_key, model, timeout, provider, max_tokens=512):
    return OpenAICompatibleClient(
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout_seconds=timeout,
        max_tokens=max_tokens,
        provider=provider,
    )


async def _call(client, label):
    try:
        result = await client.complete([ChatMessage(role="user", content=PROMPT)])
        print(f"{label}: ok provider={result.provider} model={result.model}")
        print(
            f"{label}: tokens prompt={result.prompt_tokens} "
            f"completion={result.completion_tokens} total={result.total_tokens}"
        )
        print(f"{label}: latency_ms={result.latency_ms:.2f}")
        print(f"{label}: reply={' '.join(result.text.split())[:SHORT]}")
        return result
    except Exception as exc:
        status = getattr(exc, "status_code", None)
        print(f"{label}: error {type(exc).__name__} status={status}")
        return None
    finally:
        await client.aclose()


async def main():
    settings = get_settings()
    missing = [
        name
        for name, key in (
            ("GROQ_API_KEY", settings.groq_api_key),
            ("GOOGLE_API_KEY", settings.google_api_key),
        )
        if not key
    ]
    if missing:
        print("missing keys:", ", ".join(missing))
        return 2

    groq = _client(
        "https://api.groq.com/openai/v1",
        settings.groq_api_key,
        settings.groq_model,
        settings.llm_timeout_seconds,
        "groq",
        settings.llm_max_tokens,
    )
    google = _client(
        "https://generativelanguage.googleapis.com/v1beta/openai",
        settings.google_api_key,
        settings.google_model,
        settings.llm_timeout_seconds,
        "google",
        settings.llm_max_tokens,
    )
    results = [await _call(groq, "groq"), await _call(google, "google")]

    bad = _client(
        "https://wrong.invalid/v1",
        settings.groq_api_key,
        settings.groq_model,
        5.0,
        "groq",
        settings.llm_max_tokens,
    )
    backup = _client(
        "https://api.groq.com/openai/v1",
        settings.groq_api_key,
        settings.groq_model,
        settings.llm_timeout_seconds,
        "groq",
        settings.llm_max_tokens,
    )
    fallback = FallbackLLMClient(bad, backup)
    fallback_result = await _call(fallback, "fallback")
    if fallback_result is not None:
        print(f"fallback: used={fallback_result.provider} model={fallback_result.model}")

    ok = all(result is not None for result in results) and fallback_result is not None
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
