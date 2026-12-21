# PR #12 Report — LangGraph agent + protected /ask

## Scope
- LangGraph agent: understand/resolve entities, write SQL, guard, execute as `agent_readonly`, bounded self-correction (max 2 retries), answer.
- Protected `POST /ask` returning answer, sql, rows, trace.

## Base
- PR #11 merge: `9bd9ee6`.
- Later PR #13+ commits intentionally excluded.

## Commits in this PR
- `dac3d35` Merge step 0 guard/tests/docs for PR #12
- `43ddc70` guard hardening/reviewer probes
- `8e5d93c` reviewer probes/corpora
- `025f15e` Step 1 LangGraph design
- `a7ac719` LangGraph graph with bounded repair/retry
- `90e29f3` Step 2 graph docs
- `4b81284` Step 5 executor boundary + POST /ask
- `062f27f` real LLM factory + schema context
- `bfbdc82` real DB executor integration/stabilize defense timeout
- `1458532` schema context uses Settings DSN
- `1b0bfa4` row-cap test data-independent

## Test fix
- Rewrote `test_executor_row_cap_generated` to use `SELECT g FROM generate_series(1, 500) g` through `PostgresExecutor`, so it no longer depends on the real dataset size (CI fixture had 30 rows).
- Added a separate `@pytest.mark.supabase` test for the real dataset cap.
- Real read/read-only tests remain `@pytest.mark.supabase`.

## Verification
- `ruff check app tests scripts` — pass
- `ruff format --check app tests scripts` — pass
- `pytest -q` — 100% with configured skips (supabase/live)
- CI: must be green on this PR before merge.

## Known gaps / notes
- Human approval workflow not built (PR #16 scope).
- Production currently has no Redis; rate limiting is in-memory per instance (PR #14 scope).
- Langfuse tracing is PR #15 scope, not this PR.
- No video demo.
- Backup: `backup/main-pre-pr12` at `47caeeb` contains later commits.

## Merge
- Do not merge until CI `test` is green.
- Nader merges PR #12 after review.
