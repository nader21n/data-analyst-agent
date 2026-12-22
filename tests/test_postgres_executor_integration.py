import asyncio
import os

import pytest
from app.agent.postgres_executor import PostgresExecutor
from app.db import close_readonly_pool

DATABASE_URL_READONLY = os.getenv("DATABASE_URL_READONLY")

pytestmark = pytest.mark.skipif(
    not DATABASE_URL_READONLY,
    reason="DATABASE_URL_READONLY not set",
)


@pytest.fixture(scope="module", autouse=True)
def close_pool():
    yield
    close_readonly_pool()


@pytest.mark.supabase
def test_executor_real_read_select() -> None:
    executor = PostgresExecutor()

    result = asyncio.run(
        executor.execute(
            "SELECT country_iso3, year, value FROM public.observations "
            "ORDER BY country_iso3, year LIMIT 5"
        )
    )

    assert result.error is None
    assert len(result.rows) == 5
    assert result.truncated is False


def test_executor_row_cap_generated() -> None:
    executor = PostgresExecutor()

    result = asyncio.run(executor.execute("SELECT g FROM generate_series(1, 500) g"))

    assert result.error is None
    assert len(result.rows) == 200
    assert result.truncated is True


@pytest.mark.supabase
def test_executor_real_dataset_row_cap() -> None:
    executor = PostgresExecutor()

    result = asyncio.run(
        executor.execute("SELECT country_iso3, year, value FROM public.observations LIMIT 1000")
    )

    assert result.error is None
    assert len(result.rows) == 200
    assert result.truncated is True


@pytest.mark.supabase
def test_executor_real_read_only_denies_update() -> None:
    executor = PostgresExecutor()

    result = asyncio.run(
        executor.execute("UPDATE public.countries SET name = name WHERE iso3 = 'EGY'")
    )

    assert result.error == "read_only_transaction"
    assert result.transient is False
    assert result.rows == ()
