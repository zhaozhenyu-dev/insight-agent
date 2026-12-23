from __future__ import annotations

import sys
import os
from pathlib import Path

from psycopg import sql
from sqlalchemy import text


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.session import admin_engine  # noqa: E402


APP_ROLE = "insight_agent_app"
READONLY_ROLE = "insight_agent_readonly"


def apply_role_password(
    connection,
    role_name: str,
    password: str | None,
) -> bool:
    """在容器环境中设置普通角色密码；本地 trust 环境可不设置。"""
    if not password:
        return False
    raw_connection = connection.connection.driver_connection
    password_literal = sql.Literal(password).as_string(
        raw_connection
    )
    connection.exec_driver_sql(
        f"ALTER ROLE {role_name} PASSWORD {password_literal}"
    )
    return True


def main() -> None:
    """创建应用与只读查询角色，并分别授予最小权限。"""
    with admin_engine.begin() as connection:
        for role_name in (APP_ROLE, READONLY_ROLE):
            connection.execute(
                text(
                    f"""
                    DO $$
                    BEGIN
                        IF NOT EXISTS (
                            SELECT 1
                            FROM pg_roles
                            WHERE rolname = '{role_name}'
                        ) THEN
                            CREATE ROLE {role_name}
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
            )
            connection.execute(
                text(
                    f"""
                    DO $$
                    BEGIN
                        EXECUTE format(
                            'GRANT CONNECT ON DATABASE %I TO {role_name}',
                            current_database()
                        );
                    END
                    $$;
                    """
                )
            )
            connection.execute(
                text(
                    "GRANT USAGE ON SCHEMA public "
                    f"TO {role_name}"
                )
            )

        unsafe_role = connection.execute(
            text(
                """
                SELECT rolname
                FROM pg_roles
                WHERE rolname IN (:app_role, :readonly_role)
                  AND (
                    rolsuper
                    OR rolcreatedb
                    OR rolcreaterole
                    OR rolreplication
                    OR rolbypassrls
                  )
                LIMIT 1
                """
            ),
            {
                "app_role": APP_ROLE,
                "readonly_role": READONLY_ROLE,
            },
        ).scalar_one_or_none()
        if unsafe_role is not None:
            raise RuntimeError(
                f"runtime role {unsafe_role} has unsafe PostgreSQL attributes"
            )

        app_password_set = apply_role_password(
            connection,
            APP_ROLE,
            os.getenv("APP_DATABASE_PASSWORD"),
        )
        query_password_set = apply_role_password(
            connection,
            READONLY_ROLE,
            os.getenv("QUERY_DATABASE_PASSWORD"),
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
        connection.execute(
            text(
                "GRANT SELECT, INSERT "
                "ON audit_logs TO insight_agent_app"
            )
        )
        connection.execute(
            text(
                "GRANT SELECT, INSERT "
                "ON query_runs, agent_steps TO insight_agent_app"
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

        # 查询账号只能读取业务表，不能读取身份、目录或审计表。
        connection.execute(
            text(
                "GRANT SELECT ON "
                "regions, customers, orders, order_items, refunds "
                f"TO {READONLY_ROLE}"
            )
        )

    print(f"app_role={APP_ROLE}")
    print(f"readonly_role={READONLY_ROLE}")
    print(f"app_password_set={str(app_password_set).lower()}")
    print(
        "query_password_set="
        f"{str(query_password_set).lower()}"
    )
    print("rls_bypass=false")
    print("privileges=least_privilege")


if __name__ == "__main__":
    main()
