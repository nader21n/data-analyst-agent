# PR #12 — Step 5: executor boundary

Status: Implemented and unit-tested. Real Supabase integration not run in this session.

## Contract

- `PostgresExecutor.execute(sql)` runs one statement inside a READ ONLY transaction.
- `SET LOCAL statement_timeout = '5s'` is set per transaction.
- It fetches 201 rows and returns 200; `truncated=true` when 201 were available.
- Errors are mapped to `ExecutionResult`:
  - `QueryCanceled` -> `query_canceled`, non-transient.
  - `SerializationFailure`/`DeadlockDetected` -> `transient_db_error`, transient.
  - `InsufficientPrivilege` -> `permission_denied`, non-transient.
  - `ReadOnlySqlTransaction` -> `read_only_transaction`, non-transient.
  - other `psycopg.Error` -> class name, non-transient.
- Empty SQL -> `empty_sql`.
- `MAX_ROWS=200`; executor does not mutate the guard decision; the graph guards before execution.

## API wiring

`POST /ask` is wired in `app/agent/api.py` with injectable `get_llm` and `get_executor`
dependencies. `get_llm` builds the real Groq/Google fallback client from settings; 
`get_schema_context` builds the schema context from `DATABASE_URL_READONLY`.
Tests override the dependencies with fakes. If no provider/schema DSN is configured, `/ask`
fails closed with 503. The default executor is `PostgresExecutor`.

## Tests

- `tests/test_postgres_executor.py`: READ ONLY/timeout/row cap, exact 200, query cancellation.
- `tests/test_agent_api.py`: OK and refusal with fake LLM/executor; refusal never calls executor.

## Boundary

- Real DB/Supabase execution not run here.
- Real live provider/DB calls were not run in this session; wiring is covered with MockTransport/fakes.
- `/ask` returns raw rows; the executor contract is now explicit, but product/response shaping
  still needs review.
