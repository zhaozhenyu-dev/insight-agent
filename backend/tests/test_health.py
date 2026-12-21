from fastapi.testclient import TestClient

from backend.app.main import app


client = TestClient(app)


def test_health_status_code():
    response = client.get("/health")

    assert response.status_code == 200


def test_health_response_body():
    response = client.get("/health")

    assert response.json() == {
        "status": "ok",
        "service": "insight-agent",
    }


def test_ready_without_database(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["code"] == "database_not_configured"


def test_ready_with_database(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://example")

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"