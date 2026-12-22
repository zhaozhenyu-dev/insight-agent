from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.catalog import (
    CatalogColumn,
    CatalogTable,
    DataSource,
    Metric,
)


def upsert(
    session: Session,
    model: type[Any],
    lookup: dict[str, Any],
    values: dict[str, Any],
) -> Any:
    """按唯一键新增或更新一条目录记录。"""
    instance = session.scalar(select(model).filter_by(**lookup))

    if instance is None:
        instance = model(**lookup, **values)
        session.add(instance)
    else:
        for key, value in values.items():
            setattr(instance, key, value)

    session.flush()
    return instance


def seed_workspace_catalog(
    session: Session,
    workspace_id: int,
    business_catalog: dict[str, Any],
    metrics: list[dict[str, Any]],
) -> None:
    """为一个工作空间幂等写入表、字段和指标目录。"""
    source_data = business_catalog["data_source"]
    data_source = upsert(
        session,
        DataSource,
        {
            "workspace_id": workspace_id,
            "name": source_data["name"],
        },
        {
            "database_schema": source_data["database_schema"],
            "readonly_role": source_data["readonly_role"],
            "status": "active",
        },
    )

    for table_data in business_catalog["tables"]:
        table = upsert(
            session,
            CatalogTable,
            {
                "data_source_id": data_source.id,
                "schema_name": table_data["schema_name"],
                "table_name": table_data["table_name"],
            },
            {
                "description": table_data["description"],
                "is_active": True,
            },
        )

        for position, column_data in enumerate(
            table_data["columns"],
            start=1,
        ):
            upsert(
                session,
                CatalogColumn,
                {
                    "table_id": table.id,
                    "column_name": column_data["column_name"],
                },
                {
                    "data_type": column_data["data_type"],
                    "description": column_data["description"],
                    "is_sensitive": column_data["is_sensitive"],
                    "is_active": True,
                    "ordinal_position": position,
                },
            )

    for metric_data in metrics:
        upsert(
            session,
            Metric,
            {
                "workspace_id": workspace_id,
                "code": metric_data["id"],
            },
            {
                "name": metric_data["name"],
                "aliases": metric_data["aliases"],
                "description": metric_data["description"],
                "expression": metric_data["expression"],
                "source_tables": metric_data["source_tables"],
                "source_columns": metric_data["source_columns"],
                "unit": metric_data["unit"],
                "version": 1,
                "is_active": metric_data["is_active"],
            },
        )
