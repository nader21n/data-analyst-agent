# Evaluation Report — PR #13

Status: **baseline evaluation complete**; final test run is **v5**. No test-set changes after freeze.

- Date: 2026-12-22
- Branch: `pr13-eval-code`
- Base: `main`
- Final commit: `e75515e`
- Dataset: `eval/questions.test.jsonl` (25 frozen questions)
- Mode: live
- Primary: Groq `openai/gpt-oss-120b`
- Backup: Google `gemini-3.5-flash-lite`
- Prompt/schema: observations-first + indicator map + short country names
- Config: `MAX_REPAIRS=2`, full agent

## Final test result (v5)

`eval/summary.test-v5.json` / `eval/runs/test-v5.jsonl`

- Total: **25**
- Completed: **25/25**
- Status OK: **21/25 (84%)**
- Execution OK: **20/25 (80%)**
- Failures: **5**
- Repair rate: **4%**
- Latency: min 858ms, max 5027ms, p95 4245ms

Failure breakdown:

- 2 LLM provider errors (`503`/bad response): `test-arab-internet-count`, `test-sau-cereal-ar-2020`.
- 1 no_data / column-count: `test-som-internet-2020`.
- 1 row mismatch: `test-internet-diff-dji-som`.
- 1 datatype mismatch: `test-internet-diff-sau-egy`.

The 2 provider errors are not agent logic failures. The remaining 3 need per-question inspection before treating v5 as a clean baseline.

## Progression

| Run | Status OK | Execution OK | Failures | Note |
|---|---:|---:|---:|---|
| v1 | 14 (56%) | 7 (28%) | 18 | baseline |
| v2 | 15 (60%) | 6 (24%) | 19 | rerun / provider noise |
| v3 | 17 (68%) | 15 (60%) | 10 | observations-first prompt/schema |
| v4 | 13 (52%) | 13 (52%) | 12 | provider errors / run noise |
| v5 | 21 (84%) | 20 (80%) | 5 | final run; short country names + indicator map |

v5 is the final run for this report. No further prompt/schema/test changes were made after v5.

## Local checks before merge

- `ruff check app eval tests`: passed.
- `ruff format --check app eval tests`: passed.
- `git diff --check`: passed.
- `pytest -m "not supabase" -q`: passed (CI-like local suite; Supabase real-DB tests excluded).


## What this measures / does not measure

- Execution OK covers `ok` and `no_data`; the frozen test has no attack questions, so safety is not measurable here.
- Dev + attacks were run separately; final numbers here are test-only.
- This is a small single-run live benchmark (n=25). LLM nondeterminism, rate limits, and provider 503s affect results.
- No two-run spread, no no-repair ablation on the frozen test, and no human review of every failed row are included in this report.
- v5 is a baseline, not a production-quality guarantee.

## Next

1. Per-question review of the 5 remaining failures.
2. If the 3 non-provider failures matter, decide whether a new version is allowed; otherwise keep v5 as the documented final baseline.
3. CI/review and Nader merge. **No merge by the assistant.**
