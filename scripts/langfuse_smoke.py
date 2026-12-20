"""Open a Langfuse smoke trace and flush it. Prints status only, never keys."""

import contextlib
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.observability import get_tracer, reset_tracer


def main() -> int:
    reset_tracer()
    tracer = get_tracer()
    print("langfuse_configured", tracer.client is not None)
    if tracer.client is None:
        print("langfuse_smoke_skip")
        return 2

    try:
        with tracer.trace("langfuse-smoke", input={"smoke": True}) as span:
            if span is not None and hasattr(span, "update_output"):
                span.update_output({"ok": True})
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            tracer.flush()
        output = stderr.getvalue()
        if "401" in output or "Unauthorized" in output:
            print("langfuse_smoke_failed_auth")
            return 1
    except Exception as exc:
        print("langfuse_smoke_failed", type(exc).__name__)
        return 1

    print("langfuse_smoke_flush_done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
