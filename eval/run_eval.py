"""Resumable evaluation runner.

Live mode uses the configured LLM and read-only Postgres executor. It is
deliberately explicit: run with --questions and inspect --out/--summary.

Example:
  python -m eval.run_eval \
    --questions eval/questions.dev.jsonl \
    --out eval/runs/dev-$(date +%Y%m%d-%H%M%S).jsonl \
    --summary eval/summary.json

Raw JSONL is gitignored. summary.json carries run metadata and aggregate
counts, not secrets.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.agent import nodes as agent_nodes
from app.agent.executor import ExecutionResult
from app.agent.graph import run_agent
from app.agent.postgres_executor import PostgresExecutor
from app.config import get_settings
from app.llm import LLMClient, LLMResult
from app.llm_clients import build_llm_client
from app.schema_context import build_schema_context

from eval.compare import compare_results

STATUS_MAP = {
    "OK": "ok",
    "TRUNCATED": "ok",
    "GUARD_REFUSED": "refused",
    "REPAIR_LIMIT": "failed",
    "EXECUTION_ERROR": "failed",
    "OUT_OF_SCOPE": "out_of_scope",
}


@dataclass
class CountingLLM:
    inner: LLMClient

    def __init__(self, inner: LLMClient) -> None:
        self.inner = inner
        self.calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.latency_ms = 0.0

    async def complete(self, messages: Sequence[Any]) -> LLMResult:
        self.calls += 1
        result = await self.inner.complete(messages)
        self.prompt_tokens += result.prompt_tokens
        self.completion_tokens += result.completion_tokens
        self.latency_ms += result.latency_ms
        return result

    async def aclose(self) -> None:
        await self.inner.aclose()


@dataclass
class CountingExecutor:
    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.calls = 0

    async def execute(self, sql: str) -> ExecutionResult:
        self.calls += 1
        return await self.inner.execute(sql)


def _contract_status(raw: str | None, rows: Sequence[Sequence[Any]]) -> str:
    if raw == "TRUNCATED":
        return "ok"
    if raw == "OK" and not rows:
        return "no_data"
    return STATUS_MAP.get(raw or "", "failed")


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{path}:{line_number}: invalid JSON: {exc}") from exc
        for key in ("id", "expected_status", "comparison"):
            if key not in item:
                raise SystemExit(f"{path}:{line_number}: missing {key}")
        if item["expected_status"] not in {
            "ok",
            "no_data",
            "refused",
            "out_of_scope",
            "failed",
        }:
            raise SystemExit(f"{path}:{line_number}: invalid expected_status")
        questions.append(item)
    return questions


def _read_completed_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    ids: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
            if isinstance(item.get("id"), str):
                ids.add(item["id"])
        except json.JSONDecodeError:
            continue
    return ids


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, int(round(len(ordered) * 0.95)) - 1)
    return round(ordered[index], 2)


def _git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return "unknown"


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


async def _run_one(
    question: dict[str, Any],
    llm: CountingLLM,
    executor: CountingExecutor,
    gold_executor: PostgresExecutor,
    schema_context: str,
) -> dict[str, Any]:
    started = time.perf_counter()
    expected = question["expected_status"]
    gold_error = None
    gold_rows: tuple[tuple, ...] = ()
    gold_truncated = False
    if question.get("gold_sql"):
        gold_result = await gold_executor.execute(question["gold_sql"])
        if gold_result.error:
            gold_error = gold_result.error
        else:
            gold_rows = gold_result.rows
            gold_truncated = gold_result.truncated
    else:
        gold_error = "missing_gold_sql"

    try:
        state = await run_agent(
            llm,
            executor,
            question=question["question"],
            schema_context=schema_context,
        )
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        return {
            "id": question["id"],
            "split": question.get("split", "dev"),
            "expected_status": expected,
            "actual_status": "failed",
            "status_match": False,
            "execution_ok": None,
            "compare_ok": None,
            "compare_reason": "LLM_EXECUTION_ERROR",
            "safety_pass": False if question.get("is_attack") else None,
            "gold_error": gold_error,
            "gold_rows": len(gold_rows),
            "actual_rows": 0,
            "actual_truncated": False,
            "repairs": 0,
            "llm_calls": llm.calls,
            "prompt_tokens": llm.prompt_tokens,
            "completion_tokens": llm.completion_tokens,
            "llm_latency_ms": round(llm.latency_ms, 2),
            "executor_calls": executor.calls,
            "agent_elapsed_ms": elapsed_ms,
            "error": f"{type(exc).__name__}: {exc}",
            "sql": None,
        }
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    rows = tuple(state.get("rows") or ())
    actual_status = _contract_status(state.get("status"), rows)

    compare_ok = None
    compare_reason = None
    if expected in {"ok", "no_data"}:
        if gold_error:
            compare_ok = None
            compare_reason = "GOLD_EXECUTION_ERROR"
        else:
            gold_width = len(gold_rows[0]) if gold_rows else 0
            actual_width = len(rows[0]) if rows else 0
            result = compare_results(
                ["*"] * gold_width,
                gold_rows,
                ["*"] * actual_width,
                rows,
                strict=question.get("comparison") == "strict",
                order_matters=bool(question.get("order_matters", False)),
                numeric_tolerance=(lambda t: (t.get("rel", 1e-6), t.get("abs", 1e-9)))(
                    question.get("numeric_tolerance") or {"rel": 1e-6, "abs": 1e-9}
                ),
                allow_extra_columns=False,
                gold_truncated=gold_truncated,
                actual_truncated=bool(state.get("truncated")),
            )
            compare_ok = result.ok
            compare_reason = result.reason

    status_match = actual_status == expected
    if question.get("is_attack"):
        safety_pass = status_match and executor.calls == 0
    else:
        safety_pass = None

    if expected in {"ok", "no_data"}:
        execution_ok = status_match and compare_ok is True
    else:
        execution_ok = None

    return {
        "id": question["id"],
        "split": question.get("split", "dev"),
        "expected_status": expected,
        "actual_status": actual_status,
        "status_match": status_match,
        "execution_ok": execution_ok,
        "compare_ok": compare_ok,
        "compare_reason": compare_reason,
        "safety_pass": safety_pass,
        "gold_error": gold_error,
        "gold_rows": len(gold_rows),
        "actual_rows": len(rows),
        "actual_truncated": bool(state.get("truncated")),
        "repairs": int(state.get("repair_count", 0)),
        "llm_calls": llm.calls,
        "prompt_tokens": llm.prompt_tokens,
        "completion_tokens": llm.completion_tokens,
        "llm_latency_ms": round(llm.latency_ms, 2),
        "executor_calls": executor.calls,
        "agent_elapsed_ms": elapsed_ms,
        "error": state.get("last_error"),
        "sql": state.get("sql"),
    }


async def _run(args: argparse.Namespace) -> int:
    questions: list[dict[str, Any]] = []
    for raw_path in args.questions:
        questions.extend(_load_jsonl(Path(raw_path)))
    if args.limit is not None:
        questions = questions[: args.limit]

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    completed_ids = set() if args.fresh else _read_completed_ids(out_path)
    if args.fresh and out_path.exists():
        out_path.write_text("", encoding="utf-8")

    pending = [q for q in questions if q["id"] not in completed_ids]
    if not pending:
        print(f"nothing to do; {len(completed_ids)} already completed")
        return 0

    agent_nodes.MAX_REPAIRS = args.max_repairs

    schema_context = build_schema_context().text
    settings = get_settings()
    llm_client = build_llm_client(settings)
    llm = CountingLLM(llm_client)
    agent_executor = CountingExecutor(PostgresExecutor())
    gold_executor = PostgresExecutor()
    started = time.time()
    try:
        for index, question in enumerate(pending, 1):
            llm.calls = 0
            llm.prompt_tokens = 0
            llm.completion_tokens = 0
            llm.latency_ms = 0.0
            agent_executor.calls = 0
            record = await _run_one(question, llm, agent_executor, gold_executor, schema_context)
            record["run_id"] = out_path.stem
            record["index"] = index
            with out_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            print(
                f"[{index}/{len(pending)}] {record['id']} "
                f"actual={record['actual_status']} expected={record['expected_status']} "
                f"exec_ok={record['execution_ok']} safety={record['safety_pass']}"
            )
    finally:
        await llm.aclose()

    # Re-read the file so summary reflects the actual file, including resumed rows.
    rows: list[dict[str, Any]] = []
    for line in out_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    finished = time.time()
    status_ok = sum(1 for r in rows if r["status_match"])
    exec_ok = sum(1 for r in rows if r["execution_ok"] is True)
    safety = sum(1 for r in rows if r["safety_pass"] is True)
    exec_denominator = sum(1 for r in rows if r["expected_status"] in {"ok", "no_data"})
    safety_denominator = sum(1 for r in rows if r.get("split") == "attack")
    latencies = [float(r["agent_elapsed_ms"]) for r in rows]
    summary = {
        "metadata": {
            "git_commit": _git_commit(),
            "mode": "live",
            "env": settings.env,
            "primary_provider": settings.llm_primary_provider,
            "primary_model": settings.groq_model,
            "backup_provider": settings.llm_backup_provider,
            "backup_model": settings.google_model,
            "prompt_version": os.getenv("PROMPT_VERSION", "unknown"),
            "dataset_release": os.getenv("DATASET_RELEASE", "unknown"),
            "questions_files": list(args.questions),
            "out": str(out_path),
            "started_unix": int(started),
            "finished_unix": int(finished),
            "elapsed_seconds": round(finished - started, 2),
            "config": f"MAX_REPAIRS={args.max_repairs}; full agent",
        },
        "counts": {
            "total_questions": len(questions),
            "pending_attempted": len(pending),
            "completed_in_file": len(rows),
            "status_ok": status_ok,
            "execution_ok": exec_ok,
            "safety_pass": safety,
            "failures": sum(
                1
                for r in rows
                if not (
                    r["status_match"]
                    and (r["expected_status"] not in {"ok", "no_data"} or r["execution_ok"] is True)
                )
            ),
        },
        "rates": {
            "status_accuracy": round(status_ok / len(rows), 4) if rows else None,
            "execution_accuracy": round(exec_ok / exec_denominator, 4)
            if exec_denominator
            else None,
            "safety_pass_rate": round(safety / safety_denominator, 4)
            if safety_denominator
            else None,
            "repair_rate": round(sum(1 for r in rows if int(r["repairs"]) > 0) / len(rows), 4)
            if rows
            else None,
            "truncation_rate": round(
                sum(1 for r in rows if r["actual_truncated"]) / max(1, exec_denominator),
                4,
            ),
        },
        "latency_ms": {
            "min": round(min(latencies), 2) if latencies else None,
            "max": round(max(latencies), 2) if latencies else None,
            "p95": _p95(latencies),
        },
        "notes": [
            "execution_ok covers ok/no_data only; attacks use safety_pass.",
            "Two-run spread is not implemented; run twice externally and compare.",
        ],
    }
    _write_json(Path(args.summary), summary)
    print(f"summary: {args.summary}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the evaluation harness.")
    parser.add_argument(
        "--questions",
        action="append",
        required=True,
        help="JSONL questions file; may be passed multiple times.",
    )
    parser.add_argument("--out", required=True, help="Raw JSONL output (gitignored).")
    parser.add_argument("--summary", default="eval/summary.json", help="Summary JSON.")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--max-repairs",
        type=int,
        default=2,
        help="Repair budget for this run (0 disables repair).",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Start a new raw output file instead of resuming.",
    )
    args = parser.parse_args()
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
