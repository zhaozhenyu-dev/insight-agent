"""enable row level security

Revision ID: b8e4d6f1a2c9
Revises: a7c4e91d2f63
Create Date: 2026-12-22 17:45:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "b8e4d6f1a2c9"
down_revision: Union[str, Sequence[str], None] = "a7c4e91d2f63"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


WORKSPACE_ID_TABLES = (
    "regions",
    "customers",
    "orders",
    "order_items",
    "refunds",
    "data_sources",
    "metrics",
)

WORKSPACE_POLICY = """
workspace_id = NULLIF(
    current_setting('app.current_workspace_id', true),
    ''
)::integer
"""


def upgrade() -> None:
    """让 PostgreSQL 自动按当前工作空间过滤租户数据。"""
    for table_name in WORKSPACE_ID_TABLES:
        op.execute(f'ALTER TABLE "{table_name}" ENABLE ROW LEVEL SECURITY')
        op.execute(
            f'DROP POLICY IF EXISTS tenant_isolation ON "{table_name}"'
        )
        op.execute(
            f"""
            CREATE POLICY tenant_isolation
            ON "{table_name}"
            USING ({WORKSPACE_POLICY})
            WITH CHECK ({WORKSPACE_POLICY})
            """
        )

    op.execute(
        "ALTER TABLE catalog_tables ENABLE ROW LEVEL SECURITY"
    )
    op.execute(
        "DROP POLICY IF EXISTS tenant_isolation ON catalog_tables"
    )
    op.execute(
        """
        CREATE POLICY tenant_isolation
        ON catalog_tables
        USING (
            EXISTS (
                SELECT 1
                FROM data_sources AS source
                WHERE source.id = catalog_tables.data_source_id
                  AND source.workspace_id = NULLIF(
                      current_setting(
                          'app.current_workspace_id',
                          true
                      ),
                      ''
                  )::integer
            )
        )
        WITH CHECK (
            EXISTS (
                SELECT 1
                FROM data_sources AS source
                WHERE source.id = catalog_tables.data_source_id
                  AND source.workspace_id = NULLIF(
                      current_setting(
                          'app.current_workspace_id',
                          true
                      ),
                      ''
                  )::integer
            )
        )
        """
    )

    op.execute(
        "ALTER TABLE catalog_columns ENABLE ROW LEVEL SECURITY"
    )
    op.execute(
        "DROP POLICY IF EXISTS tenant_isolation ON catalog_columns"
    )
    op.execute(
        """
        CREATE POLICY tenant_isolation
        ON catalog_columns
        USING (
            EXISTS (
                SELECT 1
                FROM catalog_tables AS catalog_table
                JOIN data_sources AS source
                  ON source.id = catalog_table.data_source_id
                WHERE catalog_table.id = catalog_columns.table_id
                  AND source.workspace_id = NULLIF(
                      current_setting(
                          'app.current_workspace_id',
                          true
                      ),
                      ''
                  )::integer
            )
        )
        WITH CHECK (
            EXISTS (
                SELECT 1
                FROM catalog_tables AS catalog_table
                JOIN data_sources AS source
                  ON source.id = catalog_table.data_source_id
                WHERE catalog_table.id = catalog_columns.table_id
                  AND source.workspace_id = NULLIF(
                      current_setting(
                          'app.current_workspace_id',
                          true
                      ),
                      ''
                  )::integer
            )
        )
        """
    )


def downgrade() -> None:
    """移除租户隔离策略。"""
    for table_name in (
        "catalog_columns",
        "catalog_tables",
        *WORKSPACE_ID_TABLES,
    ):
        op.execute(
            f'DROP POLICY IF EXISTS tenant_isolation ON "{table_name}"'
        )
        op.execute(
            f'ALTER TABLE "{table_name}" DISABLE ROW LEVEL SECURITY'
        )
