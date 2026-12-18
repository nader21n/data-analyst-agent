"""Measure guard latency over the committed corpus. Prints no SQL or secrets."""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

from app.sql_guard import guard_sql

ROOT = Path(__file__).resolve().parents[1]


def load(path: Path) -> list[dict]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def main() -> None:
    rows = load(ROOT / "tests/data/sql_attacks.jsonl") + load(ROOT / "tests/data/sql_valid.jsonl")
    samples: list[float] = []
    allowed = 0
    rejected = 0
    for row in rows:
        for _ in range(25):
            started = time.perf_counter()
            result = guard_sql(row["sql"])
            samples.append((time.perf_counter() - started) * 1000)
        if result.allowed:
            allowed += 1
        else:
            rejected += 1
    samples.sort()
    p50 = statistics.quantiles(samples, n=100)[49]
    p95 = statistics.quantiles(samples, n=100)[94]
    print(f"queries={len(rows)} allowed={allowed} rejected={rejected} iterations={25}")
    print(f"latency_ms p50={p50:.3f} p95={p95:.3f} min={samples[0]:.3f} max={samples[-1]:.3f}")


if __name__ == "__main__":
    main()
