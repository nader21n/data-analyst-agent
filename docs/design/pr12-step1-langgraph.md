# PR #12 — Step 1: LangGraph design review

- Status: Design review (no implementation code yet)
- Date: 2026-12-19
- Scope: PR #12 agent workflow design. Executor/row-cap is Step 5 and is out of scope here.
- Deciders: Nader Walid; reviewer

## 1. Goal

Design a LangGraph workflow that takes a natural-language question, generates SQL,
runs the existing fail-closed guard, executes only guarded SQL, and returns a clear
status. Safety and bounded repair come before convenience.

Non-goals for Step 1:

- no LangGraph dependency installed yet;
- no executor row-cap code (Step 5);
- no new tables/roles;
- no model/provider changes;
- no claim that repair can fix a security refusal.

## 2. Official LangGraph API verified (2026-12-19)

Sources:

- Graph API overview: https://docs.langchain.com/oss/python/langgraph/graph-api
- State: https://docs.langchain.com/oss/python/langgraph/graph-api-state
- Control flow: https://docs.langchain.com/oss/python/langgraph/graph-api-control-flow

Verified facts used here:

- `StateGraph` is the main builder, parameterized by a state schema.
- Nodes are functions that read state and return partial updates.
- `START`/`END` are virtual entry/terminal nodes; every path needs an entry and a terminal.
- `add_node`, `add_edge`, and `add_conditional_edges` define flow.
- `compile()` checks structure (entry point, existing nodes) and must happen before `invoke`.
- Conditional edges can return a node name, `END`, a list, or `Send` for fan-out.
- State uses channels/reducers; nodes return partial updates.
- Runtime context can pass dependencies (model/DB/guard) without putting them in state.
- For this design, use static edges + conditional edges; do not mix `Command` routing with static edges from the same node.

LangGraph is not installed in the project yet. The design does not choose a version here;
pin it after the design review and before code.

## 3. Design goals

1. A guard denial never executes SQL.
2. Every candidate SQL, including repaired SQL, goes through the guard again.
3. Repair is bounded and visible (`repairs` count).
4. The user gets a stable status, not a stack trace.
5. No secrets/prompts/answers in logs or API errors.
6. Truncation is explicit, not silent.

## 4. Proposed state

Recommended channels:

- `request_id` (string, correlation id)
- `question` (string)
- `schema_context` (string or structured summary; bounded)
- `sql` (string | null)
- `guard_result` (object/string; no raw SQL in logs)
- `execution_result` (object/string; no secrets)
- `status` (string enum)
- `attempts` (int)
- `repair_count` (int)
- `last_error` (string | null; sanitized)
- `final_answer` (string | null)
- `timings` (object; optional)

Reducers: last-write-wins for most fields; use an append-only list only if you truly need
an audit trail, and keep it bounded. Do not put full prompts/answers/secrets in state
if they can be avoided; runtime context is better for dependencies.

## 5. Nodes and edges (text design)

```text
START
  -> normalize_question
  -> generate_sql
  -> guard_sql
  -> decide_guard
       REFUSE -> refuse_end
       PASS -> execute_sql
  -> execute_sql
  -> decide_execution
       OK -> answer_end
       TRUNCATED -> answer_end
       TRANSIENT_DB -> retry_execution (bounded) -> execute_sql
       REPAIRABLE -> repair_sql (bounded) -> guard_sql
       FATAL_DB -> error_end
  -> repair_sql
  -> guard_sql
```

Rules:

- `normalize_question` is cheap and does not call the model.
- `generate_sql` calls the model with schema/context, not secrets.
- `guard_sql` is mandatory after every SQL candidate, including repaired SQL.
- `decide_guard`:
  - any guard denial -> `REFUSE` (no execution);
  - pass -> `execute_sql`.
- `execute_sql` uses the Step 5 execution boundary (N+1/201, READ ONLY, timeout)
  when implemented; Step 1 defines the contract only.
- `decide_execution`:
  - `OK`/`TRUNCATED` -> answer;
  - transient DB error -> bounded retry with same SQL;
  - repairable SQL/schema/LLM error -> `repair_sql` only if `repair_count < MAX_REPAIRS`;
  - otherwise final error/refusal.
- `repair_sql` asks for a corrected candidate and must return to `guard_sql`; it never executes directly.
- `MAX_REPAIRS` is a design constant (propose 2); `MAX_EXECUTION_RETRIES` propose 1.
- `refuse_end`/`error_end` are terminal; no implicit fallback to a second model/provider.

## 6. REFUSE vs REPAIRABLE

| Case | Classification | Next | Final status |
|---|---|---|---|
| Guard denial: relation/function/cast/limit/offset/recursive/TABLESAMPLE/array subquery/niladic/system_user | REFUSE | no execution | `GUARD_REFUSED` |
| Repeated guard refusal after repair | REFUSE | stop | `GUARD_REFUSED` |
| LLM syntax/parse error or invalid SQL candidate | REPAIRABLE | repair (bounded) | repaired or `GUARD_REFUSED`/`REPAIR_LIMIT` |
| Unknown column/indicator with clear schema evidence | REPAIRABLE (candidate) | repair (bounded) | repaired or `REPAIR_LIMIT` |
| Transient DB error (deadlock/serialization/connection) | RETRY (same SQL) | retry bounded | `EXECUTION_ERROR` if exhausted |
| Non-transient DB error | EXECUTION_ERROR | stop | `EXECUTION_ERROR` |
| Execution returned 201/200 with truncation | OK/TRUNCATED | answer | `TRUNCATED` |
| Timeout/cancel | EXECUTION_ERROR/CANCELLED | stop | `EXECUTION_ERROR`/`CANCELLED` |

Repair must never turn a security refusal into an allowed query. If the guard still
denies the repaired candidate, it is a refusal, not a retry.

## 7. Statuses and HTTP mapping (proposal)

Internal statuses: `RUNNING`, `REPAIRING`, `RETRYING`.

Public statuses: `OK`, `TRUNCATED`, `GUARD_REFUSED`, `REPAIR_LIMIT`, `EXECUTION_ERROR`, `CANCELLED`.

Proposed HTTP mapping:

- `OK`/`TRUNCATED` -> 200 with body.
- `GUARD_REFUSED`/`REPAIR_LIMIT` -> 200 with explicit status (business refusal; avoids 500).
- `EXECUTION_ERROR` -> 502/500 depending on cause; no stack trace.
- `CANCELLED` -> 499/504/200 depending on client/timeout; decide explicitly.
- Invalid request -> 400.

This mapping needs one explicit decision before code.

## 8. API contract (proposal)

`POST /ask`

Request:

```json
{"question": "كم عدد الدول في الشرق الأوسط في 2020؟"}
```

Response success/OK:

```json
{
  "status": "OK",
  "sql": "SELECT ... LIMIT 200",
  "rows": [["EGY", 123]],
  "truncated": false,
  "refusal_reason": null,
  "repairs": 0,
  "error": null
}
```

Refusal:

```json
{
  "status": "GUARD_REFUSED",
  "sql": null,
  "rows": null,
  "truncated": false,
  "refusal_reason": "RELATION_NOT_ALLOWED",
  "repairs": 0,
  "error": null
}
```

Rules:

- `sql` is the last normalized candidate; null on refusal if no safe candidate.
- `rows` are capped by the Step 5 executor; `truncated=true` when capped.
- `repairs` counts LLM repairs, not execution retries.
- No secrets, full prompts, stack traces, or connection strings.
- Include a request id if available.

Open decisions: exact path (`/ask` vs `/v1/ask`), whether `sql` is returned, HTTP mapping,
and whether the response includes raw rows or a serialized summary.

## 9. Design acceptance / tests

- Graph compiles with `START`, `END`, and existing nodes.
- Guard denial never reaches execution.
- Every repaired SQL passes guard again.
- Repair loop stops at `MAX_REPAIRS`; no infinite loop.
- Execution retry stops at its bound; no infinite loop.
- Statuses are returned consistently; no secrets in logs/errors.
- Truncation is explicit.
- Tests for structure and transitions can be pure graph tests before DB/model integration.

## 10. Open decisions for Nader

1. `/ask` path and whether to return `sql`/`rows` or a summary.
2. HTTP mapping for `GUARD_REFUSED`/`REPAIR_LIMIT`/`EXECUTION_ERROR`/`CANCELLED`.
3. `MAX_REPAIRS` (proposal 2) and `MAX_EXECUTION_RETRIES` (proposal 1).
4. Checkpointer now or later (proposal: none for this PR).
5. Whether schema context is included in prompt/state and its size cap.

## 11. Next

Step 2 (implementation) starts only after these decisions and a short review.
No LangGraph install/executor code in this step.
