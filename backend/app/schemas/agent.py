from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator


class AgentRunRequest(BaseModel):
    """运行一次受控 Agent 问答的请求。"""

    question: str = Field(min_length=1, max_length=2_000)
    selected_metric_code: str | None = Field(
        default=None,
        max_length=64,
    )

    @field_validator("question")
    @classmethod
    def normalize_question(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Question cannot be blank")
        return normalized


class ClarificationOption(BaseModel):
    """等待用户确认的候选指标口径。"""

    code: str
    name: str
    description: str


class AgentRunResponse(BaseModel):
    """Agent 完成、澄清、无结果或失败后的响应。"""

    run_id: int
    trace_id: str
    status: str
    answer: str | None
    sql: str | None
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    steps: list[dict[str, Any]]
    step_count: int
    agent_step_count: int
    clarification_question: str | None
    clarification_options: list[ClarificationOption]
    stop_reason: str | None
    error_code: str | None
    message: str | None
    elapsed_ms: int
