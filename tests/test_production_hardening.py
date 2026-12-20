import os

import pytest
from app.main import app
from fastapi.testclient import TestClient

READONLY_URL = os.getenv("DATABASE_URL_READONLY")


def test_security_headers() -> None:
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_ask_body_limit() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/ask",
            content=b"x" * 20_000,
            headers={
                "Authorization": "Bearer test-key-1",
                "content-type": "application/json",
            },
        )

    assert response.status_code == 413


@pytest.mark.skipif(not READONLY_URL, reason="DATABASE_URL_READONLY not set")
def test_health_ready_ok() -> None:
    with TestClient(app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
