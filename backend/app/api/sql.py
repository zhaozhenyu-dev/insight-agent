from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import (
    WorkspaceAccess,
    require_workspace_permission,
)
from app.core.rbac import Permission
from app.db.session import get_db
from app.schemas.sql import (
    SqlValidationRequest,
    SqlValidationResponse,
)
from app.services.sql_guard_service import (
    load_allowed_tables,
    validate_sql,
)


router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/sql",
    tags=["sql"],
)

require_run_analysis = require_workspace_permission(
    Permission.ANALYSIS_RUN
)


@router.post(
    "/validate",
    response_model=SqlValidationResponse,
)
def validate(
    payload: SqlValidationRequest,
    access: WorkspaceAccess = Depends(require_run_analysis),
    db: Session = Depends(get_db),
) -> SqlValidationResponse:
    """校验 SQL 是否只读且符合当前工作空间目录，不执行 SQL。"""
    allowed_tables = load_allowed_tables(db, access.workspace.id)
    result = validate_sql(payload.sql, allowed_tables)

    return SqlValidationResponse(
        allowed=result.allowed,
        normalized_sql=result.normalized_sql,
        reason=result.reason,
        referenced_tables=result.referenced_tables,
        referenced_columns=result.referenced_columns,
        limit=result.limit,
    )
