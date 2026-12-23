from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class RunStepResponse(BaseModel):
    """一次 Agent 步骤 Trace。"""

    step_no: int
    node_name: str
    status: str
    summary: str
    details: dict[str, Any]
    elapsed_ms: int
    created_at: datetime


class RunTraceResponse(BaseModel):
    """完整 Agent 运行记录。"""

    run_id: int
    trace_id: str
    thread_id: str
    workspace_id: int
    question: str
    selected_metric_code: str | None
    status: str
    answer: str | None
    final_sql: str | None
    stop_reason: str | None
    error_code: str | None
    input_tokens: int
    output_tokens: int
    elapsed_ms: int
    created_at: datetime
    steps: list[RunStepResponse]


class RunHistoryItem(BaseModel):
    """历史运行列表中的摘要项。"""

    run_id: int
    trace_id: str
    thread_id: str
    workspace_id: int
    question: str
    selected_metric_code: str | None
    status: str
    answer: str | None
    stop_reason: str | None
    error_code: str | None
    input_tokens: int
    output_tokens: int
    elapsed_ms: int
    created_at: datetime
