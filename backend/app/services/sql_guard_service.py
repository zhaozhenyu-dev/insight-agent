from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.scope import Scope, traverse_scope

from app.models.catalog import CatalogTable, DataSource


MAX_RESULT_ROWS = 100

SYSTEM_SCHEMAS = frozenset(
    {
        "information_schema",
        "pg_catalog",
        "pg_toast",
        "pg_temp",
    }
)

ALLOWED_FUNCTIONS = frozenset(
    {
        "ABS",
        "AVG",
        "CEIL",
        "CEILING",
        "CAST",
        "COALESCE",
        "CONCAT",
        "COUNT",
        "CURRENT_DATE",
        "CURRENT_TIMESTAMP",
        "DATE_TRUNC",
        "DENSE_RANK",
        "EXTRACT",
        "FLOOR",
        "GREATEST",
        "LAG",
        "LEAD",
        "LEAST",
        "LENGTH",
        "LOWER",
        "MAX",
        "MIN",
        "NULLIF",
        "RANK",
        "ROUND",
        "ROW_NUMBER",
        "SUM",
        "TIMESTAMP_TRUNC",
        "UPPER",
    }
)

DANGEROUS_FUNCTIONS = frozenset(
    {
        "CURRENT_SETTING",
        "DBLINK",
        "LO_EXPORT",
        "LO_IMPORT",
        "PG_LS_DIR",
        "PG_READ_BINARY_FILE",
        "PG_READ_FILE",
        "PG_SLEEP",
        "PG_SLEEP_FOR",
        "PG_STAT_FILE",
        "SET_CONFIG",
    }
)

FORBIDDEN_CLAUSE_TYPES = tuple(
    expression_type
    for name in (
        "Alter",
        "Command",
        "Commit",
        "Copy",
        "Create",
        "Delete",
        "Drop",
        "Grant",
        "Insert",
        "Merge",
        "Revoke",
        "Rollback",
        "Set",
        "Transaction",
        "TruncateTable",
        "Update",
        "Use",
    )
    if (expression_type := getattr(exp, name, None)) is not None
)


@dataclass(frozen=True)
class AllowedTable:
    """当前 Workspace 允许查询的一张表和字段敏感性。"""

    schema_name: str
    table_name: str
    columns: dict[str, bool]


@dataclass(frozen=True)
class SqlValidationResult:
    """安全校验器返回的结构化结果。"""

    allowed: bool
    normalized_sql: str | None
    reason: str | None
    referenced_tables: list[str]
    referenced_columns: list[str]
    limit: int | None


def load_allowed_tables(
    session: Session,
    workspace_id: int,
) -> dict[tuple[str, str], AllowedTable]:
    """从当前 Workspace 的启用目录构建 SQL 白名单。"""
    statement = (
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
    )
    tables = session.scalars(statement).unique().all()

    allowed: dict[tuple[str, str], AllowedTable] = {}
    for table in tables:
        columns = {
            column.column_name.lower(): column.is_sensitive
            for column in table.columns
            if column.is_active
        }
        key = (table.schema_name.lower(), table.table_name.lower())
        allowed[key] = AllowedTable(
            schema_name=table.schema_name.lower(),
            table_name=table.table_name.lower(),
            columns=columns,
        )
    return allowed


def _rejected(reason: str) -> SqlValidationResult:
    """创建统一格式的拒绝结果。"""
    return SqlValidationResult(
        allowed=False,
        normalized_sql=None,
        reason=reason,
        referenced_tables=[],
        referenced_columns=[],
        limit=None,
    )


def _function_name(function: exp.Func) -> str:
    """提取普通函数或 PostgreSQL 匿名函数的名称。"""
    if isinstance(function, exp.Anonymous):
        return function.name.upper()
    return function.sql_name().upper()


def _source_name(
    table: exp.Table,
) -> tuple[str, str] | None:
    """返回规范化后的 (schema, table)，非法限定名返回空。"""
    table_name = table.name.lower()
    if not table_name or table.catalog:
        return None

    schema_name = (table.db or "public").lower()
    if schema_name in SYSTEM_SCHEMAS or schema_name.startswith("pg_"):
        return None
    return schema_name, table_name


def _scope_output_names(scope: Scope) -> set[str] | None:
    """返回 CTE 或派生表的输出列；遇到通配符时返回 unknown。"""
    names: set[str] = set()
    for projection in scope.expression.selects:
        if isinstance(projection, exp.Star):
            return None
        if (
            isinstance(projection, exp.Column)
            and isinstance(projection.this, exp.Star)
        ):
            return None
        if projection.alias_or_name:
            names.add(projection.alias_or_name.lower())
    return names


def _literal_limit(limit_node: exp.Limit) -> int | None:
    """只接受非负整数字面量 LIMIT。"""
    expression = limit_node.expression
    if not isinstance(expression, exp.Literal):
        return None
    if expression.is_string or not expression.this.isdigit():
        return None
    return int(expression.this)


def _validate_table_source(
    table: exp.Table,
    allowed_tables: dict[tuple[str, str], AllowedTable],
) -> tuple[str, str] | str:
    """校验一张真实表并返回白名单键或拒绝原因。"""
    if table.db and table.db.lower() in SYSTEM_SCHEMAS:
        return f"System schema is not allowed: {table.db}"
    if table.db and table.db.lower().startswith("pg_"):
        return f"System schema is not allowed: {table.db}"

    key = _source_name(table)
    if key is None:
        return f"Table is not registered in the workspace catalog: {table.sql(dialect='postgres')}"
    if key not in allowed_tables:
        return f"Table is not registered in the workspace catalog: {key[1]}"
    return key


def _validate_columns(
    tree: exp.Expression,
    allowed_tables: dict[tuple[str, str], AllowedTable],
    referenced_tables: set[str],
    referenced_columns: set[str],
) -> str | None:
    """按查询作用域检查表、别名、字段白名单和敏感字段。"""
    for scope in traverse_scope(tree):
        normalized_sources = {
            alias.lower(): source
            for alias, source in scope.sources.items()
        }
        source_tables: dict[str, AllowedTable] = {}
        derived_sources: dict[str, Scope] = {}

        for normalized_alias, source in normalized_sources.items():
            if isinstance(source, exp.Table):
                validated = _validate_table_source(
                    source,
                    allowed_tables,
                )
                if isinstance(validated, str):
                    return validated
                allowed_table = allowed_tables[validated]
                source_tables[normalized_alias] = allowed_table
                referenced_tables.add(allowed_table.table_name)
            elif isinstance(source, Scope):
                derived_sources[normalized_alias] = source

        projection_aliases = {
            projection.alias_or_name.lower()
            for projection in scope.expression.selects
            if projection.alias_or_name
        }

        for projection in scope.expression.selects:
            is_unqualified_star = isinstance(projection, exp.Star)
            is_qualified_star = (
                isinstance(projection, exp.Column)
                and isinstance(projection.this, exp.Star)
            )

            if is_unqualified_star:
                candidates = list(source_tables.values())
                for candidate in candidates:
                    sensitive = [
                        column
                        for column, is_sensitive in candidate.columns.items()
                        if is_sensitive
                    ]
                    if sensitive:
                        return (
                            "Wildcard selection exposes sensitive columns "
                            f"in table: {candidate.table_name}"
                        )
            elif is_qualified_star:
                qualifier = projection.table.lower()
                source = normalized_sources.get(qualifier)
                if isinstance(source, exp.Table):
                    validated = _validate_table_source(
                        source,
                        allowed_tables,
                    )
                    if isinstance(validated, str):
                        return validated
                    candidate = allowed_tables[validated]
                    if any(candidate.columns.values()):
                        return (
                            "Wildcard selection exposes sensitive columns "
                            f"in table: {candidate.table_name}"
                        )

        for column in scope.columns:
            column_name = column.name.lower()
            qualifier = column.table.lower()
            column_schema = column.db.lower()
            column_catalog = column.catalog.lower()

            if column_catalog:
                return (
                    "Cross-database column references are not allowed: "
                    f"{column_catalog}"
                )
            if column_schema and (
                column_schema in SYSTEM_SCHEMAS
                or column_schema.startswith("pg_")
            ):
                return f"System schema is not allowed: {column_schema}"

            if qualifier:
                source = normalized_sources.get(qualifier)
                if source is None:
                    return f"Unknown table alias: {qualifier}"

                if isinstance(source, exp.Table):
                    validated = _validate_table_source(
                        source,
                        allowed_tables,
                    )
                    if isinstance(validated, str):
                        return validated
                    allowed_table = allowed_tables[validated]
                    if (
                        column_schema
                        and column_schema != allowed_table.schema_name
                    ):
                        return (
                            "Column schema does not match its table: "
                            f"{column_schema}"
                        )
                    if column_name not in allowed_table.columns:
                        return (
                            f"Column is not registered in the workspace "
                            f"catalog: {column_name}"
                        )
                    if allowed_table.columns[column_name]:
                        return (
                            "Sensitive column is not allowed: "
                            f"{allowed_table.table_name}.{column_name}"
                        )
                    referenced_columns.add(
                        f"{allowed_table.table_name}.{column_name}"
                    )
                else:
                    output_names = _scope_output_names(source)
                    if (
                        output_names is not None
                        and column_name not in output_names
                    ):
                        return (
                            "Column is not available from derived table: "
                            f"{column_name}"
                        )
                    referenced_columns.add(
                        f"{qualifier}.{column_name}"
                    )
                continue

            # GROUP BY 和 ORDER BY 可以引用 SELECT 中定义的别名。
            is_sort_or_group_reference = (
                column.find_ancestor(exp.Group) is not None
                or column.find_ancestor(exp.Order) is not None
            )
            if (
                column_name in projection_aliases
                and is_sort_or_group_reference
            ):
                continue

            candidates: list[tuple[str, AllowedTable | None]] = []
            for alias, allowed_table in source_tables.items():
                if column_name in allowed_table.columns:
                    candidates.append((alias, allowed_table))
            for alias, derived_scope in derived_sources.items():
                output_names = _scope_output_names(derived_scope)
                if output_names is None or column_name in output_names:
                    candidates.append((alias, None))

            if not candidates:
                return (
                    f"Column is not registered in the workspace catalog: "
                    f"{column_name}"
                )
            if len(candidates) > 1:
                return f"Column is ambiguous: {column_name}"

            alias, allowed_table = candidates[0]
            if allowed_table is None:
                referenced_columns.add(f"{alias}.{column_name}")
            else:
                if allowed_table.columns[column_name]:
                    return (
                        "Sensitive column is not allowed: "
                        f"{allowed_table.table_name}.{column_name}"
                    )
                referenced_columns.add(
                    f"{allowed_table.table_name}.{column_name}"
                )

    return None


def validate_sql(
    sql: str,
    allowed_tables: dict[tuple[str, str], AllowedTable],
    max_rows: int = MAX_RESULT_ROWS,
) -> SqlValidationResult:
    """解析并验证 SQL，只返回校验结果，不执行 SQL。"""
    statement = sql.strip()
    if not statement:
        return _rejected("SQL cannot be empty")

    try:
        parsed = sqlglot.parse(statement, read="postgres")
    except SqlglotError:
        return _rejected("SQL could not be parsed")

    if any(item is None for item in parsed) or len(parsed) != 1:
        return _rejected("Only one SQL statement is allowed")

    tree = parsed[0]
    if not isinstance(tree, (exp.Select, exp.SetOperation)):
        return _rejected("Only SELECT queries are allowed")

    if any(
        isinstance(node, FORBIDDEN_CLAUSE_TYPES)
        for node in tree.walk()
    ):
        return _rejected("Only SELECT queries are allowed")
    if tree.find(exp.Lock) is not None:
        return _rejected("SELECT locking clauses are not allowed")
    if tree.args.get("into") is not None:
        return _rejected("SELECT INTO is not allowed")
    for with_clause in tree.find_all(exp.With):
        if with_clause.args.get("recursive"):
            return _rejected("Recursive CTE is not allowed")

    for function in tree.find_all(exp.Func):
        # sqlglot 29 models operators such as AND/OR as Func subclasses.
        if isinstance(function, (exp.Binary, exp.Unary)):
            continue
        name = _function_name(function)
        if name in DANGEROUS_FUNCTIONS:
            return _rejected(
                f"Dangerous function is not allowed: {name.lower()}"
            )
        if name not in ALLOWED_FUNCTIONS:
            return _rejected(
                f"Function is not allowed: {name.lower()}"
            )

    for limit_node in tree.find_all(exp.Limit):
        existing_limit = _literal_limit(limit_node)
        if existing_limit is None:
            return _rejected("LIMIT must be a non-negative integer")
        if existing_limit > max_rows:
            limit_node.set(
                "expression",
                exp.Literal.number(max_rows),
            )

    root_limit_node = tree.args.get("limit")
    if root_limit_node is None:
        tree.set(
            "limit",
            exp.Limit(expression=exp.Literal.number(max_rows)),
        )
        final_limit = max_rows
    else:
        final_limit = _literal_limit(root_limit_node)
        assert final_limit is not None

    referenced_tables: set[str] = set()
    referenced_columns: set[str] = set()
    try:
        column_error = _validate_columns(
            tree,
            allowed_tables,
            referenced_tables,
            referenced_columns,
        )
    except SqlglotError:
        return _rejected("SQL scope could not be analyzed")
    if column_error is not None:
        return _rejected(column_error)

    normalized_sql = tree.sql(
        dialect="postgres",
        comments=False,
        pretty=False,
    )
    return SqlValidationResult(
        allowed=True,
        normalized_sql=normalized_sql,
        reason=None,
        referenced_tables=sorted(referenced_tables),
        referenced_columns=sorted(referenced_columns),
        limit=final_limit,
    )
