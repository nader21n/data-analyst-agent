from __future__ import annotations

import logging
from typing import Any

from app.config import get_settings
from psycopg_pool import ConnectionPool

logger = logging.getLogger("app.db")

_pool: ConnectionPool | None = None


def _get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        settings = get_settings()
        if not settings.database_url_readonly:
            raise RuntimeError("DATABASE_URL_READONLY is not set")
        _pool = ConnectionPool(
            conninfo=settings.database_url_readonly,
            min_size=0,
            max_size=5,
            open=False,
            timeout=3,
        )
        logger.info("readonly pool created")
    return _pool


def ensure_readonly_pool() -> ConnectionPool:
    pool = _get_pool()
    if pool.closed:
        pool.open(timeout=3)
    return pool


def close_readonly_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def fetch_one(query: str, params: tuple[Any, ...] = ()) -> Any:
    pool = ensure_readonly_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            return cur.fetchone()
