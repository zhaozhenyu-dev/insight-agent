"""add thread id to query runs

Revision ID: f1a2b3c4d5e6
Revises: e6a1c7d93f20
Create Date: 2026-12-23 15:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "e6a1c7d93f20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """为运行记录增加会话编号，并回填历史数据。"""
    op.add_column(
        "query_runs",
        sa.Column(
            "thread_id",
            sa.String(length=36),
            nullable=True,
        ),
    )
    op.execute(
        "UPDATE query_runs "
        "SET thread_id = trace_id "
        "WHERE thread_id IS NULL"
    )
    op.alter_column(
        "query_runs",
        "thread_id",
        existing_type=sa.String(length=36),
        nullable=False,
    )
    op.create_index(
        op.f("ix_query_runs_thread_id"),
        "query_runs",
        ["thread_id"],
        unique=False,
    )


def downgrade() -> None:
    """删除会话编号。"""
    op.drop_index(
        op.f("ix_query_runs_thread_id"),
        table_name="query_runs",
    )
    op.drop_column("query_runs", "thread_id")
