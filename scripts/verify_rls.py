from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.db.rls import set_workspace_context  # noqa: E402
from app.db.session import (  # noqa: E402
    SessionLocal,
    app_engine,
    query_engine,
)


DIRECT_TABLES = (
    "regions",
    "customers",
    "orders",
    "order_items",
    "refunds",
    "data_sources",
    "metrics",
    "audit_logs",
    "query_runs",
    "agent_steps",
)

CATALOG_TABLE_COUNT = """
SELECT count(*)
FROM catalog_tables AS catalog_table
JOIN data_sources AS source
  ON source.id = catalog_table.data_source_id
WHERE source.workspace_id = :workspace_id
"""

CATALOG_COLUMN_COUNT = """
SELECT count(*)
FROM catalog_columns AS catalog_column
JOIN catalog_tables AS catalog_table
  ON catalog_table.id = catalog_column.table_id
JOIN data_sources AS source
  ON source.id = catalog_table.data_source_id
WHERE source.workspace_id = :workspace_id
"""

PROTECTED_TABLES = (
    *DIRECT_TABLES,
    "catalog_tables",
    "catalog_columns",
)


def admin_count(workspace_id: int, table_name: str) -> int:
    """用管理员连接计算不受 RLS 影响的期望行数。"""
    with SessionLocal() as session:
        if table_name in DIRECT_TABLES:
            statement = text(
                f'SELECT count(*) FROM "{table_name}" '
                "WHERE workspace_id = :workspace_id"
            )
        elif table_name == "catalog_tables":
            statement = text(CATALOG_TABLE_COUNT)
        else:
            statement = text(CATALOG_COLUMN_COUNT)
        return int(
            session.execute(
                statement,
                {"workspace_id": workspace_id},
            ).scalar_one()
        )


def app_count(
    session: Session,
    table_name: str,
) -> int:
    """记录当前工作空间上下文下，运行时角色能看到的行数。"""
    return int(
        session.execute(
            text(f'SELECT count(*) FROM "{table_name}"')
        ).scalar_one()
    )


def main() -> None:
    """连接真实 PostgreSQL，验证 RLS 对缺失和跨租户查询均默认拒绝。"""
    settings = get_settings()
    if settings.app_database_url is None:
        raise RuntimeError(
            "APP_DATABASE_URL is required to verify RLS"
        )

    with Session(app_engine) as session:
        role = session.execute(
            text(
                """
                SELECT rolname, rolsuper, rolbypassrls
                FROM pg_roles
                WHERE rolname = current_user
                """
            )
        ).one()
        assert role.rolname == "insight_agent_app"
        assert role.rolsuper is False
        assert role.rolbypassrls is False

    with Session(query_engine) as session:
        query_role = session.execute(
            text(
                """
                SELECT rolname, rolsuper, rolbypassrls
                FROM pg_roles
                WHERE rolname = current_user
                """
            )
        ).one()
        assert query_role.rolname == "insight_agent_readonly"
        assert query_role.rolsuper is False
        assert query_role.rolbypassrls is False

        orders_without_context = session.execute(
            text("SELECT count(*) FROM orders")
        ).scalar_one()
        assert orders_without_context == 0

        try:
            session.execute(text("SELECT count(*) FROM users"))
        except SQLAlchemyError:
            query_role_cannot_read_identity = True
        else:
            query_role_cannot_read_identity = False
        assert query_role_cannot_read_identity
        session.rollback()

        try:
            session.execute(
                text(
                    "UPDATE orders "
                    "SET status = status "
                    "WHERE false"
                )
            )
        except SQLAlchemyError:
            query_role_cannot_write = True
        else:
            query_role_cannot_write = False
        assert query_role_cannot_write
        session.rollback()

    print("query_role=readonly_business_tables_only")

    with SessionLocal() as admin:
        workspace_ids = list(
            admin.scalars(
                text(
                    """
                    SELECT id
                    FROM workspaces
                    WHERE status = 'active'
                    ORDER BY id
                    LIMIT 2
                    """
                )
            ).all()
        )

    if len(workspace_ids) < 2:
        raise RuntimeError(
            "Two active workspaces are required for RLS verification"
        )

    first_id, second_id = workspace_ids

    # 没有设置上下文时，所有受保护表都必须返回零行。
    with Session(app_engine) as session:
        for table_name in PROTECTED_TABLES:
            actual = app_count(session, table_name)
            assert actual == 0, (
                f"{table_name} leaked {actual} rows without context"
            )

    print("without_context=0")

    for workspace_id in (first_id, second_id):
        with Session(app_engine) as session:
            set_workspace_context(session, workspace_id)

            for table_name in PROTECTED_TABLES:
                expected = admin_count(workspace_id, table_name)
                actual = app_count(session, table_name)
                assert actual == expected, (
                    f"{table_name}: workspace {workspace_id}, "
                    f"expected {expected}, got {actual}"
                )

            other_workspace_id = (
                second_id if workspace_id == first_id else first_id
            )
            for table_name in DIRECT_TABLES:
                leaked = session.execute(
                    text(
                        f'SELECT count(*) FROM "{table_name}" '
                        "WHERE workspace_id = :other_workspace_id"
                    ),
                    {"other_workspace_id": other_workspace_id},
                ).scalar_one()
                assert leaked == 0, (
                    f"{table_name} leaked workspace "
                    f"{other_workspace_id} data"
                )

        print(
            f"workspace_{workspace_id}="
            f"{len(PROTECTED_TABLES)}_tables_isolated"
        )

        with Session(query_engine) as query_session:
            set_workspace_context(query_session, workspace_id)
            query_orders = int(
                query_session.execute(
                    text("SELECT count(*) FROM orders")
                ).scalar_one()
            )
            assert query_orders == admin_count(
                workspace_id,
                "orders",
            )

    print("cross_workspace_rows=0")
    print("rls_verification=passed")


if __name__ == "__main__":
    main()
