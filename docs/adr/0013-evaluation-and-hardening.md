# ADR 0013: Evaluation and production hardening (PR #12)

Status: Implemented. Real DB integration run; no live LLM call.

## Evaluation

- `scripts/eval_sql_guard.py` runs the committed corpora through `guard_sql` and fails on
  false negatives, false positives, or reason-code mismatches. It prints no SQL or secrets.
- Result on the committed corpora: attacks **122/122 blocked**, valid **58/58 allowed**,
  failures **0**. Latency p50 **0.561 ms**, p95 **2.683 ms**, max **20.403 ms**.
- `tests/test_eval_sql_guard.py` runs the evaluator and asserts `PASS`.
- `/ask` integration with the real `PostgresExecutor` and fake LLM: OK and refusal paths.
  Executor row cap/truncation is covered by `test_executor_real_row_cap` (`LIMIT 1000`
  through the executor returns 200/truncated).

## Hardening

- `/health/ready` is public and checks `SELECT 1`; returns 503 when the DB is unavailable.
- Security headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`; `/ask` gets `Cache-Control: no-store`.
- Request body limit: POST bodies over 16 KiB return 413 before routing.
- LLM client and executor dependencies are closed/owned per request; the read-only pool
  closes on lifespan shutdown.
- Tests cover headers, 413, `/health/ready`, real `/ask` OK/refusal, and the real executor
  row cap/read-only denial.

## Deliberately not done

- No rate limiting yet (Phase 5 / Redis); this is a known production gap.
- No WAF, no per-user identity, no real live LLM call in this session.
- `/ask` still returns raw rows; response shaping is a later product review.
