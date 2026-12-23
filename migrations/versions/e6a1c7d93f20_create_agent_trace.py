"""create agent trace tables

Revision ID: e6a1c7d93f20
Revises: d2f6a9c4e8b1
Create Date: 2026-12-23 10:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "e6a1c7d93f20"
down_revision: Union[str, Sequence[str], None] = "d2f6a9c4e8b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """创建 Agent 运行记录与步骤 Trace。"""
    op.create_table(
        "query_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("trace_id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column(
            "selected_metric_code",
            sa.String(length=64),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("final_sql", sa.Text(), nullable=True),
        sa.Column("stop_reason", sa.String(length=64), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("elapsed_ms", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_query_runs_user_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_query_runs_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_query_runs")),
    )
    op.create_index(
        op.f("ix_query_runs_created_at"),
        "query_runs",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_query_runs_trace_id"),
        "query_runs",
        ["trace_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_query_runs_user_id"),
        "query_runs",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_query_runs_workspace_id"),
        "query_runs",
        ["workspace_id"],
        unique=False,
    )

    op.create_table(
        "agent_steps",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("step_no", sa.Integer(), nullable=False),
        sa.Column("node_name", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("elapsed_ms", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["query_runs.id"],
            name=op.f("fk_agent_steps_run_id_query_runs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_agent_steps_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_steps")),
        sa.UniqueConstraint(
            "run_id",
            "step_no",
            name=op.f("uq_agent_steps_run_id"),
        ),
    )
    op.create_index(
        op.f("ix_agent_steps_run_id"),
        "agent_steps",
        ["run_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_agent_steps_workspace_id"),
        "agent_steps",
        ["workspace_id"],
        unique=False,
    )

    for table_name in ("query_runs", "agent_steps"):
        op.execute(
            f'ALTER TABLE "{table_name}" ENABLE ROW LEVEL SECURITY'
        )
        op.execute(
            f'DROP POLICY IF EXISTS tenant_isolation ON "{table_name}"'
        )
        op.execute(
            f"""
            CREATE POLICY tenant_isolation
            ON "{table_name}"
            USING (
                workspace_id = NULLIF(
                    current_setting(
                        'app.current_workspace_id',
                        true
                    ),
                    ''
                )::integer
            )
            WITH CHECK (
                workspace_id = NULLIF(
                    current_setting(
                        'app.current_workspace_id',
                        true
                    ),
                    ''
                )::integer
            )
            """
        )


def downgrade() -> None:
    """删除 Agent Trace 表。"""
    for table_name in ("agent_steps", "query_runs"):
        op.execute(
            f'DROP POLICY IF EXISTS tenant_isolation ON "{table_name}"'
        )
        op.execute(
            f'ALTER TABLE "{table_name}" DISABLE ROW LEVEL SECURITY'
        )

    op.drop_index(
        op.f("ix_agent_steps_workspace_id"),
        table_name="agent_steps",
    )
    op.drop_index(
        op.f("ix_agent_steps_run_id"),
        table_name="agent_steps",
    )
    op.drop_table("agent_steps")
    op.drop_index(
        op.f("ix_query_runs_workspace_id"),
        table_name="query_runs",
    )
    op.drop_index(
        op.f("ix_query_runs_user_id"),
        table_name="query_runs",
    )
    op.drop_index(
        op.f("ix_query_runs_trace_id"),
        table_name="query_runs",
    )
    op.drop_index(
        op.f("ix_query_runs_created_at"),
        table_name="query_runs",
    )
    op.drop_table("query_runs")
