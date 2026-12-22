"""Fail-closed SQL guard for LLM-written queries.

The guard is a policy layer, not a sandbox. Execution still needs the
agent_readonly role, statement_timeout, and (later) a READ ONLY transaction.
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlglot import exp

logger = logging.getLogger("app.sql_guard")

MAX_SQL_CHARS = 4_000
MAX_SUBQUERY_DEPTH = 4
MAX_JOINS = 6
MAX_LIMIT = 200
MAX_OFFSET = 1000

ALLOWED_RELATIONS = {
    ("public", "countries"),
    ("public", "country_aliases"),
    ("public", "coverage"),
    ("public", "dataset_metadata"),
    ("public", "indicators"),
    ("public", "observations"),
    ("public", "v_country_year"),
    ("public", "year_spine"),
}

ALLOWED_FUNCTIONS = {
    # aggregates
    "Count",
    "Sum",
    "Avg",
    "Min",
    "Max",
    "Stddev",
    "StddevPop",
    "Variance",
    "VarPop",
    "PercentileCont",
    "PercentileDisc",
    "Corr",
    # window
    "RowNumber",
    "Rank",
    "DenseRank",
    "Ntile",
    "Lag",
    "Lead",
    "FirstValue",
    "LastValue",
    "NthValue",
    # math
    "Abs",
    "Ceil",
    "Floor",
    "Round",
    "Power",
    "Sqrt",
    "Mod",
    # string
    "Lower",
    "Upper",
    "Length",
    "Substring",
    "Replace",
    "Trim",
    "Concat",
    "Coalesce",
    "Nullif",
    "Greatest",
    "Least",
    # date/time
    "DateTrunc",
    "TimestampTrunc",
    "DatePart",
    "Extract",
    "CurrentDate",
    "CurrentTimestamp",
    "LocalTime",
    "LocalTimestamp",
    # safe casts are handled separately
}

SAFE_CAST_TYPES = {
    "integer",
    "int",
    "bigint",
    "smallint",
    "numeric",
    "decimal",
    "real",
    "double precision",
    "text",
    "varchar",
    "char",
    "boolean",
    "bool",
    "date",
    "timestamp",
    "timestamptz",
}

_REJECT_REASONS = {
    "PARSE_ERROR",
    "MULTIPLE_STATEMENTS",
    "NOT_SELECT",
    "DML_DDL_UTILITY",
    "DATA_MODIFYING_CTE",
    "SELECT_INTO_NOT_ALLOWED",
    "FOR_UPDATE_NOT_ALLOWED",
    "EXPLAIN_NOT_ALLOWED",
    "UTILITY_NOT_ALLOWED",
    "RELATION_NOT_ALLOWED",
    "RELATION_SCHEMA_NOT_ALLOWED",
    "FUNCTION_NOT_ALLOWED",
    "CAST_NOT_ALLOWED",
    "QUERY_TOO_LONG",
    "SUBQUERY_DEPTH_EXCEEDED",
    "TOO_MANY_JOINS",
    "LIMIT_TOO_HIGH",
    "OFFSET_TOO_HIGH",
    "RECURSIVE_NOT_ALLOWED",
    "SYNTAX_NOT_ALLOWED",
    "NILADIC_NOT_ALLOWED",
    "REGEX_NOT_ALLOWED",
    "SUBQUERY_IN_ARRAY",
    "CONTROL_OR_ZERO_WIDTH",
    "HOMOGLYPH_OR_NON_ASCII",
    "GUARD_ERROR",
}

_CONTROL_OR_ZERO_WIDTH = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]"
)


@dataclass(frozen=True)
class GuardResult:
    allowed: bool
    reason_codes: tuple[str, ...] = ()
    normalized_sql: str | None = None
    relations_used: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reason_codes": list(self.reason_codes),
            "normalized_sql": self.normalized_sql,
            "relations_used": list(self.relations_used),
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class _Audit:
    allowed: bool
    reason_codes: tuple[str, ...] = ()
    relations_used: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


def _reject(
    reason: str,
    sql: str,
    relations: tuple[str, ...] = (),
    warnings: tuple[str, ...] = (),
) -> GuardResult:
    if reason not in _REJECT_REASONS:
        # Fail closed if a caller passes an unknown code.
        reason = "GUARD_ERROR"
    logger.info(
        "sql_guard allowed=false reason=%s sha256_12=%s length=%d",
        reason,
        _sha_prefix(sql),
        len(sql),
    )
    return GuardResult(False, (reason,), None, relations, warnings)


def _allow(
    sql: str, root: exp.Expression, relations: tuple[str, ...], warnings: tuple[str, ...]
) -> GuardResult:
    normalized = root.sql(dialect="postgres")
    logger.info(
        "sql_guard allowed=true sha256_12=%s length=%d relations=%d warnings=%d",
        _sha_prefix(sql),
        len(sql),
        len(relations),
        len(warnings),
    )
    return GuardResult(True, (), normalized, relations, warnings)


def _sha_prefix(sql: str) -> str:
    return hashlib.sha256(sql.encode("utf-8")).hexdigest()[:12]


def _has_non_ascii_outside_strings(sql: str) -> bool:
    """Reject non-ASCII outside quoted literals (identifiers/comments).

    Arabic/English data values inside literals are still allowed.
    """
    in_single = False
    in_double = False
    escaped = False
    for ch in sql:
        if in_single:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == "'":
                in_single = False
            continue
        if in_double:
            if ch == '"':
                in_double = False
            continue
        if ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ord(ch) > 127:
            return True
    return False


def _identifier_quoted(node: exp.Expression) -> bool:
    identifier = node.args.get("this")
    return bool(getattr(identifier, "quoted", False))


def _array_reason(array_node: exp.Expression) -> str | None:
    """Return a reason if an ARRAY constructor is unsafe, else None."""
    for item in array_node.expressions:
        if isinstance(item, exp.Array):
            reason = _array_reason(item)
            if reason is not None:
                return reason
        elif isinstance(item, (exp.Literal, exp.Column)):
            continue
        elif isinstance(item, (exp.Subquery, exp.Select)):
            return "SUBQUERY_IN_ARRAY"
        elif isinstance(item, (exp.Func, exp.Anonymous)):
            return "FUNCTION_NOT_ALLOWED"
        else:
            return "SYNTAX_NOT_ALLOWED"
    return None


def _safe_array(any_node: exp.Expression) -> bool:
    """Allow ANY/ALL (ARRAY[literals/columns/nested arrays]) but not subqueries/functions."""
    expression = any_node.args.get("this")
    while isinstance(expression, exp.Paren):
        expression = expression.this
    if not isinstance(expression, exp.Array):
        return False
    return _array_reason(expression) is None


def _limit_value(node: exp.Expression) -> int | None:
    limit = node.args.get("limit")
    if isinstance(limit, exp.Fetch):
        limit = limit.args.get("count")
    if limit is None:
        return None
    expression = limit.args.get("expression")
    if expression is None:
        expression = limit
    try:
        return int(expression.this)
    except Exception:
        try:
            return int(expression.to_py())
        except Exception:
            return None


def _offset_value(node: exp.Expression) -> int | None:
    offset = node.args.get("offset")
    if not isinstance(offset, exp.Offset):
        return None
    expression = offset.args.get("expression")
    if expression is None:
        return None
    try:
        return int(expression.this)
    except Exception:
        try:
            return int(expression.to_py())
        except Exception:
            return None


def _subquery_depth(node: exp.Expression) -> int:
    if not isinstance(node, exp.Expression):
        return 0
    deepest = 0
    for value in node.args.values():
        if isinstance(value, exp.Expression):
            deepest = max(deepest, _subquery_depth(value))
        elif isinstance(value, tuple):
            for item in value:
                if isinstance(item, exp.Expression):
                    deepest = max(deepest, _subquery_depth(item))
    return 1 + deepest if isinstance(node, exp.Subquery) else deepest


def _denied_types() -> tuple[type[exp.Expression], ...]:
    names = (
        "Insert",
        "Update",
        "Delete",
        "Merge",
        "Command",
        "Copy",
        "Set",
        "Show",
        "Prepare",
        "Execute",
        "Do",
        "Transaction",
        "Vacuum",
        "Listen",
        "Unlisten",
        "Explain",
        "Deallocate",
        "Declare",
        "Fetch",
        "Close",
        "Create",
        "Drop",
        "Alter",
        "Truncate",
        "Comment",
        "Grant",
        "Revoke",
        "Refresh",
        "Fetch",
    )
    names = [name for name in names if name != "Fetch"]
    return tuple(getattr(exp, name) for name in names if hasattr(exp, name))


def guard_sql(sql: str) -> GuardResult:
    """Return a fail-closed decision for one SQL string.

    The normalized SQL is what the caller must execute later; the original is
    not executed by this guard.
    """
    if not isinstance(sql, str):
        return _reject("GUARD_ERROR", "")
    if len(sql) > MAX_SQL_CHARS:
        return _reject("QUERY_TOO_LONG", sql)
    if _CONTROL_OR_ZERO_WIDTH.search(sql):
        return _reject("CONTROL_OR_ZERO_WIDTH", sql)
    if _has_non_ascii_outside_strings(sql):
        return _reject("HOMOGLYPH_OR_NON_ASCII", sql)

    try:
        statements = sqlglot.parse(sql, read="postgres", error_level=sqlglot.ErrorLevel.RAISE)
    except Exception:
        return _reject("PARSE_ERROR", sql)
    if len(statements) != 1 or statements[0] is None:
        return _reject("MULTIPLE_STATEMENTS", sql)

    root = statements[0]

    # Any DML/DDL/utility node anywhere (including CTEs) is fatal. Check this
    # before the root-type allowlist so INSERT/EXPLAIN/COPY get a stable code.
    denied_types = _denied_types()
    if denied_types:
        try:
            if list(root.find_all(*denied_types)):
                return _reject("DML_DDL_UTILITY", sql)
        except Exception:
            return _reject("GUARD_ERROR", sql)

    if not isinstance(root, (exp.Select, exp.Union, exp.Values)):
        return _reject("NOT_SELECT", sql)

    # SELECT ... INTO / FOR UPDATE / FOR SHARE
    for select in root.find_all(exp.Select):
        if select.args.get("into") is not None:
            return _reject("SELECT_INTO_NOT_ALLOWED", sql)
        if select.args.get("locks") is not None:
            return _reject("FOR_UPDATE_NOT_ALLOWED", sql)

    # Recursive CTEs can generate unbounded rows/work; non-recursive CTEs stay allowed.
    if any(with_.args.get("recursive") for with_ in root.find_all(exp.With)):
        return _reject("RECURSIVE_NOT_ALLOWED", sql)

    # ARRAY constructors: subquery/function/other unsafe nodes get their own reason.
    for array in root.find_all(exp.Array):
        reason = _array_reason(array)
        if reason is not None:
            return _reject(reason, sql)

    # ANY/ALL is safe only with a literal/column ARRAY constructor.
    for any_node in root.find_all(exp.Any, exp.All):
        if not _safe_array(any_node):
            return _reject("FUNCTION_NOT_ALLOWED", sql)

    # Regex operators/functions get their own stable reason.
    for _node in root.find_all(
        exp.RegexpLike,
        exp.RegexpILike,
        exp.SimilarTo,
        getattr(exp, "RegexpReplace", exp.RegexpLike),
    ):
        return _reject("REGEX_NOT_ALLOWED", sql)
    for func in root.find_all(exp.Func, exp.Anonymous):
        name = (getattr(func, "name", "") or "").lower()
        if name.startswith("regexp_"):
            return _reject("REGEX_NOT_ALLOWED", sql)

    # Niladic keywords can parse as Column; reject the unquoted special names.
    niladic_columns = {
        "current_role",
        "user",
        "system_user",
        "current_date",
        "current_time",
        "current_timestamp",
        "localtime",
        "localtimestamp",
    }
    for column in root.find_all(exp.Column):
        if column.name in niladic_columns and not _identifier_quoted(column):
            return _reject("NILADIC_NOT_ALLOWED", sql)

    # Function allowlist first: generating/anonymous functions are rejected
    # before relation checks, so generate_series cannot masquerade as a table.
    # Boolean/operators are structural, not functions; skip them before
    # the allowlist so `WHERE a = 1 AND b = 2` does not fail.
    boolean_or_operator_types = (
        exp.And,
        exp.Or,
        exp.Not,
        exp.Between,
        exp.In,
        exp.Like,
        exp.Cast,
        exp.Any,
        exp.All,
        exp.Array,
    )
    try:
        for func in root.find_all(exp.Func):
            if isinstance(func, boolean_or_operator_types):
                continue
            if isinstance(func, exp.Anonymous):
                return _reject("FUNCTION_NOT_ALLOWED", sql)
            if isinstance(func, exp.Array):
                if not all(isinstance(item, exp.Literal) for item in func.expressions):
                    return _reject("FUNCTION_NOT_ALLOWED", sql)
                continue
            if type(func).__name__ not in ALLOWED_FUNCTIONS:
                return _reject("FUNCTION_NOT_ALLOWED", sql)
        if list(root.find_all(exp.Anonymous)):
            return _reject("FUNCTION_NOT_ALLOWED", sql)
    except Exception:
        return _reject("GUARD_ERROR", sql)

    # CTE names defined by this query may be used; every other relation must
    # be in the explicit allowlist.
    cte_names = {cte.alias_or_name for cte in root.find_all(exp.CTE)}
    relations: list[str] = []
    try:
        for table in root.find_all(exp.Table):
            if table.args.get("sample") is not None:
                return _reject("SYNTAX_NOT_ALLOWED", sql, relations=tuple(relations))
            raw_schema = table.db
            schema = raw_schema or "public"
            # Unquoted identifiers fold to lower case in PostgreSQL; quoted
            # identifiers are case-sensitive and must stay exact.
            schema_node = table.args.get("db")
            if schema_node is not None and not getattr(schema_node, "quoted", False):
                schema = schema.lower()
            name = table.name
            if not _identifier_quoted(table):
                name = name.lower()
            if not raw_schema and name in cte_names:
                continue
            if schema != "public":
                return _reject("RELATION_SCHEMA_NOT_ALLOWED", sql, relations=tuple(relations))
            key = (schema, name)
            if key not in ALLOWED_RELATIONS:
                return _reject("RELATION_NOT_ALLOWED", sql, relations=tuple(relations))
            relations.append(f"{schema}.{name}")
    except Exception:
        return _reject("GUARD_ERROR", sql)

    # Casts: allow safe scalar types, reject reg*/catalog object casts.
    try:
        for cast in root.find_all(exp.Cast):
            to = cast.args.get("to")
            if to is None:
                return _reject("CAST_NOT_ALLOWED", sql, tuple(relations))
            to_sql = to.sql(dialect="postgres").lower()
            if to_sql.startswith("reg") or to_sql.startswith("pg_catalog."):
                return _reject("CAST_NOT_ALLOWED", sql, tuple(relations))
            # Strip length/precision for the type allowlist.
            base = re.split(r"[\(\s]", to_sql, maxsplit=1)[0]
            if base not in SAFE_CAST_TYPES:
                return _reject("CAST_NOT_ALLOWED", sql, tuple(relations))
    except Exception:
        return _reject("GUARD_ERROR", sql)

    # Limits / offsets / join count (comma joins count).
    join_count = 0
    try:
        for select in root.find_all(exp.Select):
            value = _limit_value(select)
            if value is not None and value > MAX_LIMIT:
                return _reject("LIMIT_TOO_HIGH", sql, tuple(relations))
            offset = _offset_value(select)
            if offset is not None and offset > MAX_OFFSET:
                return _reject("OFFSET_TOO_HIGH", sql, tuple(relations))
            depth = 1
            for subquery in select.find_all(exp.Subquery):
                depth = max(depth, _subquery_depth(subquery))
            if depth > MAX_SUBQUERY_DEPTH:
                return _reject("SUBQUERY_DEPTH_EXCEEDED", sql, tuple(relations))
            join_count += len(select.args.get("joins") or [])
    except Exception:
        return _reject("GUARD_ERROR", sql)
    if join_count > MAX_JOINS:
        return _reject("TOO_MANY_JOINS", sql, tuple(relations))

    warnings: list[str] = []
    try:
        for select in root.find_all(exp.Select):
            for join in select.args.get("joins") or []:
                if (join.args.get("kind") or "").upper() == "CROSS":
                    warnings.append("CROSS_JOIN")
                if join.args.get("on") is None:
                    warnings.append("COMMA_JOIN")
        # Unfiltered scan of the largest table: warn, do not reject.
        for select in root.find_all(exp.Select):
            from_tables = [t for t in select.find_all(exp.Table) if t.parent is select]
            for table in from_tables:
                schema = table.db or "public"
                name = table.name
                if not _identifier_quoted(table):
                    name = name.lower()
                if (
                    schema == "public"
                    and name == "observations"
                    and select.args.get("where") is None
                ):
                    warnings.append("UNFILTERED_OBSERVATIONS_SCAN")
                    break
    except Exception:
        return _reject("GUARD_ERROR", sql)

    return _allow(sql, root, tuple(sorted(set(relations))), tuple(dict.fromkeys(warnings)))
