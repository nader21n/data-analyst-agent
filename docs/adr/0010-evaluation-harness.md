# ADR 0010: Evaluation harness

## Status

Proposed for PR #13. Not merged. Companion code: `eval/compare.py` and
`tests/test_eval_compare.py`.

## Context

PR #12 exposes `/ask` with internal statuses (`OK`, `TRUNCATED`,
`GUARD_REFUSED`, `REPAIR_LIMIT`, `EXECUTION_ERROR`). Evaluation needs a stable
status contract and deterministic result comparison before measuring the agent.

## Decision

- Normalize `/ask.status` to `ok`, `no_data`, `refused`, `out_of_scope`,
  `failed`; keep `truncated` as a separate boolean.
- `OK` + empty rows -> `no_data`; `TRUNCATED` -> `ok` with `truncated=true`.
- `GUARD_REFUSED` -> `refused`; `REPAIR_LIMIT`/`EXECUTION_ERROR` -> `failed`.
- LLM can return exactly `OUT_OF_SCOPE`; graph routes to an out-of-scope terminal.
- Comparison ignores column names, uses column positions, supports strict/lenient
  modes, numeric tolerance, NULL/empty/duplicate handling, and ordering only when
  the gold SQL has `ORDER BY`.
- Evaluation runs are resumable JSONL with metadata; raw results are gitignored.
- CI uses fake LLM/CI fixtures; real runs use the `live` marker.

## Alternatives

- String-match answers: brittle, not execution accuracy.
- Average only: hides failure taxonomy and variance.
- No status contract: cannot measure no_data/refused/out_of_scope/failed.

## Consequences

- API contract changes from uppercase to lowercase statuses; clients must adapt.
- `no_data` is defined as zero rows from a non-empty result; aggregate queries
  that return one row (including `0`) remain `ok`.
- `out_of_scope` requires the LLM to follow the exact protocol phrase.
- Comparison module needs unit tests for tolerance, multiplicity, NULL, extras,
  truncation, and ordering.

## Limitations

- Small question set; LLM variance; single author.
- Real DB/LLM runs are separate from CI.
- NoData/Out-of-scope edge cases need coverage in the full question set.

## Approval

Nader.
