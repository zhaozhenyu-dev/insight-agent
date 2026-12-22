import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.services import workspace_service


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


def register_and_login(
    client: TestClient,
    email: str,
) -> dict[str, str]:
    """注册测试用户，并返回认证请求头。"""
    password = "TestPass123!"
    register = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": password,
        },
    )
    assert register.status_code == 201

    login = client.post(
        "/api/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )
    assert login.status_code == 200
    return {
        "Authorization": f"Bearer {login.json()['access_token']}",
    }


def create_workspace(
    client: TestClient,
    headers: dict[str, str],
    slug: str = "demo-company",
) -> dict:
    """创建测试工作空间并返回响应内容。"""
    response = client.post(
        "/api/workspaces",
        headers=headers,
        json={
            "name": "演示公司",
            "slug": slug,
        },
    )
    assert response.status_code == 201
    return response.json()


def add_member(
    client: TestClient,
    headers: dict[str, str],
    workspace_id: int,
    email: str,
    role: str,
):
    """调用添加成员接口，保留响应供测试断言。"""
    return client.post(
        f"/api/workspaces/{workspace_id}/members",
        headers=headers,
        json={
            "email": email,
            "role": role,
        },
    )


def test_create_workspace_assigns_owner(client):
    owner_headers = register_and_login(
        client,
        "owner@example.com",
    )

    workspace = create_workspace(client, owner_headers)

    assert workspace["name"] == "演示公司"
    assert workspace["slug"] == "demo-company"
    assert workspace["role"] == "owner"


def test_duplicate_slug_returns_409_and_rolls_back(client, monkeypatch):
    first_headers = register_and_login(
        client,
        "first@example.com",
    )
    create_workspace(client, first_headers)

    second_headers = register_and_login(
        client,
        "second@example.com",
    )

    # 模拟两个请求同时通过业务层查重，最终由数据库唯一约束拦截。
    monkeypatch.setattr(
        workspace_service,
        "get_workspace_by_slug",
        lambda session, slug: None,
    )
    response = client.post(
        "/api/workspaces",
        headers=second_headers,
        json={
            "name": "另一个公司",
            "slug": "demo-company",
        },
    )

    assert response.status_code == 409
    listed = client.get("/api/workspaces", headers=second_headers)
    assert listed.status_code == 200
    assert listed.json() == []


def test_list_only_returns_current_users_workspaces(client):
    first_headers = register_and_login(
        client,
        "first@example.com",
    )
    second_headers = register_and_login(
        client,
        "second@example.com",
    )
    create_workspace(client, first_headers, "first-company")
    create_workspace(client, second_headers, "second-company")

    response = client.get(
        "/api/workspaces",
        headers=first_headers,
    )

    assert response.status_code == 200
    assert [item["slug"] for item in response.json()] == [
        "first-company"
    ]


def test_non_member_gets_404_for_workspace(client):
    owner_headers = register_and_login(
        client,
        "owner@example.com",
    )
    outsider_headers = register_and_login(
        client,
        "outsider@example.com",
    )
    workspace = create_workspace(client, owner_headers)

    response = client.get(
        f"/api/workspaces/{workspace['id']}",
        headers=outsider_headers,
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Workspace not found"


def test_viewer_cannot_add_members(client):
    owner_headers = register_and_login(
        client,
        "owner@example.com",
    )
    viewer_headers = register_and_login(
        client,
        "viewer@example.com",
    )
    register_and_login(client, "new-user@example.com")
    workspace = create_workspace(client, owner_headers)

    added = add_member(
        client,
        owner_headers,
        workspace["id"],
        "viewer@example.com",
        "viewer",
    )
    assert added.status_code == 201

    response = add_member(
        client,
        viewer_headers,
        workspace["id"],
        "new-user@example.com",
        "analyst",
    )

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "Insufficient workspace permissions"
    )


def test_admin_can_add_analyst_but_not_another_admin(client):
    owner_headers = register_and_login(
        client,
        "owner@example.com",
    )
    admin_headers = register_and_login(
        client,
        "admin@example.com",
    )
    register_and_login(client, "analyst@example.com")
    register_and_login(client, "second-admin@example.com")
    workspace = create_workspace(client, owner_headers)

    admin_added = add_member(
        client,
        owner_headers,
        workspace["id"],
        "admin@example.com",
        "admin",
    )
    assert admin_added.status_code == 201
    assert admin_added.json()["role"] == "admin"

    analyst_added = add_member(
        client,
        admin_headers,
        workspace["id"],
        "analyst@example.com",
        "analyst",
    )
    assert analyst_added.status_code == 201

    forbidden = add_member(
        client,
        admin_headers,
        workspace["id"],
        "second-admin@example.com",
        "admin",
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["detail"] == (
        "Current role cannot assign the requested role"
    )


def test_owner_can_add_admin_but_member_cannot_be_duplicated(client):
    owner_headers = register_and_login(
        client,
        "owner@example.com",
    )
    register_and_login(client, "admin@example.com")
    workspace = create_workspace(client, owner_headers)

    first = add_member(
        client,
        owner_headers,
        workspace["id"],
        "admin@example.com",
        "admin",
    )
    second = add_member(
        client,
        owner_headers,
        workspace["id"],
        "admin@example.com",
        "viewer",
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["detail"] == (
        "User is already a workspace member"
    )


def test_owner_role_cannot_be_assigned_through_member_api(client):
    owner_headers = register_and_login(
        client,
        "owner@example.com",
    )
    register_and_login(client, "another-owner@example.com")
    workspace = create_workspace(client, owner_headers)

    response = add_member(
        client,
        owner_headers,
        workspace["id"],
        "another-owner@example.com",
        "owner",
    )

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "Current role cannot assign the requested role"
    )
