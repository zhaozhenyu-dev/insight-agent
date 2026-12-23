from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import (
    WorkspaceAccess,
    require_workspace_permission,
)
from app.core.rbac import Permission
from app.db.session import get_db, get_query_db
from app.schemas.agent import AgentRunRequest, AgentRunResponse
from app.services.agent_model import (
    AgentModel,
    LLMConfigurationError,
    create_configured_agent_model,
)
from app.services.agent_service import run_agent


router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/agent",
    tags=["agent"],
)

require_run_analysis = require_workspace_permission(
    Permission.ANALYSIS_RUN
)


def get_agent_model() -> AgentModel:
    """创建生产模型；未配置 Key 时返回清晰的服务不可用错误。"""
    try:
        return create_configured_agent_model()
    except LLMConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM_API_KEY is not configured",
        ) from exc


@router.post(
    "/run",
    response_model=AgentRunResponse,
)
def run(
    payload: AgentRunRequest,
    access: WorkspaceAccess = Depends(require_run_analysis),
    db: Session = Depends(get_db),
    query_db: Session = Depends(get_query_db),
    model: AgentModel = Depends(get_agent_model),
) -> AgentRunResponse:
    """运行受控 Agent，返回回答、SQL、数据和执行 Trace。"""
    result = run_agent(
        model=model,
        app_session=db,
        query_session=query_db,
        workspace_id=access.workspace.id,
        user_id=access.membership.user_id,
        question=payload.question,
        selected_metric_code=payload.selected_metric_code,
        thread_id=payload.thread_id,
    )
    return AgentRunResponse(**result)
