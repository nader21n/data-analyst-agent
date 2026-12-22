"""Comparison rules for text-to-SQL evaluation.

Column names are ignored; column positions define alignment. Strict mode
requires the same width. Lenient mode allows trailing extra columns when
allow_extra_columns is true.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import isclose
from typing import Any

NumericTolerance = tuple[float, float]


@dataclass(frozen=True)
class ComparisonResult:
    ok: bool
    reason: str | None = None
    detail: str | None = None


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _cell_matches(gold: Any, actual: Any, tolerance: NumericTolerance) -> bool:
    rel_tol, abs_tol = tolerance
    if gold is None and actual is None:
        return True
    if _is_number(gold) and _is_number(actual):
        return isclose(float(gold), float(actual), rel_tol=rel_tol, abs_tol=abs_tol)
    return gold == actual


def _row_matches(
    gold_row: Sequence[Any],
    actual_row: Sequence[Any],
    tolerance: NumericTolerance,
    width: int | None = None,
) -> bool:
    if width is None:
        if len(gold_row) != len(actual_row):
            return False
        width = len(gold_row)
    if len(gold_row) != width or len(actual_row) < width:
        return False
    return all(
        _cell_matches(g, a, tolerance) for g, a in zip(gold_row, actual_row[:width], strict=False)
    )


def _ordered_matches(
    gold_rows: Sequence[Sequence[Any]],
    actual_rows: Sequence[Sequence[Any]],
    tolerance: NumericTolerance,
    width: int,
) -> bool:
    if len(gold_rows) != len(actual_rows):
        return False
    return all(
        _row_matches(gold, actual, tolerance, width=width)
        for gold, actual in zip(gold_rows, actual_rows, strict=False)
    )


def _multiset_matches(
    gold_rows: Sequence[Sequence[Any]],
    actual_rows: Sequence[Sequence[Any]],
    tolerance: NumericTolerance,
    width: int,
) -> bool:
    if len(gold_rows) != len(actual_rows):
        return False
    remaining = list(actual_rows)
    for gold_row in gold_rows:
        for index, actual_row in enumerate(remaining):
            if _row_matches(gold_row, actual_row, tolerance, width=width):
                remaining.pop(index)
                break
        else:
            return False
    return True


def compare_results(
    gold_columns: Sequence[str],
    gold_rows: Sequence[Sequence[Any]],
    actual_columns: Sequence[str],
    actual_rows: Sequence[Sequence[Any]],
    *,
    strict: bool,
    order_matters: bool,
    numeric_tolerance: NumericTolerance = (1e-6, 1e-9),
    allow_extra_columns: bool = False,
    gold_truncated: bool = False,
    actual_truncated: bool = False,
) -> ComparisonResult:
    if actual_truncated and not gold_truncated:
        return ComparisonResult(False, "TRUNCATED", "actual result was truncated")

    gold_width = len(gold_columns)
    actual_width = len(actual_columns)

    if strict:
        if gold_width != actual_width:
            return ComparisonResult(
                False,
                "COLUMN_COUNT",
                f"gold={gold_width} actual={actual_width}",
            )
        width_ok = True
    else:
        if actual_width < gold_width:
            return ComparisonResult(
                False,
                "COLUMN_COUNT",
                f"gold={gold_width} actual={actual_width}",
            )
        if actual_width > gold_width and not allow_extra_columns:
            return ComparisonResult(
                False,
                "COLUMN_COUNT",
                f"lenient extra columns not allowed: gold={gold_width} actual={actual_width}",
            )
        width_ok = True

    if not width_ok:
        return ComparisonResult(False, "COLUMN_COUNT")

    if order_matters:
        ok = _ordered_matches(gold_rows, actual_rows, numeric_tolerance, gold_width)
        reason = "ORDER_MISMATCH" if not ok else None
    else:
        ok = _multiset_matches(gold_rows, actual_rows, numeric_tolerance, gold_width)
        reason = "ROW_MISMATCH" if not ok else None

    if not ok:
        return ComparisonResult(
            False, reason, f"gold_rows={len(gold_rows)} actual_rows={len(actual_rows)}"
        )
    return ComparisonResult(True)
