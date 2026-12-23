from __future__ import annotations

import logging
import math
from datetime import date, datetime, time
from decimal import Decimal
from time import perf_counter
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import (
    DBAPIError,
    OperationalError,
    SQLAlchemyError,
)
from sqlalchemy.orm import Session

from app.db.rls import set_workspace_context
from app.core.metrics import SQL_EXECUTIONS_TOTAL
from app.models.audit import AuditLog
from app.services.sql_guard_service import (
    MAX_RESULT_ROWS,
    load_allowed_tables,
    validate_sql,
)


QUERY_TIMEOUT_MS = 3_000
LOCK_TIMEOUT_MS = 1_000

executor_logger = logging.getLogger("insight_agent.sql")

SQLSTATE_ERRORS: dict[str, tuple[str, str]] = {
    "42501": ("permission_denied", "The database account has insufficient permissions"),
    "42601": ("syntax_error", "SQL syntax error"),
    "42703": ("undefined_column", "A referenced column does not exist"),
    "42883": ("undefined_function", "A referenced function does not exist"),
    "42P01": ("undefined_table", "A referenced table does not exist"),
    "57014": ("query_timeout", "Query exceeded the database time limit"),
}


def classify_database_error(
    error: SQLAlchemyError,
) -> tuple[str, str]:
    """把数据库异常转为稳定且不泄露连接信息的错误码。"""
    original = getattr(error, "orig", None)
    sqlstate = getattr(original, "sqlstate", None) or getattr(
        original,
        "pgcode",
        None,
    )

    if sqlstate in SQLSTATE_ERRORS:
        return SQLSTATE_ERRORS[sqlstate]
    if sqlstate and sqlstate.startswith("22"):
        return "invalid_data", "Query data could not be converted"
    if getattr(error, "connection_invalidated", False):
        return "connection_error", "Database connection was lost"
    if isinstance(error, OperationalError) and original is None:
        return "connection_error", "Database connection failed"
    return "database_error", "Database execution failed"


def serialize_database_value(value: Any) -> Any:
    """将数据库值转换为可安全返回和写入 JSON 的类型。"""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, bytes):
        return value.hex()
    if isinstance(value, list):
        return [serialize_database_value(item) for item in value]
    if isinstance(value, dict):
        return {
            str(key): serialize_database_value(item)
            for key, item in value.items()
        }
    return str(value)


def configure_query_transaction(
    query_session: Session,
    timeout_ms: int = QUERY_TIMEOUT_MS,
) -> None:
    """只在 PostgreSQL 查询事务中设置语句和锁定超时。"""
    if query_session.get_bind().dialect.name != "postgresql":
        return

    query_session.execute(
        text(
            "SELECT set_config("
            "'statement_timeout', :timeout, true"
            ")"
        ),
        {"timeout": f"{timeout_ms}ms"},
    )
    query_session.execute(
        text(
            "SELECT set_config("
            "'lock_timeout', :timeout, true"
            ")"
        ),
        {"timeout": f"{LOCK_TIMEOUT_MS}ms"},
    )


def write_audit_log(
    session: Session,
    workspace_id: int,
    user_id: int,
    result: str,
    details: dict[str, Any],
    elapsed_ms: int | None,
) -> int:
    """在当前应用事务中写入一条 SQL 审计记录并提交。"""
    audit = AuditLog(
        workspace_id=workspace_id,
        user_id=user_id,
        action="sql.execute",
        resource_type="sql",
        result=result,
        details=details,
        elapsed_ms=elapsed_ms,
    )
    session.add(audit)
    session.flush()
    audit_id = audit.id
    session.commit()
    return audit_id


def _execution_response(
    *,
    success: bool,
    status: str,
    audit_id: int,
    elapsed_ms: int,
    columns: list[str] | None = None,
    rows: list[dict[str, Any]] | None = None,
    error_code: str | None = None,
    message: str | None = None,
) -> dict[str, Any]:
    """构造统一执行结果。"""
    safe_rows = rows or []
    return {
        "success": success,
        "status": status,
        "columns": columns or [],
        "rows": safe_rows,
        "row_count": len(safe_rows),
        "elapsed_ms": elapsed_ms,
        "error_code": error_code,
        "message": message,
        "audit_id": audit_id,
    }


def execute_validated_sql(
    *,
    app_session: Session,
    query_session: Session,
    workspace_id: int,
    user_id: int,
    sql: str,
    timeout_ms: int = QUERY_TIMEOUT_MS,
) -> dict[str, Any]:
    """校验 SQL，使用只读账号执行，并记录完整审计。"""
    validation_started = perf_counter()
    allowed_tables = load_allowed_tables(
        app_session,
        workspace_id,
    )
    validation = validate_sql(sql, allowed_tables)

    if not validation.allowed:
        elapsed_ms = int(
            (perf_counter() - validation_started) * 1_000
        )
        audit_id = write_audit_log(
            app_session,
            workspace_id,
            user_id,
            result="denied",
            details={
                "sql": sql,
                "reason": validation.reason,
                "referenced_tables": validation.referenced_tables,
                "referenced_columns": validation.referenced_columns,
            },
            elapsed_ms=elapsed_ms,
        )
        SQL_EXECUTIONS_TOTAL.labels(
            status="rejected",
            error_code="sql_rejected",
        ).inc()
        executor_logger.info(
            "sql_execution_rejected",
            extra={
                "event": "sql_execution_rejected",
                "workspace_id": workspace_id,
                "error_code": "sql_rejected",
                "elapsed_ms": elapsed_ms,
                "audit_id": audit_id,
            },
        )
        return _execution_response(
            success=False,
            status="rejected",
            audit_id=audit_id,
            elapsed_ms=elapsed_ms,
            error_code="sql_rejected",
            message=validation.reason,
        )

    assert validation.normalized_sql is not None
    execution_started = perf_counter()

    try:
        set_workspace_context(query_session, workspace_id)
        configure_query_transaction(query_session, timeout_ms)
        result = query_session.execute(
            text(validation.normalized_sql)
        )
        columns = [str(column) for column in result.keys()]
        raw_rows = result.fetchmany(MAX_RESULT_ROWS + 1)
        rows = [
            {
                column: serialize_database_value(
                    row._mapping[column]
                )
                for column in columns
            }
            for row in raw_rows[:MAX_RESULT_ROWS]
        ]
        elapsed_ms = int(
            (perf_counter() - execution_started) * 1_000
        )
        query_session.rollback()
    except SQLAlchemyError as error:
        query_session.rollback()
        elapsed_ms = int(
            (perf_counter() - execution_started) * 1_000
        )
        error_code, message = classify_database_error(error)
        original = getattr(error, "orig", None)
        sqlstate = getattr(original, "sqlstate", None) or getattr(
            original,
            "pgcode",
            None,
        )
        audit_id = write_audit_log(
            app_session,
            workspace_id,
            user_id,
            result="error",
            details={
                "sql": sql,
                "normalized_sql": validation.normalized_sql,
                "error_code": error_code,
                "sqlstate": sqlstate,
                "referenced_tables": validation.referenced_tables,
                "referenced_columns": validation.referenced_columns,
            },
            elapsed_ms=elapsed_ms,
        )
        SQL_EXECUTIONS_TOTAL.labels(
            status="error",
            error_code=error_code,
        ).inc()
        executor_logger.info(
            "sql_execution_failed",
            extra={
                "event": "sql_execution_failed",
                "workspace_id": workspace_id,
                "error_code": error_code,
                "sqlstate": sqlstate,
                "elapsed_ms": elapsed_ms,
                "audit_id": audit_id,
            },
        )
        return _execution_response(
            success=False,
            status="error",
            audit_id=audit_id,
            elapsed_ms=elapsed_ms,
            error_code=error_code,
            message=message,
        )

    audit_id = write_audit_log(
        app_session,
        workspace_id,
        user_id,
        result="success",
        details={
            "sql": sql,
            "normalized_sql": validation.normalized_sql,
            "referenced_tables": validation.referenced_tables,
            "referenced_columns": validation.referenced_columns,
            "row_count": len(rows),
            "limit": validation.limit,
        },
        elapsed_ms=elapsed_ms,
    )
    SQL_EXECUTIONS_TOTAL.labels(
        status="success",
        error_code="none",
    ).inc()
    executor_logger.info(
        "sql_execution_succeeded",
        extra={
            "event": "sql_execution_succeeded",
            "workspace_id": workspace_id,
            "row_count": len(rows),
            "elapsed_ms": elapsed_ms,
            "audit_id": audit_id,
        },
    )
    return _execution_response(
        success=True,
        status="success",
        audit_id=audit_id,
        elapsed_ms=elapsed_ms,
        columns=columns,
        rows=rows,
    )
