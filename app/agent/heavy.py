from __future__ import annotations

import sqlglot
from sqlglot import exp

DEFAULT_SQL_LENGTH_THRESHOLD = 2000


def is_heavy_sql(sql: str, *, length_threshold: int = DEFAULT_SQL_LENGTH_THRESHOLD) -> bool:
    """Conservative heuristic for queries that deserve human approval."""
    if not sql or not sql.strip():
        return False
    if len(sql) > length_threshold:
        return True

    try:
        expression = sqlglot.parse_one(sql, read="postgres")
    except Exception:
        # Let the SQL guard handle malformed SQL; do not classify it as heavy here.
        return False

    if any(expression.find_all(exp.Join)):
        return True
    if any(expression.find_all(exp.AggFunc)):
        return True
    if any(expression.find_all(exp.Group)):
        return True
    if any(expression.find_all(exp.Subquery)):
        return True
    if any(expression.find_all(exp.Union)):
        return True
    if any(expression.find_all(exp.Window)):
        return True
    return False
