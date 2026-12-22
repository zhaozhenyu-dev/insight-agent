from __future__ import annotations

from pydantic import BaseModel, Field


class SqlValidationRequest(BaseModel):
    """待校验的 SQL 文本。"""

    sql: str = Field(max_length=20_000)


class SqlValidationResponse(BaseModel):
    """SQL 安全校验结果。"""

    allowed: bool
    normalized_sql: str | None
    reason: str | None
    referenced_tables: list[str]
    referenced_columns: list[str]
    limit: int | None


class SqlExecutionRequest(SqlValidationRequest):
    """待执行的 SQL 请求，需先经过安全校验。"""


class SqlExecutionResponse(BaseModel):
    """SQL 拒绝、执行失败或成功后的结构化结果。"""

    success: bool
    status: str
    columns: list[str]
    rows: list[dict]
    row_count: int
    elapsed_ms: int
    error_code: str | None
    message: str | None
    audit_id: int
