from __future__ import annotations

from pydantic import BaseModel


class CatalogColumnResponse(BaseModel):
    """检索结果中的字段说明。"""

    column_name: str
    data_type: str
    description: str
    is_sensitive: bool


class CatalogTableResponse(BaseModel):
    """检索结果中的表说明及字段列表。"""

    id: int
    data_source_name: str
    schema_name: str
    table_name: str
    description: str
    columns: list[CatalogColumnResponse]


class MetricResponse(BaseModel):
    """检索结果中的指标口径。"""

    code: str
    name: str
    aliases: list[str]
    description: str
    expression: str
    source_tables: list[str]
    source_columns: list[str]
    unit: str
    version: int


class CatalogSearchResponse(BaseModel):
    """数据目录检索结果。"""

    query: str
    metrics: list[MetricResponse]
    tables: list[CatalogTableResponse]
