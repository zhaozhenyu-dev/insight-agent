import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.catalog import CatalogColumn, CatalogTable, Metric
from app.services.catalog_seed_service import seed_workspace_catalog


ROOT = Path(__file__).resolve().parents[2]
with (ROOT / "data" / "catalog" / "business_catalog.json").open(
    encoding="utf-8"
) as catalog_file:
    BUSINESS_CATALOG = json.load(catalog_file)
with (ROOT / "data" / "catalog" / "metrics.json").open(
    encoding="utf-8"
) as metrics_file:
    METRICS = json.load(metrics_file)


@pytest.fixture
def catalog_env():
    """提供测试客户端和可以写入种子数据的数据库会话工厂。"""
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    testing_session = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    def override_get_db():
        with testing_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, testing_session
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def register_and_login(
    client: TestClient,
    email: str,
) -> dict[str, str]:
    """注册用户并返回认证请求头。"""
    password = "TestPass123!"
    register = client.post(
        "/api/auth/register",
        json={"email": email, "password": password},
    )
    assert register.status_code == 201
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    return {
        "Authorization": f"Bearer {login.json()['access_token']}",
    }


def create_workspace(
    client: TestClient,
    headers: dict[str, str],
    slug: str = "catalog-demo",
) -> int:
    """创建一个测试工作空间并返回编号。"""
    response = client.post(
        "/api/workspaces",
        headers=headers,
        json={
            "name": "目录测试公司",
            "slug": slug,
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def seed_workspace(testing_session, workspace_id: int) -> None:
    """向指定工作空间写入完整目录种子。"""
    with testing_session() as session:
        seed_workspace_catalog(
            session,
            workspace_id,
            BUSINESS_CATALOG,
            METRICS,
        )
        session.commit()


def search(
    client: TestClient,
    headers: dict[str, str],
    workspace_id: int,
    query: str,
):
    """调用目录检索接口。"""
    return client.get(
        f"/api/workspaces/{workspace_id}/catalog/search",
        headers=headers,
        params={"q": query},
    )


def test_refund_query_returns_metric_and_source_tables(catalog_env):
    client, testing_session = catalog_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(client, headers)
    seed_workspace(testing_session, workspace_id)

    response = search(
        client,
        headers,
        workspace_id,
        "退款率用什么算",
    )

    assert response.status_code == 200
    data = response.json()
    assert [metric["code"] for metric in data["metrics"]] == [
        "amount_refund_rate"
    ]
    assert set(data["metrics"][0]["source_tables"]) == {
        "orders",
        "refunds",
    }
    assert set(data["metrics"][0]["source_columns"]) == {
        "orders.paid_amount",
        "refunds.refund_amount",
    }
    assert {
        table["table_name"] for table in data["tables"]
    } >= {"orders", "refunds"}


def test_sales_query_keeps_both_metric_definitions(catalog_env):
    client, testing_session = catalog_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(client, headers)
    seed_workspace(testing_session, workspace_id)

    response = search(client, headers, workspace_id, "销售额")

    assert response.status_code == 200
    codes = {
        metric["code"]
        for metric in response.json()["metrics"]
    }
    assert codes == {
        "order_sales_amount",
        "paid_sales_amount",
    }


def test_order_amount_query_finds_tables_and_columns(catalog_env):
    client, testing_session = catalog_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(client, headers)
    seed_workspace(testing_session, workspace_id)

    response = search(
        client,
        headers,
        workspace_id,
        "订单金额相关表有哪些",
    )

    assert response.status_code == 200
    table_names = {
        table["table_name"]
        for table in response.json()["tables"]
    }
    assert table_names >= {"orders", "order_items"}
    orders = next(
        table
        for table in response.json()["tables"]
        if table["table_name"] == "orders"
    )
    assert "order_amount" in {
        column["column_name"]
        for column in orders["columns"]
    }


def test_region_filter_query_returns_orders_and_regions(catalog_env):
    client, testing_session = catalog_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(client, headers)
    seed_workspace(testing_session, workspace_id)

    response = search(
        client,
        headers,
        workspace_id,
        "华北地区的支付订单数是多少？",
    )

    assert response.status_code == 200
    assert {
        table["table_name"]
        for table in response.json()["tables"]
    } == {"orders", "regions"}


def test_viewer_can_search_but_outsider_gets_404(catalog_env):
    client, testing_session = catalog_env
    owner_headers = register_and_login(client, "owner@example.com")
    viewer_headers = register_and_login(client, "viewer@example.com")
    outsider_headers = register_and_login(
        client,
        "outsider@example.com",
    )
    workspace_id = create_workspace(client, owner_headers)
    seed_workspace(testing_session, workspace_id)

    added = client.post(
        f"/api/workspaces/{workspace_id}/members",
        headers=owner_headers,
        json={
            "email": "viewer@example.com",
            "role": "viewer",
        },
    )
    assert added.status_code == 201

    viewer_response = search(
        client,
        viewer_headers,
        workspace_id,
        "退款率",
    )
    outsider_response = search(
        client,
        outsider_headers,
        workspace_id,
        "退款率",
    )

    assert viewer_response.status_code == 200
    assert outsider_response.status_code == 404


def test_search_only_reads_requested_workspace_catalog(catalog_env):
    client, testing_session = catalog_env
    headers = register_and_login(client, "owner@example.com")
    first_id = create_workspace(
        client,
        headers,
        "first-workspace",
    )
    second_id = create_workspace(
        client,
        headers,
        "second-workspace",
    )
    seed_workspace(testing_session, first_id)

    first_response = search(
        client,
        headers,
        first_id,
        "退款率",
    )
    second_response = search(
        client,
        headers,
        second_id,
        "退款率",
    )

    assert first_response.status_code == 200
    assert first_response.json()["metrics"]
    assert second_response.status_code == 200
    assert second_response.json()["metrics"] == []
    assert second_response.json()["tables"] == []


def test_inactive_catalog_items_are_not_returned(catalog_env):
    client, testing_session = catalog_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(client, headers)
    seed_workspace(testing_session, workspace_id)

    with testing_session() as session:
        metric = session.scalar(
            select(Metric).where(
                Metric.workspace_id == workspace_id,
                Metric.code == "amount_refund_rate",
            )
        )
        orders = session.scalar(
            select(CatalogTable).where(
                CatalogTable.table_name == "orders"
            )
        )
        paid_amount = session.scalar(
            select(CatalogColumn).where(
                CatalogColumn.table_id == orders.id,
                CatalogColumn.column_name == "paid_amount",
            )
        )
        metric.is_active = False
        orders.is_active = False
        paid_amount.is_active = False
        session.commit()

    response = search(client, headers, workspace_id, "退款率")

    assert response.status_code == 200
    assert response.json()["metrics"] == []
    assert "orders" not in {
        table["table_name"]
        for table in response.json()["tables"]
    }


def test_blank_query_returns_422(catalog_env):
    client, testing_session = catalog_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(client, headers)
    seed_workspace(testing_session, workspace_id)

    response = search(client, headers, workspace_id, "   ")

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Search query cannot be blank"
    )
