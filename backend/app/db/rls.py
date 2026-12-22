from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session


def set_workspace_context(
    session: Session,
    workspace_id: int,
) -> None:
    """在当前数据库事务中设置 RLS 使用的工作空间编号。"""
    if workspace_id <= 0:
        raise ValueError("Workspace id must be positive")

    bind = session.get_bind()
    if bind.dialect.name != "postgresql":
        # 自动化接口测试使用内存 SQLite；RLS 由独立 PostgreSQL 验证脚本检查。
        return

    session.execute(
        text(
            "SELECT set_config("
            "'app.current_workspace_id', "
            ":workspace_id, "
            "true"
            ")"
        ),
        {"workspace_id": str(workspace_id)},
    )
