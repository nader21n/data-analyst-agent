"""Optional Langfuse tracing. No-op when keys are not configured."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from app.config import Settings, get_settings

try:
    from langfuse import Langfuse
except ImportError:  # pragma: no cover
    Langfuse = None  # type: ignore[assignment]


_tracer: "Tracer | None" = None


class Tracer:
    def __init__(self, settings: Settings) -> None:
        self.client = None
        if Langfuse is not None and settings.langfuse_public_key and settings.langfuse_secret_key:
            self.client = Langfuse(
                public_key=settings.langfuse_public_key,
                secret_key=settings.langfuse_secret_key,
                host=(settings.langfuse_host or settings.langfuse_base_url or "").rstrip("/")
                or None,
            )

    @contextmanager
    def trace(self, name: str, input: Any) -> Iterator[Any]:
        if self.client is None:
            yield None
            return
        with self.client.start_as_current_observation(
            name=name,
            as_type="agent",
            input=input,
        ) as span:
            yield span

    def flush(self) -> None:
        if self.client is not None:
            self.client.flush()


def get_tracer(settings: Settings | None = None) -> Tracer:
    global _tracer
    if _tracer is None:
        _tracer = Tracer(settings or get_settings())
    return _tracer


def reset_tracer() -> None:
    global _tracer
    _tracer = None
