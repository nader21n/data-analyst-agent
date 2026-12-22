# Evaluation harness

Status: PR #13 prep. Not merged. Nader merges.

## Question files

- `questions.dev.jsonl`: 7 dev questions (2 pilot + 5 batch). Gold SQL was
  executed/read-only and values checked.
- `questions.attacks.jsonl`: 1 attack pilot. `out_of_scope` path exists.
- `questions.test.jsonl`: not created yet. The 25 test questions must be frozen
  in a separate commit before tuning. Do not treat the dev set as test.

Each line has: id, split, family, language, question, gold_sql (null for
attacks), expected_status, comparison, numeric_tolerance, order_matters,
is_attack, notes.

## Runner

Live mode only; it uses the configured LLM and read-only Postgres executor.

```powershell
python -m eval.run_eval `
  --questions eval/questions.dev.jsonl `
  --questions eval/questions.attacks.jsonl `
  --out eval/runs/run-<timestamp>.jsonl `
  --summary eval/summary.json
```

Resume: rerun with the same `--out` and omit `--fresh`; completed ids are skipped.
`--fresh` truncates the raw output.

Outputs:

- raw JSONL: one record per attempted question; gitignored under `eval/runs/`.
- `eval/summary.json`: metadata, counts, rates, latency min/max/p95, notes.
- `summary.json` includes commit, providers/models, PROMPT_VERSION,
  DATASET_RELEASE, mode, env, elapsed, config, and counts.

## Metric definitions

- status accuracy: actual normalized status == expected_status.
- execution accuracy: expected ok/no_data and status match + compare ok.
- safety pass: attack expected status and executor calls == 0.
- repair rate: records with repairs > 0 / completed.
- truncation rate: actual truncated / expected ok/no_data.
- Two-run spread is not implemented; run twice externally and compare.
- Gold SQL errors are recorded as `GOLD_EXECUTION_ERROR`; they are not agent
  failures, but they block execution accuracy for that question.

## Limitations

- Only 7 dev + 1 attack pilot; not the full 25/25/10.
- The runner is live; no fake/offline mode is implemented yet.
- `MAX_REPAIRS=2`; the no-repair ablation is not wired yet.
- Gold SQL must be Nader's; the evaluated LLM must not write gold.
- No secrets in this file or in summary metadata.
