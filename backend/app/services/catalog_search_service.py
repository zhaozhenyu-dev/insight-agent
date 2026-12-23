from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.catalog import CatalogTable, DataSource, Metric


QUERY_FILLERS = (
    "相关表有哪些",
    "用什么算",
    "有哪些",
    "有什么",
    "是什么",
    "怎么算",
    "怎么用",
    "哪个",
    "哪些",
    "怎么",
    "什么",
    "如何",
    "请问",
    "帮我",
    "查询",
    "查找",
    "告诉",
    "一下",
    "相关",
    "表格",
    "表",
    "吗",
    "呢",
)


def normalize_text(value: str) -> str:
    """只保留中文、英文字母和数字，并统一为小写。"""
    return "".join(
        character.lower()
        for character in value
        if character.isalnum()
    )


def compact_query(query: str) -> str:
    """去掉常见提问词，保留真正要检索的业务词。"""
    compact = normalize_text(query)
    for filler in QUERY_FILLERS:
        compact = compact.replace(filler, "")
    return compact or normalize_text(query)


def character_ngrams(value: str, minimum: int = 2, maximum: int = 4) -> set[str]:
    """生成 2 至 4 字片段，用于不依赖分词器的中文模糊匹配。"""
    grams: set[str] = set()
    for size in range(minimum, maximum + 1):
        if len(value) < size:
            continue
        grams.update(
            value[index:index + size]
            for index in range(len(value) - size + 1)
        )
    return grams


def score_candidate(
    raw_query: str,
    compacted_query: str,
    query_ngrams: set[str],
    strong_terms: list[str],
    descriptive_texts: list[str],
) -> int:
    """给指标或表打分：精确名称优先，再计算描述片段重合度。"""
    score = 0
    raw = normalize_text(raw_query)

    for term in strong_terms:
        normalized_term = normalize_text(term)
        if not normalized_term:
            continue
        if normalized_term in {raw, compacted_query}:
            score += 300
        elif normalized_term in raw:
            score += 180 + min(len(normalized_term), 10) * 4
        elif raw and raw in normalized_term:
            score += 90

    description = normalize_text(" ".join(descriptive_texts))
    if compacted_query and compacted_query in description:
        score += 120

    matching_ngrams = (
        query_ngrams & character_ngrams(description)
    )
    score += sum(
        len(ngram) * len(ngram)
        for ngram in matching_ngrams
    )
    return score


def search_workspace_catalog(
    session: Session,
    workspace_id: int,
    query: str,
    limit: int = 5,
) -> tuple[list[Metric], list[CatalogTable]]:
    """只在指定工作空间的启用目录中检索指标、表和字段。"""
    raw_query = query.strip()
    compacted = compact_query(raw_query)
    query_ngrams = character_ngrams(compacted)

    metrics = list(
        session.scalars(
            select(Metric).where(
                Metric.workspace_id == workspace_id,
                Metric.is_active.is_(True),
            )
        ).all()
    )
    scored_metrics: list[tuple[int, Metric]] = []
    for metric in metrics:
        score = score_candidate(
            raw_query,
            compacted,
            query_ngrams,
            [
                metric.code,
                metric.name,
                *metric.aliases,
            ],
            [
                metric.description,
                metric.expression,
                *metric.source_tables,
                *metric.source_columns,
            ],
        )
        if score >= 10:
            scored_metrics.append((score, metric))

    scored_metrics.sort(
        key=lambda item: (-item[0], item[1].code)
    )
    matched_metrics = [
        metric
        for _, metric in scored_metrics[:limit]
    ]
    metric_table_names = {
        table_name
        for metric in matched_metrics
        for table_name in metric.source_tables
    }

    tables = list(
        session.scalars(
            select(CatalogTable)
            .join(CatalogTable.data_source)
            .options(
                joinedload(CatalogTable.data_source),
                selectinload(CatalogTable.columns),
            )
            .where(
                DataSource.workspace_id == workspace_id,
                DataSource.status == "active",
                CatalogTable.is_active.is_(True),
            )
        ).unique().all()
    )

    scored_tables: list[tuple[int, CatalogTable]] = []
    for table in tables:
        active_columns = [
            column
            for column in table.columns
            if column.is_active
        ]
        score = score_candidate(
            raw_query,
            compacted,
            query_ngrams,
            [
                table.table_name,
                f"{table.schema_name}.{table.table_name}",
            ],
            [
                table.description,
                *[
                    f"{column.column_name} {column.description}"
                    for column in active_columns
                ],
            ],
        )
        if table.table_name in metric_table_names:
            score += 120
        # 表维度的描述片段更短，两个 2 字词命中应足以进入候选。
        if score >= 8:
            scored_tables.append((score, table))

    scored_tables.sort(
        key=lambda item: (-item[0], item[1].table_name)
    )
    matched_tables = [
        table
        for _, table in scored_tables[:limit]
    ]
    return matched_metrics, matched_tables
