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
