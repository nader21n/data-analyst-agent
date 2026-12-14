from app.main import app
from fastapi.testclient import TestClient


def test_health_db_returns_200_when_database_available(monkeypatch):
    monkeypatch.setattr("app.main.fetch_one", lambda *args, **kwargs: (1,))
    client = TestClient(app)

    response = client.get("/health/db")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_db_returns_503_when_database_unavailable(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr("app.main.fetch_one", boom)
    client = TestClient(app)

    response = client.get("/health/db")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}
