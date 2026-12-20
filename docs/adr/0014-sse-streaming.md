# ADR 0014: SSE streaming for /ask/stream

Status: Implemented (streaming updates, not token-level LLM streaming).

## Contract

- `POST /ask/stream` with the same auth and JSON body as `/ask`.
- Returns `text/event-stream`.
- Emits `data: <LangGraph updates JSON>` for each update, then `event: done`.
- On failure: `event: error` with a generic error code; no secrets/SQL.
- The executor still enforces READ ONLY, 5s timeout, 200-row cap, and truncation.

## Why SSE

The user gets partial workflow visibility (guard/execution/repair) without building a
custom WebSocket protocol. It is not a model token stream; LangGraph updates are the unit.

## Limits

- Not human approval; approval is a later phase.
- No Langfuse integration yet.
- No rate limiting yet.
