import json
import logging

from app.main import app
from fastapi.testclient import TestClient


def test_json_log_contains_request_id(caplog):
    caplog.set_level(logging.INFO)
    client = TestClient(app)

    response = client.get("/health", headers={"x-request-id": "test-request-123"})

    assert response.status_code == 200

    logged = []
    for record in caplog.records:
        if record.name != "app":
            continue
        try:
            logged.append(json.loads(record.getMessage()))
        except json.JSONDecodeError:
            continue

    assert any(entry.get("request_id") == "test-request-123" for entry in logged)
