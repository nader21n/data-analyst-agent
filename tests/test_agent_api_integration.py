import os

import pytest
from app.agent.api import get_llm
from app.llm import FakeLLM
from app.main import app
from app.rate_limit import reset_rate_limiter
from fastapi.testclient import TestClient

DATABASE_URL_READONLY = os.getenv("DATABASE_URL_READONLY")

pytestmark = pytest.mark.skipif(
    not DATABASE_URL_READONLY,
    reason="DATABASE_URL_READONLY not set",
)


@pytest.fixture()
def client():
    reset_rate_limiter()
    app.dependency_overrides.clear()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_ask_real_db_ok(client) -> None:
    app.dependency_overrides[get_llm] = lambda: FakeLLM(
        responses=[
            "SELECT country_iso3, year, value FROM public.observations "
            "ORDER BY country_iso3, year LIMIT 5"
        ]
    )

    response = client.post(
        "/ask",
        json={"question": "first rows"},
        headers={"Authorization": "Bearer test-key-1"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "OK"
    assert len(body["rows"]) == 5
    assert body["truncated"] is False


def test_ask_real_db_refusal(client) -> None:
    app.dependency_overrides[get_llm] = lambda: FakeLLM(responses=["SELECT * FROM pg_user"])

    response = client.post(
        "/ask",
        json={"question": "users"},
        headers={"Authorization": "Bearer test-key-1"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "GUARD_REFUSED"
