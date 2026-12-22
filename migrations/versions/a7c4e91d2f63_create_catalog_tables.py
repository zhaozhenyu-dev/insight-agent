"""create catalog tables

Revision ID: a7c4e91d2f63
Revises: 6b209004b886
Create Date: 2026-12-22 17:25:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a7c4e91d2f63"
down_revision: Union[str, Sequence[str], None] = "6b209004b886"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """创建数据源、表、字段和指标目录。"""
    op.create_table(
        "data_sources",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column(
            "database_schema",
            sa.String(length=64),
            server_default="public",
            nullable=False,
        ),
        sa.Column(
            "readonly_role",
            sa.String(length=128),
            server_default="",
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default="active",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_data_sources_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_data_sources")),
        sa.UniqueConstraint(
            "workspace_id",
            "name",
            name=op.f("uq_data_sources_workspace_id"),
        ),
    )
    op.create_index(
        op.f("ix_data_sources_workspace_id"),
        "data_sources",
        ["workspace_id"],
        unique=False,
    )

    op.create_table(
        "catalog_tables",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("data_source_id", sa.Integer(), nullable=False),
        sa.Column("schema_name", sa.String(length=64), nullable=False),
        sa.Column("table_name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["data_source_id"],
            ["data_sources.id"],
            name=op.f("fk_catalog_tables_data_source_id_data_sources"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_catalog_tables")),
        sa.UniqueConstraint(
            "data_source_id",
            "schema_name",
            "table_name",
            name=op.f("uq_catalog_tables_data_source_id"),
        ),
    )
    op.create_index(
        op.f("ix_catalog_tables_data_source_id"),
        "catalog_tables",
        ["data_source_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_catalog_tables_table_name"),
        "catalog_tables",
        ["table_name"],
        unique=False,
    )

    op.create_table(
        "catalog_columns",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("table_id", sa.Integer(), nullable=False),
        sa.Column("column_name", sa.String(length=128), nullable=False),
        sa.Column("data_type", sa.String(length=128), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "is_sensitive",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "ordinal_position",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["table_id"],
            ["catalog_tables.id"],
            name=op.f("fk_catalog_columns_table_id_catalog_tables"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_catalog_columns")),
        sa.UniqueConstraint(
            "table_id",
            "column_name",
            name=op.f("uq_catalog_columns_table_id"),
        ),
    )
    op.create_index(
        op.f("ix_catalog_columns_table_id"),
        "catalog_columns",
        ["table_id"],
        unique=False,
    )

    op.create_table(
        "metrics",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("aliases", sa.JSON(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("expression", sa.Text(), nullable=False),
        sa.Column("source_tables", sa.JSON(), nullable=False),
        sa.Column("source_columns", sa.JSON(), nullable=False),
        sa.Column("unit", sa.String(length=32), nullable=False),
        sa.Column(
            "version",
            sa.Integer(),
            server_default="1",
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_metrics_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_metrics")),
        sa.UniqueConstraint(
            "workspace_id",
            "code",
            name=op.f("uq_metrics_workspace_id"),
        ),
    )
    op.create_index(
        op.f("ix_metrics_name"),
        "metrics",
        ["name"],
        unique=False,
    )
    op.create_index(
        op.f("ix_metrics_workspace_id"),
        "metrics",
        ["workspace_id"],
        unique=False,
    )


def downgrade() -> None:
    """删除数据目录表。"""
    op.drop_index(op.f("ix_metrics_workspace_id"), table_name="metrics")
    op.drop_index(op.f("ix_metrics_name"), table_name="metrics")
    op.drop_table("metrics")
    op.drop_index(
        op.f("ix_catalog_columns_table_id"),
        table_name="catalog_columns",
    )
    op.drop_table("catalog_columns")
    op.drop_index(
        op.f("ix_catalog_tables_table_name"),
        table_name="catalog_tables",
    )
    op.drop_index(
        op.f("ix_catalog_tables_data_source_id"),
        table_name="catalog_tables",
    )
    op.drop_table("catalog_tables")
    op.drop_index(
        op.f("ix_data_sources_workspace_id"),
        table_name="data_sources",
    )
    op.drop_table("data_sources")
