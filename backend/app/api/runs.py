from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.db.rls import set_workspace_context
from app.db.session import get_db
from app.models.identity import Membership, User
from app.models.run import QueryRun
from app.schemas.run import (
    RunHistoryItem,
    RunStepResponse,
    RunTraceResponse,
)


router = APIRouter(prefix="/api/runs", tags=["runs"])


@router.get(
    "",
    response_model=list[RunHistoryItem],
)
def list_runs(
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RunHistoryItem]:
    """只返回当前用户最近的历史运行。"""
    workspace_ids = list(
        db.scalars(
            select(Membership.workspace_id)
            .where(Membership.user_id == current_user.id)
            .order_by(Membership.workspace_id)
        ).all()
    )

    runs: list[QueryRun] = []
    for workspace_id in workspace_ids:
        set_workspace_context(db, workspace_id)
        workspace_runs = list(
            db.scalars(
                select(QueryRun)
                .where(
                    QueryRun.user_id == current_user.id,
                    QueryRun.workspace_id == workspace_id,
                )
                .order_by(
                    QueryRun.created_at.desc(),
                    QueryRun.id.desc(),
                )
                .limit(limit)
            ).all()
        )
        runs.extend(workspace_runs)

    runs.sort(
        key=lambda run: (run.created_at, run.id),
        reverse=True,
    )
    return [
        RunHistoryItem(
            run_id=run.id,
            trace_id=run.trace_id,
            thread_id=run.thread_id,
            workspace_id=run.workspace_id,
            question=run.question,
            selected_metric_code=run.selected_metric_code,
            status=run.status,
            answer=run.answer,
            stop_reason=run.stop_reason,
            error_code=run.error_code,
            input_tokens=run.input_tokens,
            output_tokens=run.output_tokens,
            elapsed_ms=run.elapsed_ms,
            created_at=run.created_at,
        )
        for run in runs[:limit]
    ]


@router.get(
    "/{trace_id}",
    response_model=RunTraceResponse,
)
def read_run(
    trace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RunTraceResponse:
    """只允许用户读取自己发起的运行 Trace。"""
    try:
        canonical_trace_id = str(UUID(trace_id))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found",
        ) from exc

    workspace_ids = list(
        db.scalars(
            select(Membership.workspace_id)
            .where(Membership.user_id == current_user.id)
            .order_by(Membership.workspace_id)
        ).all()
    )

    run: QueryRun | None = None
    for workspace_id in workspace_ids:
        set_workspace_context(db, workspace_id)
        run = db.scalar(
            select(QueryRun)
            .options(selectinload(QueryRun.steps))
            .where(
                QueryRun.trace_id == canonical_trace_id,
                QueryRun.user_id == current_user.id,
                QueryRun.workspace_id == workspace_id,
            )
        )
        if run is not None:
            break

    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found",
        )

    return RunTraceResponse(
        run_id=run.id,
        trace_id=run.trace_id,
        thread_id=run.thread_id,
        workspace_id=run.workspace_id,
        question=run.question,
        selected_metric_code=run.selected_metric_code,
        status=run.status,
        answer=run.answer,
        final_sql=run.final_sql,
        stop_reason=run.stop_reason,
        error_code=run.error_code,
        input_tokens=run.input_tokens,
        output_tokens=run.output_tokens,
        elapsed_ms=run.elapsed_ms,
        created_at=run.created_at,
        steps=[
            RunStepResponse(
                step_no=step.step_no,
                node_name=step.node_name,
                status=step.status,
                summary=step.summary,
                details=step.details,
                elapsed_ms=step.elapsed_ms,
                created_at=step.created_at,
            )
            for step in run.steps
        ],
    )
