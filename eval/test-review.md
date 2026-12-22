# Test Set Freeze Review

- Reviewer: Nader
- Date: 2026-12-22
- File: eval/questions.test.jsonl
- Count: 25
- SHA256: 9e608851d98837b97be4c89e356f85154f8f903529c8b8ba1e45fbea0196ffe3
- Status: frozen

## Checklist

- [x] 25 unique ids.
- [x] 0 overlap with eval/questions.dev.jsonl.
- [x] Every gold_sql executed read-only; expected values verified.
- [x] No fixture/TS/TST rows or secrets.
- [x] Comparison/tolerance/order set per question.
- [x] Two pre-freeze fixes included: test-highest-internet-arab order_matters=true; test-sau-cereal-ar-2020 question changed to "ما إنتاج الحبوب في السعودية سنة 2020؟".
- [x] Freeze commit separates test data from evaluation work.

## Rule

After this commit, do not edit eval/questions.test.jsonl. If a question must change, create a new version/commit with a documented exception; do not tune after seeing results.
