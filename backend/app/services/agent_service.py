from __future__ import annotations

import logging
from time import perf_counter
from typing import Any, TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.db.rls import set_workspace_context
from app.core.context import set_trace_id
from app.core.metrics import (
    AGENT_RUN_DURATION_SECONDS,
    AGENT_RUNS_TOTAL,
    AGENT_TOKENS_TOTAL,
)
from app.models.run import AgentStep, QueryRun
from app.services.agent_model import AgentModel, AgentModelError
from app.services.catalog_search_service import (
    normalize_text,
    search_workspace_catalog,
)
from app.services.sql_executor_service import execute_validated_sql
from app.services.sql_guard_service import (
    load_allowed_tables,
    validate_sql,
)
from app.services.tool_registry import (
    TOOL_REGISTRY,
    AskClarificationArguments,
    ExecuteReadonlySqlArguments,
    FinishArguments,
    SearchCatalogArguments,
    ValidateSqlArguments,
)


MAX_AGENT_STEPS = 10
MAX_SQL_REPAIRS = 2
MAX_AGENT_TOKENS = 12_000

REPAIRABLE_DATABASE_ERRORS = frozenset(
    {
        "undefined_column",
        "undefined_function",
        "undefined_table",
    }
)

agent_logger = logging.getLogger("insight_agent.agent")


class AgentState(TypedDict, total=False):
    """一次受控 Agent 运行的状态。"""

    question: str
    selected_metric_code: str | None
    trace_id: str
    thread_id: str
    route: str
    status: str
    stop_reason: str | None
    error_code: str | None
    message: str | None
    catalog_context: dict[str, Any]
    clarification_question: str | None
    clarification_options: list[dict[str, str]]
    sql: str | None
    normalized_sql: str | None
    last_error: str | None
    repair_attempts: int
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    input_tokens: int
    output_tokens: int
    answer: str | None
    steps: list[dict[str, Any]]
    step_count: int
    agent_step_count: int
    run_id: int
    elapsed_ms: int


def _metric_payload(metric: Any) -> dict[str, Any]:
    """将指标 ORM 对象转为可放入状态和 Prompt 的字典。"""
    return {
        "code": metric.code,
        "name": metric.name,
        "aliases": list(metric.aliases),
        "description": metric.description,
        "expression": metric.expression,
        "source_tables": list(metric.source_tables),
        "source_columns": list(metric.source_columns),
        "unit": metric.unit,
    }


def _table_payload(table: Any) -> dict[str, Any]:
    """将表目录 ORM 对象转为结构化上下文。"""
    return {
        "schema_name": table.schema_name,
        "table_name": table.table_name,
        "description": table.description,
        "columns": [
            {
                "column_name": column.column_name,
                "data_type": column.data_type,
                "description": column.description,
            }
            for column in table.columns
            if column.is_active and not column.is_sensitive
        ],
    }


def _detect_metric_metrics(
    question: str,
    metrics: list[dict[str, Any]],
    selected_metric_code: str | None,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, str]],
    str | None,
]:
    """按最长匹配识别指标；多个同长度命中视为口径歧义。"""
    if selected_metric_code:
        normalized_code = selected_metric_code.strip().lower()
        selected = next(
            (
                metric
                for metric in metrics
                if metric["code"].lower() == normalized_code
            ),
            None,
        )
        if selected is None:
            return (
                [],
                [],
                "The selected metric is not available in this workspace",
            )
        return [selected], [], None

    normalized_question = normalize_text(question)
    ranked: list[tuple[int, dict[str, Any]]] = []

    for metric in metrics:
        terms = [
            metric["code"],
            metric["name"],
            *metric["aliases"],
        ]
        best_length = 0
        for term in terms:
            normalized_term = normalize_text(term)
            if (
                normalized_term
                and normalized_term in normalized_question
            ):
                best_length = max(
                    best_length,
                    len(normalized_term),
                )
        if best_length:
            ranked.append((best_length, metric))

    if not ranked:
        return metrics, [], None

    longest = max(length for length, _ in ranked)
    best_matches = [
        metric
        for length, metric in ranked
        if length == longest
    ]
    unique: dict[str, dict[str, Any]] = {
        metric["code"]: metric for metric in best_matches
    }
    candidates = list(unique.values())

    if len(candidates) > 1:
        return (
            [],
            [
                {
                    "code": metric["code"],
                    "name": metric["name"],
                    "description": metric["description"],
                }
                for metric in candidates
            ],
            None,
        )

    return candidates, [], None


def _step_update(
    state: AgentState,
    *,
    node_name: str,
    status: str,
    summary: str,
    details: dict[str, Any],
    started: float,
    charge_budget: bool = True,
) -> dict[str, Any]:
    """追加一条不含模型思维链的执行 Trace。"""
    steps = list(state.get("steps", []))
    elapsed_ms = int((perf_counter() - started) * 1_000)
    steps.append(
        {
            "step_no": len(steps) + 1,
            "node_name": node_name,
            "status": status,
            "summary": summary,
            "details": details,
            "elapsed_ms": elapsed_ms,
        }
    )
    agent_logger.info(
        "agent_step_completed",
        extra={
            "event": "agent_step_completed",
            "step_no": len(steps),
            "node_name": node_name,
            "node_status": status,
            "elapsed_ms": elapsed_ms,
        },
    )
    return {
        "steps": steps,
        "step_count": len(steps),
        "agent_step_count": (
            state.get("agent_step_count", 0)
            + int(charge_budget)
        ),
    }


def _budget_exhausted(state: AgentState) -> bool:
    return state.get("agent_step_count", 0) >= MAX_AGENT_STEPS


def _total_tokens(state: AgentState) -> int:
    return (
        state.get("input_tokens", 0)
        + state.get("output_tokens", 0)
    )


def _tool_trace(
    name: str,
    arguments: dict[str, Any],
    result: dict[str, Any],
) -> dict[str, Any]:
    """校验工具参数并生成可审计的调用摘要。"""
    definition = TOOL_REGISTRY.get(name)
    validated = definition.arguments_model.model_validate(
        arguments
    )
    return {
        "tool_name": name,
        "arguments": validated.model_dump(),
        "result": result,
        "model_can_call": definition.model_can_call,
    }


def _failure_update(
    state: AgentState,
    *,
    error_code: str,
    message: str,
    stop_reason: str,
    started: float,
    node_name: str,
    charge_budget: bool = True,
) -> dict[str, Any]:
    step = _step_update(
        state,
        node_name=node_name,
        status="failed",
        summary=message,
        details={
            "error_code": error_code,
            "tool_calls": [
                _tool_trace(
                    "finish",
                    {
                        "status": "failed",
                        "answer": None,
                        "stop_reason": stop_reason,
                    },
                    {"error_code": error_code},
                )
            ],
        },
        started=started,
        charge_budget=charge_budget,
    )
    return {
        **step,
        "route": "failed",
        "status": "failed",
        "error_code": error_code,
        "message": message,
        "stop_reason": stop_reason,
    }


def persist_agent_trace(
    session: Session,
    *,
    workspace_id: int,
    user_id: int,
    state: AgentState,
) -> int:
    """在 RLS 上下文中保存一次完整问答和步骤 Trace。"""
    set_workspace_context(session, workspace_id)
    run = QueryRun(
        trace_id=state["trace_id"],
        thread_id=state["thread_id"],
        workspace_id=workspace_id,
        user_id=user_id,
        question=state["question"],
        selected_metric_code=state.get("selected_metric_code"),
        status=state["status"],
        answer=state.get("answer"),
        final_sql=(
            state.get("normalized_sql")
            or state.get("sql")
        ),
        stop_reason=state.get("stop_reason"),
        error_code=state.get("error_code"),
        elapsed_ms=state.get("elapsed_ms", 0),
        input_tokens=state.get("input_tokens", 0),
        output_tokens=state.get("output_tokens", 0),
    )
    session.add(run)
    session.flush()

    session.add_all(
        [
            AgentStep(
                run_id=run.id,
                workspace_id=workspace_id,
                step_no=step["step_no"],
                node_name=step["node_name"],
                status=step["status"],
                summary=step["summary"],
                details=step["details"],
                elapsed_ms=step["elapsed_ms"],
            )
            for step in state.get("steps", [])
        ]
    )
    run_id = run.id
    session.commit()
    return run_id


def build_agent_graph(
    *,
    model: AgentModel,
    app_session: Session,
    query_session: Session,
    workspace_id: int,
    user_id: int,
):
    """为一次请求构建带会话依赖的受控 Agent 状态图。"""

    def search_catalog_node(
        state: AgentState,
    ) -> dict[str, Any]:
        started = perf_counter()
        if _budget_exhausted(state):
            return _failure_update(
                state,
                error_code="step_budget_exhausted",
                message="Agent reached the maximum step budget",
                stop_reason="step_budget_exhausted",
                started=started,
                node_name="search_catalog",
                charge_budget=False,
            )

        set_workspace_context(app_session, workspace_id)
        search_arguments = SearchCatalogArguments(
            question=state["question"],
            limit=5,
        )
        metrics, tables = search_workspace_catalog(
            app_session,
            workspace_id,
            search_arguments.question,
            limit=search_arguments.limit,
        )
        metric_payloads = [
            _metric_payload(metric) for metric in metrics
        ]
        table_payloads = [
            _table_payload(table) for table in tables
        ]
        selected_metrics, options, selection_error = (
            _detect_metric_metrics(
                state["question"],
                metric_payloads,
                state.get("selected_metric_code"),
            )
        )
        step = _step_update(
            state,
            node_name="search_catalog",
            status="completed",
            summary=(
                f"找到 {len(metric_payloads)} 个指标、"
                f"{len(table_payloads)} 张相关表"
            ),
            details={
                "metric_codes": [
                    item["code"] for item in metric_payloads
                ],
                "table_names": [
                    item["table_name"] for item in table_payloads
                ],
                "tool_calls": [
                    _tool_trace(
                        "search_catalog",
                        search_arguments.model_dump(),
                        {
                            "metric_count": len(metric_payloads),
                            "table_count": len(table_payloads),
                        },
                    )
                ],
            },
            started=started,
        )

        if selection_error is not None:
            return {
                **step,
                "route": "failed",
                "status": "failed",
                "error_code": "invalid_metric_selection",
                "message": selection_error,
                "stop_reason": "invalid_metric_selection",
            }

        if options:
            return {
                **step,
                "route": "clarify",
                "status": "needs_clarification",
                "clarification_question": (
                    "你提到的指标存在多个业务口径，"
                    "请确认要使用哪一个？"
                ),
                "clarification_options": options,
                "stop_reason": "clarification_required",
            }

        if not selected_metrics and not table_payloads:
            return {
                **step,
                "route": "no_results",
                "status": "no_results",
                "stop_reason": "no_catalog_matches",
            }

        return {
            **step,
            "catalog_context": {
                "metrics": selected_metrics,
                "tables": table_payloads,
            },
            "route": "generate_sql",
        }

    def clarify_node(state: AgentState) -> dict[str, Any]:
        started = perf_counter()
        step = _step_update(
            state,
            node_name="clarify",
            status="needs_clarification",
            summary="指标口径不唯一，已暂停并请求用户确认",
            details={
                "option_codes": [
                    option["code"]
                    for option in state.get(
                        "clarification_options",
                        [],
                    )
                ],
                "tool_calls": [
                    _tool_trace(
                        "ask_clarification",
                        AskClarificationArguments(
                            question=state.get(
                                "clarification_question"
                            )
                            or "请确认指标口径",
                            option_codes=[
                                option["code"]
                                for option in state.get(
                                    "clarification_options",
                                    [],
                                )
                            ],
                        ).model_dump(),
                        {
                            "status": "needs_clarification"
                        },
                    ),
                    _tool_trace(
                        "finish",
                        FinishArguments(
                            status="needs_clarification",
                            answer=None,
                            stop_reason="clarification_required",
                        ).model_dump(),
                        {"status": "needs_clarification"},
                    ),
                ],
            },
            started=started,
            charge_budget=False,
        )
        return {
            **step,
            "status": "needs_clarification",
            "stop_reason": "clarification_required",
        }

    def no_results_node(state: AgentState) -> dict[str, Any]:
        started = perf_counter()
        answer = (
            "当前数据目录中没有找到与该问题相关的指标、表或字段。"
            "请补充业务口径，或联系管理员完善数据目录。"
        )
        step = _step_update(
            state,
            node_name="no_results",
            status="no_results",
            summary="目录无匹配，拒绝编造 SQL",
            details={
                "answer": answer,
                "tool_calls": [
                    _tool_trace(
                        "finish",
                        FinishArguments(
                            status="no_results",
                            answer=answer,
                            stop_reason="no_catalog_matches",
                        ).model_dump(),
                        {"status": "no_results"},
                    )
                ],
            },
            started=started,
            charge_budget=False,
        )
        return {
            **step,
            "answer": answer,
            "status": "no_results",
            "stop_reason": "no_catalog_matches",
        }

    def generate_sql_node(state: AgentState) -> dict[str, Any]:
        started = perf_counter()
        if _budget_exhausted(state):
            return _failure_update(
                state,
                error_code="step_budget_exhausted",
                message="Agent reached the maximum step budget",
                stop_reason="step_budget_exhausted",
                started=started,
                node_name="generate_sql",
                charge_budget=False,
            )

        is_repair = bool(state.get("sql"))
        repairs = state.get("repair_attempts", 0) + int(is_repair)
        if repairs > MAX_SQL_REPAIRS:
            return _failure_update(
                state,
                error_code="repair_budget_exhausted",
                message="SQL repair attempts were exhausted",
                stop_reason="repair_budget_exhausted",
                started=started,
                node_name="generate_sql",
            )
        if _total_tokens(state) >= MAX_AGENT_TOKENS:
            return _failure_update(
                state,
                error_code="token_budget_exhausted",
                message="Agent reached the maximum token budget",
                stop_reason="token_budget_exhausted",
                started=started,
                node_name="generate_sql",
            )

        try:
            model_result = model.generate_sql(
                question=state["question"],
                catalog_context=state.get(
                    "catalog_context",
                    {},
                ),
                selected_metric_code=state.get(
                    "selected_metric_code"
                ),
                previous_sql=state.get("sql"),
                previous_error=state.get("last_error"),
            )
        except AgentModelError:
            return _failure_update(
                state,
                error_code="llm_error",
                message="The model failed to generate SQL",
                stop_reason="llm_error",
                started=started,
                node_name="generate_sql",
            )

        generated_sql = model_result.text
        input_tokens = (
            state.get("input_tokens", 0)
            + model_result.input_tokens
        )
        output_tokens = (
            state.get("output_tokens", 0)
            + model_result.output_tokens
        )
        step = _step_update(
            state,
            node_name="generate_sql",
            status="completed",
            summary=(
                "模型修复 SQL"
                if is_repair
                else "模型生成 SQL"
            ),
            details={
                "repair_attempt": repairs,
                "used_previous_error": bool(
                    state.get("last_error")
                ),
                "sql_length": len(generated_sql),
                "input_tokens": model_result.input_tokens,
                "output_tokens": model_result.output_tokens,
            },
            started=started,
        )
        if input_tokens + output_tokens > MAX_AGENT_TOKENS:
            return {
                **step,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "route": "failed",
                "status": "failed",
                "error_code": "token_budget_exhausted",
                "message": (
                    "Agent reached the maximum token budget"
                ),
                "stop_reason": "token_budget_exhausted",
            }
        return {
            **step,
            "sql": generated_sql,
            "normalized_sql": None,
            "repair_attempts": repairs,
            "last_error": None,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "route": "validate_sql",
        }

    def validate_sql_node(
        state: AgentState,
    ) -> dict[str, Any]:
        started = perf_counter()
        if _budget_exhausted(state):
            return _failure_update(
                state,
                error_code="step_budget_exhausted",
                message="Agent reached the maximum step budget",
                stop_reason="step_budget_exhausted",
                started=started,
                node_name="validate_sql",
                charge_budget=False,
            )

        set_workspace_context(app_session, workspace_id)
        allowed_tables = load_allowed_tables(
            app_session,
            workspace_id,
        )
        validation = validate_sql(
            ValidateSqlArguments(
                sql=state.get("sql") or ""
            ).sql,
            allowed_tables,
        )

        step = _step_update(
            state,
            node_name="validate_sql",
            status=(
                "allowed"
                if validation.allowed
                else "rejected"
            ),
            summary=(
                "SQL 通过 AST 安全校验"
                if validation.allowed
                else f"SQL 被拒绝：{validation.reason}"
            ),
            details={
                "allowed": validation.allowed,
                "reason": validation.reason,
                "referenced_tables": (
                    validation.referenced_tables
                ),
                "referenced_columns": (
                    validation.referenced_columns
                ),
                "limit": validation.limit,
                "tool_calls": [
                    _tool_trace(
                        "validate_sql",
                        ValidateSqlArguments(
                            sql=state.get("sql") or ""
                        ).model_dump(),
                        {
                            "allowed": validation.allowed,
                            "reason": validation.reason,
                        },
                    )
                ],
            },
            started=started,
        )

        if validation.allowed:
            return {
                **step,
                "normalized_sql": validation.normalized_sql,
                "last_error": None,
                "route": "execute_sql",
            }

        if state.get("repair_attempts", 0) < MAX_SQL_REPAIRS:
            return {
                **step,
                "sql": state.get("normalized_sql")
                or state.get("sql"),
                "last_error": validation.reason,
                "route": "repair",
            }

        return {
            **step,
            "route": "failed",
            "status": "failed",
            "error_code": "sql_validation_failed",
            "message": validation.reason,
            "stop_reason": "sql_validation_failed",
        }

    def execute_sql_node(
        state: AgentState,
    ) -> dict[str, Any]:
        started = perf_counter()
        if _budget_exhausted(state):
            return _failure_update(
                state,
                error_code="step_budget_exhausted",
                message="Agent reached the maximum step budget",
                stop_reason="step_budget_exhausted",
                started=started,
                node_name="execute_sql",
                charge_budget=False,
            )

        result = execute_validated_sql(
            app_session=app_session,
            query_session=query_session,
            workspace_id=workspace_id,
            user_id=user_id,
            sql=state["normalized_sql"] or state["sql"] or "",
        )
        execute_arguments = ExecuteReadonlySqlArguments(
            sql=(
                state["normalized_sql"]
                or state["sql"]
                or ""
            ),
        )
        step = _step_update(
            state,
            node_name="execute_sql",
            status=result["status"],
            summary=(
                f"数据库返回 {result['row_count']} 行"
                if result["success"]
                else (
                    result.get("message")
                    or "数据库执行失败"
                )
            ),
            details={
                "success": result["success"],
                "status": result["status"],
                "row_count": result["row_count"],
                "elapsed_ms": result["elapsed_ms"],
                "error_code": result["error_code"],
                "audit_id": result["audit_id"],
                "tool_calls": [
                    _tool_trace(
                        "execute_readonly_sql",
                        execute_arguments.model_dump(),
                        {
                            "status": result["status"],
                            "row_count": result["row_count"],
                            "elapsed_ms": result["elapsed_ms"],
                        },
                    )
                ],
            },
            started=started,
        )

        if result["success"]:
            return {
                **step,
                "columns": result["columns"],
                "rows": result["rows"],
                "row_count": result["row_count"],
                "route": "generate_answer",
            }

        if (
            result["status"] == "error"
            and result["error_code"]
            in REPAIRABLE_DATABASE_ERRORS
            and state.get("repair_attempts", 0)
            < MAX_SQL_REPAIRS
        ):
            return {
                **step,
                "last_error": (
                    f"{result['error_code']}: "
                    f"{result['message']}"
                ),
                "route": "repair",
            }

        return {
            **step,
            "route": "failed",
            "status": "failed",
            "error_code": (
                result["error_code"]
                or "sql_execution_failed"
            ),
            "message": result["message"],
            "stop_reason": "sql_execution_failed",
        }

    def generate_answer_node(
        state: AgentState,
    ) -> dict[str, Any]:
        started = perf_counter()
        rows = state.get("rows", [])
        if not rows:
            answer = "未查询到符合条件的数据。"
            step = _step_update(
                state,
                node_name="generate_answer",
                status="completed",
                summary="数据库返回空结果，使用确定性回答",
                details={
                    "used_model": False,
                    "tool_calls": [
                        _tool_trace(
                            "finish",
                            FinishArguments(
                                status="completed",
                                answer=answer,
                                stop_reason="empty_result",
                            ).model_dump(),
                            {"status": "completed"},
                        )
                    ],
                },
                started=started,
                charge_budget=False,
            )
            return {
                **step,
                "answer": answer,
                "status": "completed",
                "stop_reason": "empty_result",
            }

        input_tokens = state.get("input_tokens", 0)
        output_tokens = state.get("output_tokens", 0)
        if _total_tokens(state) >= MAX_AGENT_TOKENS:
            answer = (
                f"查询成功，共返回 {len(rows)} 行。"
                "详细结果请查看 rows 字段。"
            )
            stop_reason = "token_budget_exhausted"
            used_model = False
        else:
            try:
                answer_result = model.generate_answer(
                    question=state["question"],
                    sql=state.get("normalized_sql")
                    or state.get("sql")
                    or "",
                    columns=state.get("columns", []),
                    rows=rows,
                )
                answer = answer_result.text
                input_tokens += answer_result.input_tokens
                output_tokens += answer_result.output_tokens
                stop_reason = (
                    "token_budget_exhausted"
                    if input_tokens + output_tokens
                    > MAX_AGENT_TOKENS
                    else "answer_generated"
                )
                used_model = True
            except AgentModelError:
                answer = (
                    f"查询成功，共返回 {len(rows)} 行。"
                    "详细结果请查看 rows 字段。"
                )
                stop_reason = "answer_fallback"
                used_model = False

        step = _step_update(
            state,
            node_name="generate_answer",
            status="completed",
            summary="根据数据库真实结果生成回答",
            details={
                "used_model": used_model,
                "row_count": len(rows),
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "tool_calls": [
                    _tool_trace(
                        "finish",
                        FinishArguments(
                            status="completed",
                            answer=answer,
                            stop_reason=stop_reason,
                        ).model_dump(),
                        {"status": "completed"},
                    )
                ],
            },
            started=started,
            charge_budget=False,
        )
        return {
            **step,
            "answer": answer,
            "status": "completed",
            "stop_reason": stop_reason,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        }

    def fail_node(state: AgentState) -> dict[str, Any]:
        started = perf_counter()
        error_code = state.get("error_code") or "agent_failed"
        message = state.get("message") or "Agent execution failed"
        step = _step_update(
            state,
            node_name="fail",
            status="failed",
            summary=message,
            details={"error_code": error_code},
            started=started,
            charge_budget=False,
        )
        return {
            **step,
            "status": "failed",
            "error_code": error_code,
            "message": message,
            "stop_reason": (
                state.get("stop_reason")
                or error_code
            ),
        }

    workflow = StateGraph(AgentState)
    workflow.add_node("search_catalog", search_catalog_node)
    workflow.add_node("clarify", clarify_node)
    workflow.add_node("no_results", no_results_node)
    workflow.add_node("generate_sql", generate_sql_node)
    workflow.add_node("validate_sql", validate_sql_node)
    workflow.add_node("execute_sql", execute_sql_node)
    workflow.add_node("generate_answer", generate_answer_node)
    workflow.add_node("fail", fail_node)

    workflow.add_edge(START, "search_catalog")
    workflow.add_conditional_edges(
        "search_catalog",
        lambda state: state.get("route", "failed"),
        {
            "clarify": "clarify",
            "no_results": "no_results",
            "generate_sql": "generate_sql",
            "failed": "fail",
        },
    )
    workflow.add_edge("clarify", END)
    workflow.add_edge("no_results", END)
    workflow.add_conditional_edges(
        "generate_sql",
        lambda state: state.get("route", "failed"),
        {
            "validate_sql": "validate_sql",
            "failed": "fail",
        },
    )
    workflow.add_conditional_edges(
        "validate_sql",
        lambda state: state.get("route", "failed"),
        {
            "execute_sql": "execute_sql",
            "repair": "generate_sql",
            "failed": "fail",
        },
    )
    workflow.add_conditional_edges(
        "execute_sql",
        lambda state: state.get("route", "failed"),
        {
            "generate_answer": "generate_answer",
            "repair": "generate_sql",
            "failed": "fail",
        },
    )
    workflow.add_edge("generate_answer", END)
    workflow.add_edge("fail", END)

    return workflow.compile()


def run_agent(
    *,
    model: AgentModel,
    app_session: Session,
    query_session: Session,
    workspace_id: int,
    user_id: int,
    question: str,
    selected_metric_code: str | None = None,
    thread_id: str | None = None,
) -> dict[str, Any]:
    """运行受控 Agent，持久化 Trace，并返回结构化结果。"""
    started = perf_counter()
    trace_id = str(uuid4())
    set_trace_id(trace_id)
    current_thread_id = thread_id or str(uuid4())
    agent_logger.info(
        "agent_run_started",
        extra={
            "event": "agent_run_started",
            "trace_id": trace_id,
            "thread_id": current_thread_id,
            "workspace_id": workspace_id,
        },
    )
    graph = build_agent_graph(
        model=model,
        app_session=app_session,
        query_session=query_session,
        workspace_id=workspace_id,
        user_id=user_id,
    )
    initial_state: AgentState = {
        "question": question,
        "selected_metric_code": selected_metric_code,
        "trace_id": trace_id,
        "thread_id": current_thread_id,
        "steps": [],
        "step_count": 0,
        "agent_step_count": 0,
        "repair_attempts": 0,
        "rows": [],
        "columns": [],
        "row_count": 0,
        "input_tokens": 0,
        "output_tokens": 0,
    }
    try:
        final_state: AgentState = graph.invoke(
            initial_state,
            config={"recursion_limit": 30},
        )
    except Exception:
        final_state = {
            **initial_state,
            "status": "failed",
            "route": "failed",
            "error_code": "agent_internal_error",
            "message": "Agent execution stopped unexpectedly",
            "stop_reason": "agent_internal_error",
            "steps": [
                {
                    "step_no": 1,
                    "node_name": "graph",
                    "status": "failed",
                    "summary": "Agent 状态图发生未预期异常",
                    "details": {
                        "error_code": "agent_internal_error"
                    },
                    "elapsed_ms": int(
                        (perf_counter() - started) * 1_000
                    ),
                }
            ],
            "step_count": 1,
            "agent_step_count": 0,
        }
    final_state["elapsed_ms"] = int(
        (perf_counter() - started) * 1_000
    )
    final_state["run_id"] = persist_agent_trace(
        app_session,
        workspace_id=workspace_id,
        user_id=user_id,
        state=final_state,
    )
    input_tokens = final_state.get("input_tokens", 0)
    output_tokens = final_state.get("output_tokens", 0)
    run_status = final_state.get("status", "failed")
    stop_reason = final_state.get("stop_reason") or "unknown"
    AGENT_RUNS_TOTAL.labels(
        status=run_status,
        stop_reason=stop_reason,
    ).inc()
    AGENT_RUN_DURATION_SECONDS.observe(
        final_state["elapsed_ms"] / 1000
    )
    if input_tokens:
        AGENT_TOKENS_TOTAL.labels(
            direction="input"
        ).inc(input_tokens)
    if output_tokens:
        AGENT_TOKENS_TOTAL.labels(
            direction="output"
        ).inc(output_tokens)
    agent_logger.info(
        "agent_run_completed",
        extra={
            "event": "agent_run_completed",
            "trace_id": trace_id,
            "thread_id": current_thread_id,
            "run_status": run_status,
            "stop_reason": stop_reason,
            "step_count": final_state.get("step_count", 0),
            "elapsed_ms": final_state["elapsed_ms"],
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        },
    )

    return {
        "run_id": final_state["run_id"],
        "trace_id": trace_id,
        "thread_id": current_thread_id,
        "status": final_state.get("status", "failed"),
        "answer": final_state.get("answer"),
        "sql": (
            final_state.get("normalized_sql")
            or final_state.get("sql")
        ),
        "columns": final_state.get("columns", []),
        "rows": final_state.get("rows", []),
        "row_count": final_state.get("row_count", 0),
        "input_tokens": final_state.get("input_tokens", 0),
        "output_tokens": final_state.get("output_tokens", 0),
        "steps": final_state.get("steps", []),
        "step_count": final_state.get("step_count", 0),
        "agent_step_count": final_state.get(
            "agent_step_count",
            0,
        ),
        "catalog_context": final_state.get(
            "catalog_context",
            {
                "metrics": [],
                "tables": [],
            },
        ),
        "clarification_question": final_state.get(
            "clarification_question"
        ),
        "clarification_options": final_state.get(
            "clarification_options",
            [],
        ),
        "stop_reason": final_state.get("stop_reason"),
        "error_code": final_state.get("error_code"),
        "message": final_state.get("message"),
        "elapsed_ms": final_state["elapsed_ms"],
    }
