# ADR 0016: Optional Langfuse tracing

Status: Implemented (optional; no-op without keys).

- `app/observability.py` creates a Langfuse client only when `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` are set.
- `/ask` and `/ask/stream` open an agent observation/trace named `ask` / `ask_stream`; output status is attached when available.
- `app/main.py` flushes Langfuse on shutdown.
- No keys in tests; the no-op path is the default here. Do not commit keys.
- Langfuse v5 uses the OTel-based client API; the exact SDK version is pinned in requirements.

## Env alias

Accepts `LANGFUSE_HOST` or `LANGFUSE_BASE_URL`. `LANGFUSE_HOST` wins if both are set; a trailing slash is stripped.
