from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import text


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.session import admin_engine  # noqa: E402


APP_ROLE = "insight_agent_app"
READONLY_ROLE = "insight_agent_readonly"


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
                        ELSE
                            ALTER ROLE {role_name}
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
    print("rls_bypass=false")
    print("privileges=least_privilege")


if __name__ == "__main__":
    main()
