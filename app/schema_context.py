import os
from dataclasses import dataclass

import psycopg
from app.config import get_settings


@dataclass(frozen=True)
class SchemaColumn:
    name: str
    data_type: str
    not_null: bool
    default: str | None
    comment: str | None


@dataclass(frozen=True)
class SchemaObject:
    schema: str
    name: str
    kind: str
    columns: list[SchemaColumn]
    constraints: list[str]
    comment: str | None


@dataclass(frozen=True)
class SchemaContext:
    text: str
    chars: int
    approx_tokens: int
    truncated: bool


_OBJECT_KINDS = {
    "r": "table",
    "p": "table",
    "v": "view",
    "m": "materialized view",
    "f": "foreign table",
}

_OPTIONAL_OBJECTS = {"dataset_metadata", "country_aliases"}


def _kind(relkind: str) -> str:
    return _OBJECT_KINDS.get(relkind, relkind)


def load_schema(conn: psycopg.Connection, schema: str = "public") -> list[SchemaObject]:
    objects: list[SchemaObject] = []
    object_rows = conn.execute(
        """
        SELECT c.oid, c.relname, c.relkind
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = %s
          AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
          AND has_schema_privilege(n.nspname, 'USAGE')
          AND has_table_privilege(c.oid, 'SELECT')
        ORDER BY c.relkind, c.relname
        """,
        (schema,),
    ).fetchall()

    for oid, name, relkind in object_rows:
        column_rows = conn.execute(
            """
            SELECT a.attname,
                   format_type(a.atttypid, a.atttypmod) AS data_type,
                   NOT a.attnotnull AS nullable,
                   pg_get_expr(d.adbin, d.adrelid) AS default_value,
                   col_description(%s, a.attnum) AS comment
            FROM pg_attribute a
            LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
            WHERE a.attrelid = %s
              AND a.attnum > 0
              AND NOT a.attisdropped
            ORDER BY a.attnum
            """,
            (oid, oid),
        ).fetchall()

        constraint_rows = conn.execute(
            """
            SELECT pg_get_constraintdef(con.oid) AS definition
            FROM pg_constraint con
            WHERE con.conrelid = %s
              AND con.contype IN ('p', 'f')
            ORDER BY CASE con.contype WHEN 'p' THEN 0 ELSE 1 END, con.conname
            """,
            (oid,),
        ).fetchall()

        comment_row = conn.execute(
            "SELECT obj_description(%s, 'pg_class')",
            (oid,),
        ).fetchone()
        comment = comment_row[0] if comment_row else None

        objects.append(
            SchemaObject(
                schema=schema,
                name=name,
                kind=_kind(relkind),
                columns=[
                    SchemaColumn(
                        name=row[0],
                        data_type=row[1],
                        not_null=not row[2],
                        default=row[3],
                        comment=row[4],
                    )
                    for row in column_rows
                ],
                constraints=[row[0] for row in constraint_rows],
                comment=comment,
            )
        )

    return objects


def _render_object(obj: SchemaObject) -> str:
    lines = [f"{obj.schema}.{obj.name} ({obj.kind})"]
    if obj.comment:
        lines.append(f"  COMMENT: {obj.comment}")
    if obj.constraints:
        lines.append("  CONSTRAINTS: " + " | ".join(obj.constraints))
    for column in obj.columns:
        parts = [column.name, column.data_type]
        if column.not_null:
            parts.append("NOT NULL")
        if column.default is not None:
            parts.append(f"DEFAULT {column.default}")
        line = "  - " + " ".join(parts)
        if column.comment:
            line += f": {column.comment}"
        lines.append(line)
    return "\n".join(lines)


_PREFERRED_OBJECTS = {
    "observations",
    "indicators",
    "countries",
    "coverage",
    "year_spine",
    "country_aliases",
    "dataset_metadata",
}


def render_schema_context(
    objects: list[SchemaObject],
    *,
    max_chars: int | None = None,
) -> str:
    """Put exact tables first and convenience views last.

    v_country_year is useful for quick spot checks, but it can be stale or
    use different columns. Exact answers must use observations.value.
    """
    preferred = [obj for obj in objects if obj.name in _PREFERRED_OBJECTS]
    warnings = [
        obj
        for obj in objects
        if obj.name == "v_country_year" and obj.name not in _PREFERRED_OBJECTS
    ]
    rest = [
        obj
        for obj in objects
        if obj.name not in _PREFERRED_OBJECTS and obj.name != "v_country_year"
    ]
    optional = [obj for obj in rest if obj.name in _OPTIONAL_OBJECTS]
    rest = [obj for obj in rest if obj.name not in _OPTIONAL_OBJECTS]
    ordered = preferred + rest + optional + warnings
    schema_note = (
        "Use public.observations.value for exact indicator values. "
        "Join public.indicators on indicator_code = code and public.countries on country_iso3 = iso3. "
        "Use full indicator codes; do not use ILIKE name patterns when a code is known. "
        "Use public.countries.short_name for common English names; name is the official name, "
        "not the common label. Use country_iso3 when known; use country_aliases for Arabic. "
        "v_country_year is a convenience materialized view; it can be stale or use different columns; "
        "do not use it for exact answers unless the question explicitly asks for it."
    )
    blocks: list[str] = []
    used = 0
    truncated = False
    for obj in ordered:
        block = _render_object(obj)
        if max_chars is not None and used + len(block) > max_chars:
            truncated = True
            continue
        blocks.append(block)
        used += len(block)

    text = schema_note + "\n\n" + "\n\n".join(blocks)
    if truncated:
        text = (text + "\n\n... [schema context truncated]").strip()
    return text


def build_schema_context(
    dsn: str | None = None,
    *,
    schema: str = "public",
    max_chars: int | None = 12000,
) -> SchemaContext:
    dsn = dsn or os.getenv("DATABASE_URL_READONLY") or get_settings().database_url_readonly
    if not dsn:
        raise RuntimeError("DATABASE_URL_READONLY is not set")

    with psycopg.connect(dsn) as conn:
        objects = load_schema(conn, schema=schema)
        indicator_rows = conn.execute(
            "SELECT code, name FROM public.indicators ORDER BY code"
        ).fetchall()

    text = render_schema_context(objects, max_chars=max_chars)
    if indicator_rows:
        indicator_map = "\n".join(f"- {code}: {name}" for code, name in indicator_rows)
        text = text + "\n\npublic.indicators (code/name map):\n" + indicator_map
    return SchemaContext(
        text=text,
        chars=len(text),
        approx_tokens=len(text) // 4,
        truncated="[schema context truncated]" in text,
    )
