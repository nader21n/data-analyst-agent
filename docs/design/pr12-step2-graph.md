# PR #12 — Step 2: LangGraph graph implementation (boundary)

Status: Implemented (graph + fake-driven tests). No `/ask`, no real LLM/DB/executor wiring.

## What exists

- `app/agent/state.py` — `AgentState` with execution/repair counters.
- `app/agent/executor.py` — `Executor` protocol and `ExecutionResult`.
- `app/agent/nodes.py` — normalize/generate/guard/repair/execute/retry/answer/refuse/repair_limit/error.
- `app/agent/graph.py` — `StateGraph`, conditional routing, `run_agent`.
- `tests/test_agent_graph.py` — 7 control-flow tests with fakes.
- `requirements.txt` — `langgraph==1.3.5`.

## Decisions adopted

- `MAX_REPAIRS = 2`; `MAX_EXECUTION_RETRIES = 1`.
- Execution attempt increments once per `execute` call; retry node only routes.
- Every SQL candidate is guarded before execution; repaired SQL re-enters guard.
- Guard denial is `GUARD_REFUSED`; transient executor error is `RETRY`; non-transient is `EXECUTION_ERROR`.
- Truncation is explicit (`TRUNCATED`).
- No checkpointer; no real external calls in tests.

## Test matrix

| Test | Proves |
|---|---|
| OK path | one execute, OK, rows |
| Guard refusal | executor not called |
| Repair once | parse error -> repair -> guard -> OK |
| Repair limit | stops before execution |
| Transient retry | same SQL retried once, then OK |
| Execution error | retries exhausted -> EXECUTION_ERROR |
| Truncation | explicit TRUNCATED |

## Boundary / not done

- `POST /ask` is not wired.
- Real LLM provider wiring is not wired.
- Real DB/executor is not wired; Step 5 executor boundary is still missing.
- A green graph test is not proof of API, real model, real DB, or executor behavior.

## Next

1. Nader approves design defaults and executor boundary.
2. Implement executor boundary (Step 5) first.
3. Then wire `/ask` with injected LLM/executor and explicit HTTP mapping.
4. Do not merge without explicit merge authorization.
