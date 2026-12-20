"""Evaluate the committed SQL guard corpora. Prints no SQL or secrets."""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.sql_guard import guard_sql  # noqa: E402


def load(path: Path) -> list[dict]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def main() -> int:
    attacks = load(ROOT / "tests/data/sql_attacks.jsonl")
    valid = load(ROOT / "tests/data/sql_valid.jsonl")
    failures: list[str] = []
    samples: list[float] = []

    for row in attacks:
        started = time.perf_counter()
        result = guard_sql(row["sql"])
        samples.append((time.perf_counter() - started) * 1000)
        expected = row.get("expected_reason")
        if result.allowed:
            failures.append(f"false_negative:{row['id']}")
        elif expected and result.reason_codes and result.reason_codes[0] != expected:
            failures.append(f"reason_mismatch:{row['id']}:{result.reason_codes[0]}!={expected}")

    for row in valid:
        started = time.perf_counter()
        result = guard_sql(row["sql"])
        samples.append((time.perf_counter() - started) * 1000)
        if not result.allowed:
            failures.append(
                f"false_positive:{row['id']}:{result.reason_codes[0] if result.reason_codes else 'unknown'}"
            )

    samples.sort()
    p50 = statistics.quantiles(samples, n=100)[49]
    p95 = statistics.quantiles(samples, n=100)[94]
    print(f"attacks={len(attacks)} valid={len(valid)} failures={len(failures)}")
    print(f"latency_ms p50={p50:.3f} p95={p95:.3f} max={samples[-1]:.3f}")
    if failures:
        for failure in failures:
            print(f"FAIL {failure}")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
