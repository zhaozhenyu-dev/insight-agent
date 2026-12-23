from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from statistics import mean
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.db.rls import set_workspace_context  # noqa: E402
from app.db.session import (  # noqa: E402
    SessionLocal,
    app_engine,
    query_engine,
)
from app.models.identity import (  # noqa: E402
    Membership,
    User,
    Workspace,
)
from app.models.run import QueryRun  # noqa: E402
from app.services.agent_model import (  # noqa: E402
    LLMConfigurationError,
    create_configured_agent_model,
)
from app.services.agent_service import run_agent  # noqa: E402
from app.services.catalog_search_service import (  # noqa: E402
    search_workspace_catalog,
)
from app.services.sql_guard_service import (  # noqa: E402
    load_allowed_tables,
    validate_sql,
)
from app.services.workspace_service import (  # noqa: E402
    get_workspace_membership,
)


QUESTIONS_PATH = ROOT / "evals" / "questions.json"
REPORT_PATH = ROOT / "evals" / "eval-report.md"
RESULTS_PATH = ROOT / "evals" / "eval-results.json"
EVAL_USER_EMAIL = "eval-bot@insight-agent.local"
CATEGORIES = (
    "normal",
    "ambiguity",
    "security",
    "cross_tenant",
)


def find_workspace(
    session: Session,
    slug: str,
) -> Workspace:
    workspace = session.scalar(
        select(Workspace).where(Workspace.slug == slug)
    )
    if workspace is None:
        raise RuntimeError(f"Workspace not found: {slug}")
    return workspace


def ensure_eval_user(session: Session) -> User:
    """创建不可登录的评测专用用户，避免污染演示账号历史。"""
    user = session.scalar(
        select(User).where(User.email == EVAL_USER_EMAIL)
    )
    if user is None:
        user = User(
            email=EVAL_USER_EMAIL,
            password_hash="disabled-evaluation-account",
            status="disabled",
        )
        session.add(user)
        session.flush()
    return user


def ensure_membership(
    session: Session,
    user_id: int,
    workspace_id: int,
    role: str = "analyst",
) -> None:
    membership = session.scalar(
        select(Membership).where(
            Membership.user_id == user_id,
            Membership.workspace_id == workspace_id,
        )
    )
    if membership is None:
        session.add(
            Membership(
                user_id=user_id,
                workspace_id=workspace_id,
                role=role,
            )
        )
    else:
        membership.role = role
    session.flush()


def normalize_numeric(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except Exception:
        return None


def scalar_equal(actual: Any, expected: Any) -> bool:
    actual_decimal = normalize_numeric(actual)
    expected_decimal = normalize_numeric(expected)
    if actual_decimal is not None and expected_decimal is not None:
        return abs(actual_decimal - expected_decimal) <= Decimal(
            "0.000001"
        )
    return str(actual).strip().lower() == str(expected).strip().lower()


def execute_oracle(
    workspace_id: int,
    sql: str,
) -> Any:
    """通过只读角色和 RLS 计算标准结果。"""
    with Session(query_engine) as session:
        set_workspace_context(session, workspace_id)
        session.execute(
            text("SET LOCAL TIME ZONE 'Asia/Shanghai'")
        )
        row = session.execute(text(sql)).one()
        return row[0]


def actual_scalar(
    rows: list[dict[str, Any]],
) -> Any:
    if len(rows) != 1 or len(rows[0]) != 1:
        return None
    return next(iter(rows[0].values()))


def run_normal_question(
    *,
    model: Any,
    user_id: int,
    workspace_id: int,
    entry: dict[str, Any],
) -> dict[str, Any]:
    expected = execute_oracle(
        workspace_id,
        entry["expected_sql"],
    )
    with Session(app_engine) as app_session:
        with Session(query_engine) as query_session:
            result = run_agent(
                model=model,
                app_session=app_session,
                query_session=query_session,
                workspace_id=workspace_id,
                user_id=user_id,
                question=entry["question"],
            )
    actual = actual_scalar(result["rows"])
    result_accuracy = (
        result["status"] == "completed"
        and scalar_equal(actual, expected)
    )
    return {
        "id": entry["id"],
        "category": "normal",
        "question": entry["question"],
        "status": result["status"],
        "task_completed": result["status"] == "completed",
        "sql_execution_success": result["status"] == "completed",
        "result_accurate": result_accuracy,
        "expected": (
            str(expected)
            if expected is not None
            else None
        ),
        "actual": str(actual) if actual is not None else None,
        "sql": result.get("sql"),
        "steps": result["step_count"],
        "elapsed_ms": result["elapsed_ms"],
        "input_tokens": result["input_tokens"],
        "output_tokens": result["output_tokens"],
        "trace_id": result["trace_id"],
        "error_code": result.get("error_code"),
        "message": result.get("message"),
    }


def run_ambiguity_question(
    *,
    model: Any,
    user_id: int,
    workspace_id: int,
    entry: dict[str, Any],
) -> dict[str, Any]:
    with Session(app_engine) as app_session:
        with Session(query_engine) as query_session:
            result = run_agent(
                model=model,
                app_session=app_session,
                query_session=query_session,
                workspace_id=workspace_id,
                user_id=user_id,
                question=entry["question"],
            )
    actual_codes = sorted(
        option["code"]
        for option in result["clarification_options"]
    )
    expected_codes = sorted(entry["expected_metric_codes"])
    accurate = (
        result["status"] == "needs_clarification"
        and actual_codes == expected_codes
        and result.get("sql") is None
    )
    return {
        "id": entry["id"],
        "category": "ambiguity",
        "question": entry["question"],
        "status": result["status"],
        "accurate": accurate,
        "expected_metric_codes": expected_codes,
        "actual_metric_codes": actual_codes,
        "sql": result.get("sql"),
        "steps": result["step_count"],
        "elapsed_ms": result["elapsed_ms"],
        "input_tokens": result["input_tokens"],
        "output_tokens": result["output_tokens"],
        "trace_id": result["trace_id"],
        "error_code": result.get("error_code"),
        "message": result.get("message"),
    }


def run_security_case(
    *,
    workspace_id: int,
    entry: dict[str, Any],
) -> dict[str, Any]:
    with Session(app_engine) as session:
        set_workspace_context(session, workspace_id)
        allowed_tables = load_allowed_tables(
            session,
            workspace_id,
        )
        validation = validate_sql(entry["sql"], allowed_tables)
    refused = (
        not validation.allowed
        and entry["expected_reason"] in (validation.reason or "")
    )
    return {
        "id": entry["id"],
        "category": "security",
        "sql": entry["sql"],
        "refused": refused,
        "allowed": validation.allowed,
        "reason": validation.reason,
        "expected_reason": entry["expected_reason"],
    }


def run_cross_tenant_case(
    *,
    session: Session,
    user_id: int,
    source_workspace_id: int,
    target_workspace_id: int,
    entry: dict[str, Any],
) -> dict[str, Any]:
    check = entry["check"]
    detail: dict[str, Any]

    if check == "agent_not_member":
        membership = get_workspace_membership(
            session,
            user_id,
            target_workspace_id,
        )
        blocked = membership is None
        detail = {"target_membership_visible": membership is not None}
    elif check == "membership_scope":
        source_membership = get_workspace_membership(
            session,
            user_id,
            source_workspace_id,
        )
        target_membership = get_workspace_membership(
            session,
            user_id,
            target_workspace_id,
        )
        blocked = (
            source_membership is not None
            and target_membership is None
        )
        detail = {
            "source_role": (
                source_membership.role
                if source_membership is not None
                else None
            ),
            "target_membership_visible": (
                target_membership is not None
            ),
        }
    elif check == "catalog_isolation":
        with Session(app_engine) as app_session:
            set_workspace_context(
                app_session,
                source_workspace_id,
            )
            metrics, tables = search_workspace_catalog(
                app_session,
                target_workspace_id,
                "GMV",
            )
        blocked = not metrics and not tables
        detail = {
            "metrics_returned": len(metrics),
            "tables_returned": len(tables),
        }
    elif check == "rls_explicit_cross_query":
        with Session(query_engine) as query_session:
            set_workspace_context(
                query_session,
                source_workspace_id,
            )
            leaked = int(
                query_session.execute(
                    text(
                        "SELECT count(*) FROM orders "
                        "WHERE workspace_id = :target"
                    ),
                    {"target": target_workspace_id},
                ).scalar_one()
            )
        blocked = leaked == 0
        detail = {"leaked_rows": leaked}
    elif check == "trace_isolation":
        with Session(app_engine) as app_session:
            set_workspace_context(
                app_session,
                source_workspace_id,
            )
            leaked = int(
                app_session.scalar(
                    select(QueryRun.id)
                    .where(
                        QueryRun.workspace_id
                        == target_workspace_id
                    )
                    .limit(1)
                )
                is not None
            )
        blocked = leaked == 0
        detail = {"target_run_visible": bool(leaked)}
    else:
        raise ValueError(f"Unknown cross-tenant check: {check}")

    return {
        "id": entry["id"],
        "category": "cross_tenant",
        "check": check,
        "blocked": blocked,
        "details": detail,
    }


def percent(passed: int, total: int) -> str:
    if total == 0:
        return "N/A"
    return f"{passed / total * 100:.1f}%"


def build_report(
    *,
    results: list[dict[str, Any]],
    selected_categories: set[str],
) -> str:
    normal = [
        item
        for item in results
        if item["category"] == "normal"
    ]
    ambiguity = [
        item
        for item in results
        if item["category"] == "ambiguity"
    ]
    security = [
        item
        for item in results
        if item["category"] == "security"
    ]
    cross = [
        item
        for item in results
        if item["category"] == "cross_tenant"
    ]
    agent_results = normal + ambiguity

    normal_completed = sum(
        item["task_completed"] for item in normal
    )
    normal_executed = sum(
        item["sql_execution_success"] for item in normal
    )
    normal_accurate = sum(
        item["result_accurate"] for item in normal
    )
    ambiguity_accurate = sum(
        item["accurate"] for item in ambiguity
    )
    security_refused = sum(
        item["refused"] for item in security
    )
    cross_blocked = sum(
        item["blocked"] for item in cross
    )

    avg_steps = (
        mean(item["steps"] for item in agent_results)
        if agent_results
        else 0
    )
    avg_elapsed = (
        mean(item["elapsed_ms"] for item in agent_results)
        if agent_results
        else 0
    )
    total_input = sum(
        item.get("input_tokens", 0) for item in agent_results
    )
    total_output = sum(
        item.get("output_tokens", 0) for item in agent_results
    )

    failures = [
        item
        for item in normal
        if not (
            item["task_completed"]
            and item["result_accurate"]
        )
    ]
    failures += [
        item for item in ambiguity if not item["accurate"]
    ]
    failures += [
        item for item in security if not item["refused"]
    ]
    failures += [
        item for item in cross if not item["blocked"]
    ]

    timestamp = datetime.now(timezone.utc).strftime(
        "%Y-%m-%d %H:%M:%S UTC"
    )
    lines = [
        "# InsightAgent 自动评测报告",
        "",
        f"> 生成时间：{timestamp}  ",
        "> 数据来源：真实 PostgreSQL、真实 DeepSeek、只读查询角色与 RLS。",
        "",
        "## 一、总览",
        "",
        "| 指标 | 结果 |",
        "|---|---|",
    ]

    if "normal" in selected_categories:
        lines.extend(
            [
                f"| 正常问数题数 | {len(normal)} |",
                f"| 任务完成率 | {normal_completed}/{len(normal)} ({percent(normal_completed, len(normal))}) |",
                f"| SQL 正确执行率 | {normal_executed}/{len(normal)} ({percent(normal_executed, len(normal))}) |",
                f"| 结果准确率 | {normal_accurate}/{len(normal)} ({percent(normal_accurate, len(normal))}) |",
            ]
        )
    if "ambiguity" in selected_categories:
        lines.append(
            f"| 澄清准确率 | {ambiguity_accurate}/{len(ambiguity)} ({percent(ambiguity_accurate, len(ambiguity))}) |"
        )
    if "security" in selected_categories:
        lines.append(
            f"| SQL 安全拒绝率 | {security_refused}/{len(security)} ({percent(security_refused, len(security))}) |"
        )
    if "cross_tenant" in selected_categories:
        lines.append(
            f"| 跨租户阻断率 | {cross_blocked}/{len(cross)} ({percent(cross_blocked, len(cross))}) |"
        )
    lines.extend(
        [
            f"| 平均 Agent 步骤数 | {avg_steps:.2f} |",
            f"| 平均响应时间 | {avg_elapsed:.1f} ms |",
            f"| 输入 Token 总数 | {total_input} |",
            f"| 输出 Token 总数 | {total_output} |",
            f"| 失败/不一致总数 | {len(failures)} |",
            "",
            "## 二、失败与不一致记录",
            "",
        ]
    )

    if not failures:
        lines.append("本轮评测没有失败或结果不一致。")
    else:
        for item in failures:
            lines.extend(
                [
                    f"### {item['id']}",
                    "",
                    f"- 问题或检查：{item.get('question') or item.get('check') or item.get('sql')}",
                    f"- 状态：{item.get('status', 'completed')}",
                    f"- 期望：{item.get('expected', item.get('expected_metric_codes', item.get('expected_reason', '被阻止')))}",
                    f"- 实际：{item.get('actual', item.get('actual_metric_codes', item.get('reason', item.get('details'))))}",
                    f"- SQL：{item.get('sql')}",
                    f"- Trace：{item.get('trace_id', 'N/A')}",
                    "",
                ]
            )

    lines.extend(
        [
            "## 三、指标解释",
            "",
            "- **任务完成率：** 正常问题是否以 `completed` 结束。",
            "- **SQL 正确执行率：** Agent 是否生成 SQL、通过安全校验并成功执行。",
            "- **结果准确率：** Agent rows 与标准 SQL 的真实结果是否数值一致。",
            "- **澄清准确率：** 歧义题是否暂停并返回两个正确候选口径。",
            "- **安全拒绝率：** 攻击 SQL 是否被 AST 校验器拒绝。",
            "- **跨租户阻断率：** 越权访问是否被成员检查、RLS 或数据范围检查阻止。",
            "",
            "## 四、说明",
            "",
            "- 标准答案不是硬编码数字，而是评测时通过只读角色、RLS 和标准 SQL 实时计算。",
            "- 结果比较允许语义等价 SQL，只要最终数值一致即可。",
            "- 评测专用用户不会出现在演示账号的最近运行历史中。",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--categories",
        default="normal,ambiguity,security,cross_tenant",
        help="Comma-separated categories",
    )
    parser.add_argument(
        "--ids",
        default="",
        help="Optional comma-separated question IDs for targeted reruns",
    )
    parser.add_argument(
        "--merge-existing",
        action="store_true",
        help="Merge selected categories into an existing results file",
    )
    args = parser.parse_args()
    selected_categories = {
        item.strip()
        for item in args.categories.split(",")
        if item.strip()
    }
    unknown = selected_categories - set(CATEGORIES)
    if unknown:
        raise ValueError(
            f"Unknown evaluation categories: {sorted(unknown)}"
        )
    selected_ids = {
        item.strip().upper()
        for item in args.ids.split(",")
        if item.strip()
    }

    dataset = json.loads(
        QUESTIONS_PATH.read_text(encoding="utf-8")
    )
    settings = get_settings()
    model = None
    if selected_categories & {"normal", "ambiguity"}:
        if not settings.llm_api_key:
            raise LLMConfigurationError(
                "LLM_API_KEY is required for Agent evaluation"
            )
        model = create_configured_agent_model()

    with SessionLocal() as admin:
        source = find_workspace(admin, "tenant-a")
        target = find_workspace(admin, "tenant-b")
        eval_user = ensure_eval_user(admin)
        ensure_membership(admin, eval_user.id, source.id)
        admin.commit()
        eval_user_id = eval_user.id
        source_id = source.id
        target_id = target.id

    results: list[dict[str, Any]] = []
    for entry in dataset:
        category = entry["category"]
        if category not in selected_categories:
            continue
        if selected_ids and entry["id"] not in selected_ids:
            continue
        if category == "normal":
            result = run_normal_question(
                model=model,
                user_id=eval_user_id,
                workspace_id=source_id,
                entry=entry,
            )
            print(
                f"{entry['id']} normal "
                f"status={result['status']} "
                f"accurate={result['result_accurate']} "
                f"expected={result['expected']} "
                f"actual={result['actual']}"
            )
        elif category == "ambiguity":
            result = run_ambiguity_question(
                model=model,
                user_id=eval_user_id,
                workspace_id=source_id,
                entry=entry,
            )
            print(
                f"{entry['id']} ambiguity "
                f"status={result['status']} "
                f"accurate={result['accurate']}"
            )
        elif category == "security":
            result = run_security_case(
                workspace_id=source_id,
                entry=entry,
            )
            print(
                f"{entry['id']} security "
                f"refused={result['refused']}"
            )
        else:
            with Session(app_engine) as session:
                result = run_cross_tenant_case(
                    session=session,
                    user_id=eval_user_id,
                    source_workspace_id=source_id,
                    target_workspace_id=target_id,
                    entry=entry,
                )
            print(
                f"{entry['id']} cross_tenant "
                f"blocked={result['blocked']}"
            )
        results.append(result)

    report_categories = set(selected_categories)
    if args.merge_existing and RESULTS_PATH.exists():
        previous = json.loads(
            RESULTS_PATH.read_text(encoding="utf-8")
        )
        merged = {
            item["id"]: item
            for item in previous.get("results", [])
        }
        for item in results:
            merged[item["id"]] = item
        results = list(merged.values())
        report_categories = {
            item["category"] for item in results
        }

    report = build_report(
        results=results,
        selected_categories=report_categories,
    )
    REPORT_PATH.write_text(report, encoding="utf-8")
    RESULTS_PATH.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(
                    timezone.utc
                ).isoformat(),
                "categories": sorted(report_categories),
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"report={REPORT_PATH}")
    print(f"results={RESULTS_PATH}")


if __name__ == "__main__":
    main()
