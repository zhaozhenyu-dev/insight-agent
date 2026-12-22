from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    WorkspaceAccess,
    require_workspace_permission,
)
from app.core.rbac import Permission
from app.db.session import get_db
from app.schemas.catalog import (
    CatalogColumnResponse,
    CatalogSearchResponse,
    CatalogTableResponse,
    MetricResponse,
)
from app.services.catalog_search_service import (
    search_workspace_catalog,
)


router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/catalog",
    tags=["catalog"],
)

require_read_workspace = require_workspace_permission(
    Permission.WORKSPACE_READ
)


@router.get(
    "/search",
    response_model=CatalogSearchResponse,
)
def search_catalog(
    q: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=5, ge=1, le=20),
    access: WorkspaceAccess = Depends(require_read_workspace),
    db: Session = Depends(get_db),
) -> CatalogSearchResponse:
    """按问题检索当前工作空间中的指标、表和字段。"""
    if not q.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Search query cannot be blank",
        )

    metrics, tables = search_workspace_catalog(
        db,
        access.workspace.id,
        q,
        limit,
    )

    return CatalogSearchResponse(
        query=q,
        metrics=[
            MetricResponse(
                code=metric.code,
                name=metric.name,
                aliases=metric.aliases,
                description=metric.description,
                expression=metric.expression,
                source_tables=metric.source_tables,
                source_columns=metric.source_columns,
                unit=metric.unit,
                version=metric.version,
            )
            for metric in metrics
        ],
        tables=[
            CatalogTableResponse(
                id=table.id,
                data_source_name=table.data_source.name,
                schema_name=table.schema_name,
                table_name=table.table_name,
                description=table.description,
                columns=[
                    CatalogColumnResponse(
                        column_name=column.column_name,
                        data_type=column.data_type,
                        description=column.description,
                        is_sensitive=column.is_sensitive,
                    )
                    for column in table.columns
                    if column.is_active
                ],
            )
            for table in tables
        ],
    )
