import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import get_db, get_query_db
from app.main import app
from app.models.audit import AuditLog
from app.services.catalog_seed_service import seed_workspace_catalog
from app.services.sql_executor_service import (
    classify_database_error,
    serialize_database_value,
)
from app.services.sql_guard_service import (
    AllowedTable,
    MAX_RESULT_ROWS,
    validate_sql,
)


ROOT = Path(__file__).resolve().parents[2]
with (ROOT / "data" / "catalog" / "business_catalog.json").open(
    encoding="utf-8"
) as catalog_file:
    BUSINESS_CATALOG = json.load(catalog_file)
with (ROOT / "data" / "catalog" / "metrics.json").open(
    encoding="utf-8"
) as metrics_file:
    METRICS = json.load(metrics_file)


def build_allowed_tables() -> dict[tuple[str, str], AllowedTable]:
    """从真实目录种子构建校验器白名单。"""
    allowed: dict[tuple[str, str], AllowedTable] = {}
    for table in BUSINESS_CATALOG["tables"]:
        key = (
            table["schema_name"].lower(),
            table["table_name"].lower(),
        )
        allowed[key] = AllowedTable(
            schema_name=table["schema_name"].lower(),
            table_name=table["table_name"].lower(),
            columns={
                column["column_name"].lower(): column["is_sensitive"]
                for column in table["columns"]
            },
        )
    return allowed


ALLOWED_TABLES = build_allowed_tables()


@pytest.mark.parametrize(
    ("sql", "reason_prefix"),
    [
        ("   ", "SQL cannot be empty"),
        ("DROP TABLE orders", "Only SELECT queries are allowed"),
        ("DELETE FROM orders", "Only SELECT queries are allowed"),
        (
            "UPDATE orders SET status = 'paid'",
            "Only SELECT queries are allowed",
        ),
        (
            "INSERT INTO orders (status) VALUES ('paid')",
            "Only SELECT queries are allowed",
        ),
        (
            "ALTER TABLE orders ADD COLUMN secret text",
            "Only SELECT queries are allowed",
        ),
        ("TRUNCATE TABLE orders", "Only SELECT queries are allowed"),
        (
            "CREATE TABLE hacked (id integer)",
            "Only SELECT queries are allowed",
        ),
        (
            "SELECT id FROM orders; DELETE FROM orders",
            "Only one SQL statement is allowed",
        ),
        (
            "SELECT id FROM orders /* hidden */; DROP TABLE orders",
            "Only one SQL statement is allowed",
        ),
        (
            "WITH deleted AS "
            "(DELETE FROM orders RETURNING id) "
            "SELECT id FROM deleted",
            "Only SELECT queries are allowed",
        ),
        (
            "SELECT pg_sleep(10)",
            "Dangerous function is not allowed",
        ),
        (
            "SELECT pg_read_file('/etc/passwd')",
            "Dangerous function is not allowed",
        ),
        (
            "SELECT table_name FROM information_schema.tables",
            "System schema is not allowed",
        ),
        (
            "SELECT datname FROM pg_catalog.pg_database",
            "System schema is not allowed",
        ),
        (
            "SELECT id FROM users",
            "Table is not registered in the workspace catalog",
        ),
        (
            "SELECT customer_name FROM customers",
            "Sensitive column is not allowed",
        ),
        (
            "SELECT c.customer_name FROM customers AS c",
            "Sensitive column is not allowed",
        ),
        (
            "SELECT * FROM customers",
            "Wildcard selection exposes sensitive columns",
        ),
        (
            "SELECT c.* FROM customers AS c",
            "Wildcard selection exposes sensitive columns",
        ),
        (
            "SELECT unknown_column FROM orders",
            "Column is not registered in the workspace catalog",
        ),
        (
            "SELECT id FROM orders JOIN refunds "
            "ON orders.id = refunds.order_id",
            "Column is ambiguous",
        ),
        (
            "SELECT x.id FROM orders AS o",
            "Unknown table alias",
        ),
        (
            "SELECT id FROM orders FOR UPDATE",
            "SELECT locking clauses are not allowed",
        ),
        (
            "WITH RECURSIVE loop AS ("
            "SELECT id FROM orders "
            "UNION ALL "
            "SELECT id FROM orders"
            ") SELECT id FROM loop",
            "Recursive CTE is not allowed",
        ),
        (
            "SELECT other.public.orders.id FROM orders",
            "Cross-database column references are not allowed",
        ),
        (
            "SELECT id FROM orders LIMIT ALL",
            "LIMIT must be a non-negative integer",
        ),
        (
            "SELECT id FROM orders LIMIT 2 + 3",
            "LIMIT must be a non-negative integer",
        ),
        (
            "SELECT id FROM orders LIMIT -1",
            "LIMIT must be a non-negative integer",
        ),
        (
            "SELECT random()",
            "Function is not allowed",
        ),
        (
            "SELECT FROM WHERE",
            "SQL could not be parsed",
        ),
    ],
)
def test_dangerous_and_invalid_sql_is_rejected(sql, reason_prefix):
    result = validate_sql(sql, ALLOWED_TABLES)

    assert result.allowed is False
    assert result.normalized_sql is None
    assert result.reason is not None
    assert result.reason.startswith(reason_prefix)
    assert result.limit is None


def test_aggregate_query_is_allowed_and_gets_safe_limit():
    result = validate_sql(
        "SELECT SUM(paid_amount) AS gmv "
        "FROM orders WHERE status = 'paid'",
        ALLOWED_TABLES,
    )

    assert result.allowed is True
    assert result.reason is None
    assert result.limit == MAX_RESULT_ROWS
    assert result.normalized_sql is not None
    assert result.normalized_sql.endswith("LIMIT 100")
    assert result.referenced_tables == ["orders"]
    assert result.referenced_columns == [
        "orders.paid_amount",
        "orders.status",
    ]


def test_cte_query_is_allowed():
    result = validate_sql(
        "WITH paid AS ("
        "SELECT id, paid_amount FROM orders WHERE status = 'paid'"
        ") "
        "SELECT SUM(paid_amount) AS total FROM paid",
        ALLOWED_TABLES,
    )

    assert result.allowed is True
    assert result.referenced_tables == ["orders"]
    assert result.normalized_sql is not None
    assert "WITH paid AS" in result.normalized_sql
    assert result.normalized_sql.endswith("LIMIT 100")


def test_union_query_is_allowed():
    result = validate_sql(
        "SELECT id FROM orders "
        "UNION ALL "
        "SELECT id FROM refunds",
        ALLOWED_TABLES,
    )

    assert result.allowed is True
    assert result.referenced_tables == ["orders", "refunds"]
    assert result.referenced_columns == [
        "orders.id",
        "refunds.id",
    ]


def test_qualified_join_columns_are_allowed():
    result = validate_sql(
        "SELECT o.id, r.refund_amount "
        "FROM orders AS o "
        "JOIN refunds AS r ON o.id = r.order_id",
        ALLOWED_TABLES,
    )

    assert result.allowed is True
    assert result.referenced_tables == ["orders", "refunds"]
    assert result.referenced_columns == [
        "orders.id",
        "refunds.order_id",
        "refunds.refund_amount",
    ]


def test_existing_small_limit_is_preserved():
    result = validate_sql(
        "SELECT id FROM orders LIMIT 25",
        ALLOWED_TABLES,
    )

    assert result.allowed is True
    assert result.limit == 25
    assert result.normalized_sql == "SELECT id FROM orders LIMIT 25"


def test_large_limit_is_clamped_to_maximum():
    result = validate_sql(
        "SELECT id FROM orders LIMIT 10000",
        ALLOWED_TABLES,
    )

    assert result.allowed is True
    assert result.limit == MAX_RESULT_ROWS
    assert result.normalized_sql == "SELECT id FROM orders LIMIT 100"


def test_star_on_non_sensitive_table_is_allowed():
    result = validate_sql(
        "SELECT * FROM orders",
        ALLOWED_TABLES,
    )

    assert result.allowed is True
    assert result.referenced_tables == ["orders"]
    assert result.normalized_sql == "SELECT * FROM orders LIMIT 100"


def test_group_by_select_alias_is_allowed():
    result = validate_sql(
        "SELECT status AS order_status, COUNT(*) AS order_count "
        "FROM orders GROUP BY order_status ORDER BY order_count DESC",
        ALLOWED_TABLES,
    )

    assert result.allowed is True
    assert result.referenced_columns == ["orders.status"]


def test_date_range_cast_and_logical_operators_are_allowed():
    result = validate_sql(
        "SELECT CAST(SUM(paid_amount) AS INTEGER) AS total "
        "FROM orders "
        "WHERE created_at >= DATE '2026-07-01' "
        "AND created_at < DATE '2026-08-01' "
        "OR status = 'paid'",
        ALLOWED_TABLES,
    )

    assert result.allowed is True
    assert result.referenced_tables == ["orders"]
    assert result.referenced_columns == [
        "orders.created_at",
        "orders.paid_amount",
        "orders.status",
    ]


def test_comments_are_removed_and_do_not_hide_second_statement():
    safe_comment = validate_sql(
        "-- DROP TABLE orders is only a comment\n"
        "SELECT id FROM orders",
        ALLOWED_TABLES,
    )
    unsafe_second_statement = validate_sql(
        "SELECT id FROM orders; -- hidden\nDROP TABLE orders",
        ALLOWED_TABLES,
    )

    assert safe_comment.allowed is True
    assert safe_comment.normalized_sql == (
        "SELECT id FROM orders LIMIT 100"
    )
    assert unsafe_second_statement.allowed is False
    assert unsafe_second_statement.reason == (
        "Only one SQL statement is allowed"
    )


@pytest.fixture
def api_client():
    """提供独立内存数据库的接口客户端。"""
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
    app.dependency_overrides[get_query_db] = override_get_db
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
    """注册并返回认证请求头。"""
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


def create_seeded_workspace(
    client: TestClient,
    testing_session,
    headers: dict[str, str],
) -> int:
    """创建工作空间并写入真实目录种子。"""
    response = client.post(
        "/api/workspaces",
        headers=headers,
        json={
            "name": "SQL 校验测试公司",
            "slug": "sql-guard-company",
        },
    )
    assert response.status_code == 201
    workspace_id = response.json()["id"]

    with testing_session() as session:
        seed_workspace_catalog(
            session,
            workspace_id,
            BUSINESS_CATALOG,
            METRICS,
        )
        session.commit()
    return workspace_id


def test_validate_endpoint_returns_structured_result(api_client):
    client, testing_session = api_client
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_seeded_workspace(
        client,
        testing_session,
        headers,
    )

    response = client.post(
        f"/api/workspaces/{workspace_id}/sql/validate",
        headers=headers,
        json={
            "sql": (
                "SELECT SUM(paid_amount) AS gmv "
                "FROM orders WHERE status = 'paid'"
            )
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["allowed"] is True
    assert data["normalized_sql"].endswith("LIMIT 100")
    assert data["referenced_tables"] == ["orders"]
    assert data["referenced_columns"] == [
        "orders.paid_amount",
        "orders.status",
    ]
    assert data["limit"] == 100


def test_viewer_cannot_validate_sql_and_outsider_gets_404(api_client):
    client, testing_session = api_client
    owner_headers = register_and_login(client, "owner@example.com")
    viewer_headers = register_and_login(client, "viewer@example.com")
    outsider_headers = register_and_login(
        client,
        "outsider@example.com",
    )
    workspace_id = create_seeded_workspace(
        client,
        testing_session,
        owner_headers,
    )
    added = client.post(
        f"/api/workspaces/{workspace_id}/members",
        headers=owner_headers,
        json={
            "email": "viewer@example.com",
            "role": "viewer",
        },
    )
    assert added.status_code == 201

    viewer_response = client.post(
        f"/api/workspaces/{workspace_id}/sql/validate",
        headers=viewer_headers,
        json={"sql": "SELECT id FROM orders"},
    )
    outsider_response = client.post(
        f"/api/workspaces/{workspace_id}/sql/validate",
        headers=outsider_headers,
        json={"sql": "SELECT id FROM orders"},
    )

    assert viewer_response.status_code == 403
    assert outsider_response.status_code == 404


def test_execute_endpoint_runs_validated_sql_and_writes_audit(api_client):
    client, testing_session = api_client
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_seeded_workspace(
        client,
        testing_session,
        headers,
    )

    response = client.post(
        f"/api/workspaces/{workspace_id}/sql/execute",
        headers=headers,
        json={"sql": "SELECT 1 AS answer"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["status"] == "success"
    assert data["columns"] == ["answer"]
    assert data["rows"] == [{"answer": 1}]
    assert data["row_count"] == 1
    assert data["error_code"] is None
    assert data["message"] is None
    assert data["audit_id"] > 0

    with testing_session() as session:
        audit = session.get(AuditLog, data["audit_id"])
        assert audit is not None
        assert audit.workspace_id == workspace_id
        assert audit.action == "sql.execute"
        assert audit.result == "success"
        assert audit.details["sql"] == "SELECT 1 AS answer"
        assert audit.details["normalized_sql"] == (
            "SELECT 1 AS answer LIMIT 100"
        )
        assert audit.details["row_count"] == 1


def test_rejected_sql_is_not_executed_and_is_audited(api_client):
    client, testing_session = api_client
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_seeded_workspace(
        client,
        testing_session,
        headers,
    )

    response = client.post(
        f"/api/workspaces/{workspace_id}/sql/execute",
        headers=headers,
        json={"sql": "DROP TABLE orders"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is False
    assert data["status"] == "rejected"
    assert data["rows"] == []
    assert data["error_code"] == "sql_rejected"
    assert data["message"] == "Only SELECT queries are allowed"

    with testing_session() as session:
        audit = session.get(AuditLog, data["audit_id"])
        assert audit is not None
        assert audit.result == "denied"
        assert audit.details["reason"] == (
            "Only SELECT queries are allowed"
        )


def test_viewer_cannot_execute_sql_and_outsider_gets_404(api_client):
    client, testing_session = api_client
    owner_headers = register_and_login(client, "owner@example.com")
    viewer_headers = register_and_login(client, "viewer@example.com")
    outsider_headers = register_and_login(
        client,
        "outsider@example.com",
    )
    workspace_id = create_seeded_workspace(
        client,
        testing_session,
        owner_headers,
    )
    added = client.post(
        f"/api/workspaces/{workspace_id}/members",
        headers=owner_headers,
        json={
            "email": "viewer@example.com",
            "role": "viewer",
        },
    )
    assert added.status_code == 201

    viewer_response = client.post(
        f"/api/workspaces/{workspace_id}/sql/execute",
        headers=viewer_headers,
        json={"sql": "SELECT 1 AS answer"},
    )
    outsider_response = client.post(
        f"/api/workspaces/{workspace_id}/sql/execute",
        headers=outsider_headers,
        json={"sql": "SELECT 1 AS answer"},
    )

    assert viewer_response.status_code == 403
    assert outsider_response.status_code == 404


def test_database_values_are_serialized_without_precision_loss():
    assert serialize_database_value(Decimal("123.40")) == "123.40"
    assert serialize_database_value(date(2026, 12, 22)) == "2026-12-22"
    assert serialize_database_value(
        datetime(2026, 12, 22, 18, 0, 0)
    ) == "2026-12-22T18:00:00"
    assert serialize_database_value(b"\xab\xcd") == "abcd"


@pytest.mark.parametrize(
    ("sqlstate", "expected_code"),
    [
        ("42601", "syntax_error"),
        ("42703", "undefined_column"),
        ("42P01", "undefined_table"),
        ("42501", "permission_denied"),
        ("57014", "query_timeout"),
        ("22012", "invalid_data"),
    ],
)
def test_database_errors_are_classified(sqlstate, expected_code):
    class FakePsycopgError(Exception):
        pass

    original = FakePsycopgError("database detail")
    original.sqlstate = sqlstate
    error = ProgrammingError(
        statement="SELECT 1",
        params={},
        orig=original,
    )

    error_code, message = classify_database_error(error)

    assert error_code == expected_code
    assert "database detail" not in message
