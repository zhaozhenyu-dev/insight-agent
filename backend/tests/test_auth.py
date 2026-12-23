import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import get_db
from app.main import app


@pytest.fixture
def client():
    """每个测试创建一个独立的内存数据库。"""
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_register_normalizes_email(client):
    response = client.post(
        "/api/auth/register",
        json={
            "email": " Test@Example.COM ",
            "password": "TestPass123!",
        },
    )

    assert response.status_code == 201
    data = response.json()

    assert data["email"] == "test@example.com"
    assert data["status"] == "active"
    assert "password" not in data
    assert "password_hash" not in data


def test_register_duplicate_email_returns_409(client):
    payload = {
        "email": "test@example.com",
        "password": "TestPass123!",
    }

    first = client.post("/api/auth/register", json=payload)
    second = client.post("/api/auth/register", json=payload)

    assert first.status_code == 201
    assert second.status_code == 409


def test_register_is_disabled_in_public_demo(client, monkeypatch):
    monkeypatch.setenv("PUBLIC_REGISTRATION_ENABLED", "false")

    response = client.post(
        "/api/auth/register",
        json={
            "email": "blocked@example.com",
            "password": "TestPass123!",
        },
    )

    assert response.status_code == 403
    assert "演示环境" in response.json()["detail"]


def test_login_and_authenticated_me(client):
    client.post(
        "/api/auth/register",
        json={
            "email": "test@example.com",
            "password": "TestPass123!",
        },
    )

    login = client.post(
        "/api/auth/login",
        json={
            "email": "TEST@example.com",
            "password": "TestPass123!",
        },
    )

    assert login.status_code == 200
    token = login.json()["access_token"]
    assert login.json()["token_type"] == "bearer"

    me = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert me.status_code == 200
    assert me.json()["email"] == "test@example.com"


def test_login_rejects_wrong_password(client):
    client.post(
        "/api/auth/register",
        json={
            "email": "test@example.com",
            "password": "TestPass123!",
        },
    )

    response = client.post(
        "/api/auth/login",
        json={
            "email": "test@example.com",
            "password": "WrongPass123!",
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"


def test_me_requires_token(client):
    response = client.get("/api/auth/me")

    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication required"


def test_me_rejects_invalid_token(client):
    response = client.get(
        "/api/auth/me",
        headers={"Authorization": "Bearer invalid-token"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired token"


def test_register_rejects_invalid_input(client):
    invalid_email = client.post(
        "/api/auth/register",
        json={
            "email": "not-an-email",
            "password": "TestPass123!",
        },
    )
    short_password = client.post(
        "/api/auth/register",
        json={
            "email": "test@example.com",
            "password": "123",
        },
    )

    assert invalid_email.status_code == 422
    assert short_password.status_code == 422
