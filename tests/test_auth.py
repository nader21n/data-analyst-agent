import logging

import pytest
from app import auth
from app.config import get_settings
from app.main import app
from fastapi.testclient import TestClient

VALID_KEY = "test-key-1"
SECOND_KEY = "test-key-2"
THIRD_KEY = "test-key-3"


@pytest.fixture(autouse=True)
def isolated_keys(monkeypatch):
    monkeypatch.setenv("ENV", "test")
    monkeypatch.setenv("API_KEYS", f"{VALID_KEY},{SECOND_KEY},{THIRD_KEY}")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client():
    return TestClient(app)


def test_health_is_public(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_protected_ping_requires_key(client):
    response = client.get("/protected/ping")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {"detail": "Unauthorized"}


def test_protected_ping_accepts_each_configured_key(client):
    for key in (VALID_KEY, SECOND_KEY, THIRD_KEY):
        response = client.get(
            "/protected/ping",
            headers={"Authorization": f"Bearer {key}"},
        )

        assert response.status_code == 200
        assert response.json() == {"status": "ok", "auth": "ok"}


def test_protected_ping_rejects_invalid_key(client):
    response = client.get(
        "/protected/ping",
        headers={"Authorization": "Bearer not-a-real-key"},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Unauthorized"}


def test_scheme_is_case_insensitive(client):
    response = client.get(
        "/protected/ping",
        headers={"Authorization": f"bearer {VALID_KEY}"},
    )

    assert response.status_code == 200


def test_extra_spaces_are_accepted(client):
    response = client.get(
        "/protected/ping",
        headers={"Authorization": f"Bearer    {VALID_KEY}"},
    )

    assert response.status_code == 200


def test_duplicate_authorization_headers_are_rejected(client):
    response = client.get(
        "/protected/ping",
        headers=[
            ("Authorization", f"Bearer {VALID_KEY}"),
            ("Authorization", f"Bearer {SECOND_KEY}"),
        ],
    )

    assert response.status_code == 401


def test_very_long_header_is_rejected_without_crash(client):
    response = client.get(
        "/protected/ping",
        headers={"Authorization": f"Bearer {'a' * 10_000}"},
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "authorization",
    [
        "Basic abc",
        "Bearer",
        "Bearer key with space",
    ],
)
def test_malformed_authorization_is_rejected(client, authorization):
    response = client.get(
        "/protected/ping",
        headers={"Authorization": authorization},
    )

    assert response.status_code == 401


def test_missing_and_invalid_are_indistinguishable(client):
    missing = client.get("/protected/ping")
    invalid = client.get(
        "/protected/ping",
        headers={"Authorization": "Bearer not-a-real-key"},
    )

    assert missing.status_code == invalid.status_code == 401
    assert missing.json() == invalid.json()


def test_health_db_requires_key(client):
    response = client.get("/health/db")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_openapi_declares_bearer_scheme(client):
    spec = client.get("/openapi.json").json()
    scheme = spec["components"]["securitySchemes"]["HTTPBearer"]

    assert scheme["type"] == "http"
    assert scheme["scheme"] == "bearer"


def test_docs_page_is_public(client):
    response = client.get("/docs")

    assert response.status_code == 200
    assert "Swagger UI" in response.text


def test_constant_time_helper_does_not_short_circuit(monkeypatch):
    calls = []
    original = auth.secrets.compare_digest

    def counting_compare(left, right):
        calls.append(1)
        return original(left, right)

    monkeypatch.setattr(auth.secrets, "compare_digest", counting_compare)
    settings = get_settings()

    assert auth.matches_any_key(VALID_KEY, settings.api_key_digests)
    assert len(calls) == len(settings.api_key_digests)


def test_no_secret_in_logs(client, caplog):
    caplog.set_level(logging.INFO)

    client.get("/protected/ping")
    client.get(
        "/protected/ping",
        headers={"Authorization": f"Bearer {VALID_KEY}"},
    )

    assert VALID_KEY not in caplog.text
    assert SECOND_KEY not in caplog.text
    assert THIRD_KEY not in caplog.text
