from fastapi.testclient import TestClient

from app.main import app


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


def test_ready_when_database_unavailable(monkeypatch):
    monkeypatch.setattr(
        "app.main.check_database_health",
        lambda: False,
    )

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["code"] == "database_unavailable"


def test_ready_when_database_available(monkeypatch):
    monkeypatch.setattr(
        "app.main.check_database_health",
        lambda: True,
    )

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"