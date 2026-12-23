"""add token usage to query runs

Revision ID: a9f3c2e1b4d7
Revises: f1a2b3c4d5e6
Create Date: 2026-12-23 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a9f3c2e1b4d7"
down_revision: Union[str, Sequence[str], None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """记录每次 Agent 运行的输入和输出 Token 数量。"""
    op.add_column(
        "query_runs",
        sa.Column(
            "input_tokens",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "query_runs",
        sa.Column(
            "output_tokens",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )


def downgrade() -> None:
    """删除 Token 统计字段。"""
    op.drop_column("query_runs", "output_tokens")
    op.drop_column("query_runs", "input_tokens")
