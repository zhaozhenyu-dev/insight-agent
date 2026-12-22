from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import text


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.session import admin_engine  # noqa: E402


APP_ROLE = "insight_agent_app"


def main() -> None:
    """创建无权绕过 RLS 的运行时角色，并授予最小权限。"""
    ensure_role_sql = text(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1
                FROM pg_roles
                WHERE rolname = 'insight_agent_app'
            ) THEN
                CREATE ROLE insight_agent_app
                LOGIN
                NOSUPERUSER
                NOCREATEDB
                NOCREATEROLE
                NOREPLICATION
                NOBYPASSRLS;
            ELSE
                ALTER ROLE insight_agent_app
                LOGIN
                NOSUPERUSER
                NOCREATEDB
                NOCREATEROLE
                NOREPLICATION
                NOBYPASSRLS;
            END IF;
        END
        $$;
        """
    )
    grant_connect_sql = text(
        """
        DO $$
        BEGIN
            EXECUTE format(
                'GRANT CONNECT ON DATABASE %I TO insight_agent_app',
                current_database()
            );
        END
        $$;
        """
    )

    with admin_engine.begin() as connection:
        connection.execute(ensure_role_sql)
        connection.execute(grant_connect_sql)
        connection.execute(
            text(
                "GRANT USAGE ON SCHEMA public "
                "TO insight_agent_app"
            )
        )

        # 身份与成员管理需要写入。
        connection.execute(
            text(
                "GRANT SELECT, INSERT, UPDATE "
                "ON users, workspaces TO insight_agent_app"
            )
        )
        connection.execute(
            text(
                "GRANT SELECT, INSERT, UPDATE, DELETE "
                "ON memberships TO insight_agent_app"
            )
        )

        # 业务数据和目录由管理员脚本写入，API 运行时只读。
        connection.execute(
            text(
                "GRANT SELECT ON "
                "regions, customers, orders, order_items, refunds, "
                "data_sources, catalog_tables, catalog_columns, metrics "
                "TO insight_agent_app"
            )
        )
        connection.execute(
            text(
                "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public "
                "TO insight_agent_app"
            )
        )

    print(f"role={APP_ROLE}")
    print("rls_bypass=false")
    print("privileges=least_privilege")


if __name__ == "__main__":
    main()
