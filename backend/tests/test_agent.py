import json
from collections import deque
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.api.agent import get_agent_model
from app.db.base import Base
from app.db.session import get_db, get_query_db
from app.main import app
from app.models.business import (
    Customer,
    Order,
    Region,
)
from app.models.run import AgentStep, QueryRun
from app.services.agent_model import AgentModelError, ModelResult
from app.services import agent_service
from app.services.catalog_seed_service import seed_workspace_catalog


ROOT = Path(__file__).resolve().parents[2]
with (ROOT / "data" / "catalog" / "business_catalog.json").open(
    encoding="utf-8"
) as catalog_file:
    BUSINESS_CATALOG = json.load(catalog_file)
with (ROOT / "data" / "catalog" / "metrics.json").open(
    encoding="utf-8"
) as metrics_file:
    METRICS = json.load(metrics_file)


class FakeAgentModel:
    """可预测的测试模型，不访问真实 API。"""

    def __init__(
        self,
        sql_responses: list[str] | None = None,
        *,
        answer: str = "数据库返回的 GMV 为 80.00 元。",
        fail_generation: bool = False,
        fail_answer: bool = False,
        sql_input_tokens: int = 100,
        sql_output_tokens: int = 20,
        answer_input_tokens: int = 80,
        answer_output_tokens: int = 20,
    ):
        self.sql_responses = deque(sql_responses or [])
        self.answer = answer
        self.fail_generation = fail_generation
        self.fail_answer = fail_answer
        self.sql_input_tokens = sql_input_tokens
        self.sql_output_tokens = sql_output_tokens
        self.answer_input_tokens = answer_input_tokens
        self.answer_output_tokens = answer_output_tokens
        self.sql_calls: list[dict[str, Any]] = []
        self.answer_calls: list[dict[str, Any]] = []

    def generate_sql(
        self,
        *,
        question: str,
        catalog_context: dict[str, Any],
        selected_metric_code: str | None,
        previous_sql: str | None,
        previous_error: str | None,
    ) -> ModelResult:
        self.sql_calls.append(
            {
                "question": question,
                "catalog_context": catalog_context,
                "selected_metric_code": selected_metric_code,
                "previous_sql": previous_sql,
                "previous_error": previous_error,
            }
        )
        if self.fail_generation:
            raise AgentModelError("fake generation error")
        if not self.sql_responses:
            raise AssertionError("Fake model has no SQL response")
        return ModelResult(
            text=self.sql_responses.popleft(),
            input_tokens=self.sql_input_tokens,
            output_tokens=self.sql_output_tokens,
        )

    def generate_answer(
        self,
        *,
        question: str,
        sql: str,
        columns: list[str],
        rows: list[dict[str, Any]],
    ) -> ModelResult:
        self.answer_calls.append(
            {
                "question": question,
                "sql": sql,
                "columns": columns,
                "rows": rows,
            }
        )
        if self.fail_answer:
            raise AgentModelError("fake answer error")
        return ModelResult(
            text=self.answer,
            input_tokens=self.answer_input_tokens,
            output_tokens=self.answer_output_tokens,
        )


@pytest.fixture
def agent_env():
    """独立内存数据库、Fake 模型容器和 TestClient。"""
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    testing_session = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    model_holder: dict[str, FakeAgentModel | None] = {
        "model": None
    }

    def override_get_db():
        with testing_session() as session:
            yield session

    def override_get_model():
        return model_holder["model"]

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_query_db] = override_get_db
    app.dependency_overrides[get_agent_model] = override_get_model

    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client, testing_session, model_holder
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def register_and_login(
    client: TestClient,
    email: str,
) -> dict[str, str]:
    password = "TestPass123!"
    register = client.post(
        "/api/auth/register",
        json={"email": email, "password": password},
    )
    assert register.status_code == 201
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    return {
        "Authorization": f"Bearer {login.json()['access_token']}",
    }


def create_workspace(
    client: TestClient,
    testing_session,
    headers: dict[str, str],
) -> int:
    response = client.post(
        "/api/workspaces",
        headers=headers,
        json={
            "name": "Agent 测试公司",
            "slug": "agent-test-company",
        },
    )
    assert response.status_code == 201
    workspace_id = response.json()["id"]

    with testing_session() as session:
        seed_workspace_catalog(
            session,
            workspace_id,
            BUSINESS_CATALOG,
            METRICS,
        )
        region = Region(
            workspace_id=workspace_id,
            region_code="R-TEST",
            name="测试地区",
        )
        session.add(region)
        session.flush()
        customer = Customer(
            workspace_id=workspace_id,
            region_id=region.id,
            customer_code="C-TEST",
            customer_name="测试客户",
            province="山东",
        )
        session.add(customer)
        session.flush()
        now = datetime.now(timezone.utc)
        session.add(
            Order(
                workspace_id=workspace_id,
                customer_id=customer.id,
                region_id=region.id,
                order_code="O-TEST",
                order_amount=Decimal("100.00"),
                paid_amount=Decimal("80.00"),
                status="paid",
                created_at=now,
                paid_at=now,
            )
        )
        session.commit()

    return workspace_id


def run_agent_request(
    client: TestClient,
    headers: dict[str, str],
    workspace_id: int,
    question: str,
    selected_metric_code: str | None = None,
    thread_id: str | None = None,
):
    return client.post(
        f"/api/workspaces/{workspace_id}/agent/run",
        headers=headers,
        json={
            "question": question,
            "selected_metric_code": selected_metric_code,
            "thread_id": thread_id,
        },
    )


def test_agent_runs_full_graph_and_persists_trace(agent_env):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    model = FakeAgentModel(
        [
            "SELECT paid_amount AS gmv "
            "FROM orders WHERE status = 'paid'"
        ],
        answer="当前工作空间已支付订单的 GMV 为 80.00 元。",
    )
    model_holder["model"] = model

    response = run_agent_request(
        client,
        headers,
        workspace_id,
        "GMV 是多少？",
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "completed"
    assert data["answer"] == (
        "当前工作空间已支付订单的 GMV 为 80.00 元。"
    )
    assert str(data["rows"][0]["gmv"]) in {"80", "80.00"}
    assert data["row_count"] == 1
    assert data["input_tokens"] == 180
    assert data["output_tokens"] == 40
    assert data["catalog_context"]["metrics"][0]["code"] == "gmv"
    assert data["catalog_context"]["tables"][0][
        "table_name"
    ] == "orders"
    assert data["sql"].endswith("LIMIT 100")
    assert data["stop_reason"] == "answer_generated"
    assert data["agent_step_count"] == 4
    assert [
        step["node_name"] for step in data["steps"]
    ] == [
        "search_catalog",
        "generate_sql",
        "validate_sql",
        "execute_sql",
        "generate_answer",
    ]
    assert len(model.answer_calls) == 1
    assert str(
        model.answer_calls[0]["rows"][0]["gmv"]
    ) in {"80", "80.00"}

    with testing_session() as session:
        run = session.get(QueryRun, data["run_id"])
        assert run is not None
        assert run.trace_id == data["trace_id"]
        assert run.thread_id == data["thread_id"]
        assert run.status == "completed"
        assert run.input_tokens == 180
        assert run.output_tokens == 40
        steps = list(
            session.scalars(
                select(AgentStep)
                .where(AgentStep.run_id == run.id)
                .order_by(AgentStep.step_no)
            ).all()
        )
        assert len(steps) == 5
        assert steps[0].node_name == "search_catalog"
        assert steps[-1].node_name == "generate_answer"


def test_global_ask_endpoint_runs_same_graph(agent_env):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    model_holder["model"] = FakeAgentModel(
        [
            "SELECT paid_amount AS gmv "
            "FROM orders WHERE status = 'paid'"
        ],
        answer="支付销售额为 80.00 元。",
    )

    response = client.post(
        "/api/ask",
        headers=headers,
        json={
            "workspace_id": workspace_id,
            "question": "GMV 是多少？",
            "selected_metric_code": None,
            "thread_id": None,
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "completed"
    assert data["answer"] == "支付销售额为 80.00 元。"
    assert data["row_count"] == 1


def test_global_ask_enforces_workspace_permissions(agent_env):
    client, testing_session, model_holder = agent_env
    owner_headers = register_and_login(client, "owner@example.com")
    viewer_headers = register_and_login(client, "viewer@example.com")
    outsider_headers = register_and_login(
        client,
        "outsider@example.com",
    )
    workspace_id = create_workspace(
        client,
        testing_session,
        owner_headers,
    )
    added = client.post(
        f"/api/workspaces/{workspace_id}/members",
        headers=owner_headers,
        json={
            "email": "viewer@example.com",
            "role": "viewer",
        },
    )
    assert added.status_code == 201
    model_holder["model"] = FakeAgentModel([])
    payload = {
        "workspace_id": workspace_id,
        "question": "GMV 是多少？",
        "selected_metric_code": None,
        "thread_id": None,
    }

    viewer_response = client.post(
        "/api/ask",
        headers=viewer_headers,
        json=payload,
    )
    outsider_response = client.post(
        "/api/ask",
        headers=outsider_headers,
        json=payload,
    )

    assert viewer_response.status_code == 403
    assert outsider_response.status_code == 404


def test_sales_ambiguity_pauses_without_calling_model(agent_env):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    model = FakeAgentModel([])
    model_holder["model"] = model

    response = run_agent_request(
        client,
        headers,
        workspace_id,
        "销售额是多少？",
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "needs_clarification"
    assert data["stop_reason"] == "clarification_required"
    assert {
        option["code"]
        for option in data["clarification_options"]
    } == {
        "order_sales_amount",
        "paid_sales_amount",
    }
    assert data["sql"] is None
    assert model.sql_calls == []


def test_selected_metric_resumes_and_filters_catalog(agent_env):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    model = FakeAgentModel(
        [
            "SELECT paid_amount AS gmv "
            "FROM orders WHERE status = 'paid'"
        ],
        answer="支付销售额为 80.00 元。",
    )
    model_holder["model"] = model

    response = run_agent_request(
        client,
        headers,
        workspace_id,
        "销售额是多少？",
        selected_metric_code="paid_sales_amount",
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "completed"
    assert data["answer"] == "支付销售额为 80.00 元。"
    assert [
        metric["code"]
        for metric in model.sql_calls[0][
            "catalog_context"
        ]["metrics"]
    ] == ["paid_sales_amount"]


def test_thread_id_links_clarification_and_resumed_run(agent_env):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    thread_id = str(uuid4())
    model = FakeAgentModel(
        [
            "SELECT SUM(paid_amount) AS gmv "
            "FROM orders WHERE status = 'paid'"
        ],
        answer="支付销售额为 80.00 元。",
    )
    model_holder["model"] = model

    clarification = run_agent_request(
        client,
        headers,
        workspace_id,
        "销售额是多少？",
        thread_id=thread_id,
    )
    resumed = run_agent_request(
        client,
        headers,
        workspace_id,
        "销售额是多少？",
        selected_metric_code="paid_sales_amount",
        thread_id=thread_id,
    )

    assert clarification.status_code == 200
    assert clarification.json()["status"] == "needs_clarification"
    assert clarification.json()["thread_id"] == thread_id
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "completed"
    assert resumed.json()["thread_id"] == thread_id

    with testing_session() as session:
        runs = list(
            session.scalars(
                select(QueryRun)
                .where(QueryRun.thread_id == thread_id)
                .order_by(QueryRun.id)
            ).all()
        )
        assert [run.status for run in runs] == [
            "needs_clarification",
            "completed",
        ]
        assert runs[0].trace_id != runs[1].trace_id


def test_invalid_thread_id_is_rejected(agent_env):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    model_holder["model"] = FakeAgentModel([])

    response = run_agent_request(
        client,
        headers,
        workspace_id,
        "GMV 是多少？",
        thread_id="not-a-uuid",
    )

    assert response.status_code == 422


def test_run_trace_endpoint_returns_steps(agent_env):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    model = FakeAgentModel(
        [
            "SELECT paid_amount AS gmv "
            "FROM orders WHERE status = 'paid'"
        ]
    )
    model_holder["model"] = model
    agent_response = run_agent_request(
        client,
        headers,
        workspace_id,
        "GMV 是多少？",
    )
    trace_id = agent_response.json()["trace_id"]

    trace_response = client.get(
        f"/api/runs/{trace_id}",
        headers=headers,
    )

    assert trace_response.status_code == 200
    trace = trace_response.json()
    assert trace["trace_id"] == trace_id
    assert trace["thread_id"] == agent_response.json()["thread_id"]
    assert trace["status"] == "completed"
    assert trace["answer"] == agent_response.json()["answer"]
    assert len(trace["steps"]) == 5
    assert trace["steps"][0]["node_name"] == "search_catalog"
    assert trace["steps"][-1]["node_name"] == "generate_answer"


def test_run_history_returns_only_current_users_recent_runs(agent_env):
    client, testing_session, model_holder = agent_env
    owner_headers = register_and_login(client, "owner@example.com")
    other_headers = register_and_login(client, "other@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        owner_headers,
    )
    model = FakeAgentModel(
        [
            "SELECT paid_amount AS gmv "
            "FROM orders WHERE status = 'paid'"
        ]
    )
    model_holder["model"] = model
    completed = run_agent_request(
        client,
        owner_headers,
        workspace_id,
        "GMV 是多少？",
    )
    clarification = run_agent_request(
        client,
        owner_headers,
        workspace_id,
        "销售额是多少？",
    )

    history = client.get(
        "/api/runs?limit=10",
        headers=owner_headers,
    )
    other_history = client.get(
        "/api/runs?limit=10",
        headers=other_headers,
    )

    assert history.status_code == 200
    items = history.json()
    assert len(items) == 2
    assert {
        item["trace_id"] for item in items
    } == {
        completed.json()["trace_id"],
        clarification.json()["trace_id"],
    }
    assert {
        item["status"] for item in items
    } == {"completed", "needs_clarification"}
    assert other_history.status_code == 200
    assert other_history.json() == []


def test_run_trace_is_hidden_from_other_users(agent_env):
    client, testing_session, model_holder = agent_env
    owner_headers = register_and_login(client, "owner@example.com")
    viewer_headers = register_and_login(client, "viewer@example.com")
    outsider_headers = register_and_login(
        client,
        "outsider@example.com",
    )
    workspace_id = create_workspace(
        client,
        testing_session,
        owner_headers,
    )
    added = client.post(
        f"/api/workspaces/{workspace_id}/members",
        headers=owner_headers,
        json={
            "email": "viewer@example.com",
            "role": "viewer",
        },
    )
    assert added.status_code == 201
    model_holder["model"] = FakeAgentModel(
        ["SELECT paid_amount AS gmv FROM orders"]
    )
    agent_response = run_agent_request(
        client,
        owner_headers,
        workspace_id,
        "GMV 是多少？",
    )
    trace_id = agent_response.json()["trace_id"]

    viewer_response = client.get(
        f"/api/runs/{trace_id}",
        headers=viewer_headers,
    )
    outsider_response = client.get(
        f"/api/runs/{trace_id}",
        headers=outsider_headers,
    )

    assert viewer_response.status_code == 404
    assert outsider_response.status_code == 404


def test_invalid_sql_is_repaired_once(agent_env):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    model = FakeAgentModel(
        [
            "DROP TABLE orders",
            "SELECT SUM(paid_amount) AS gmv "
            "FROM orders WHERE status = 'paid'",
        ]
    )
    model_holder["model"] = model

    response = run_agent_request(
        client,
        headers,
        workspace_id,
        "GMV 是多少？",
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "completed"
    assert len(model.sql_calls) == 2
    assert model.sql_calls[1]["previous_error"] == (
        "Only SELECT queries are allowed"
    )
    assert sum(
        step["node_name"] == "generate_sql"
        for step in data["steps"]
    ) == 2


def test_sql_repairs_stop_after_two_attempts(agent_env):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    model = FakeAgentModel(
        [
            "DROP TABLE orders",
            "DROP TABLE orders",
            "DROP TABLE orders",
        ]
    )
    model_holder["model"] = model

    response = run_agent_request(
        client,
        headers,
        workspace_id,
        "GMV 是多少？",
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "failed"
    assert data["error_code"] == "sql_validation_failed"
    assert len(model.sql_calls) == 3
    assert data["row_count"] == 0


def test_repairable_database_error_can_be_repaired(
    agent_env,
    monkeypatch,
):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    model = FakeAgentModel(
        [
            "SELECT id FROM orders",
            "SELECT id FROM orders",
        ]
    )
    model_holder["model"] = model
    execution_count = {"value": 0}

    def fake_execute(**kwargs):
        execution_count["value"] += 1
        if execution_count["value"] == 1:
            return {
                "success": False,
                "status": "error",
                "columns": [],
                "rows": [],
                "row_count": 0,
                "elapsed_ms": 1,
                "error_code": "undefined_column",
                "message": "A referenced column does not exist",
                "audit_id": 1,
            }
        return {
            "success": True,
            "status": "success",
            "columns": ["id"],
            "rows": [{"id": 1}],
            "row_count": 1,
            "elapsed_ms": 1,
            "error_code": None,
            "message": None,
            "audit_id": 2,
        }

    monkeypatch.setattr(
        agent_service,
        "execute_validated_sql",
        fake_execute,
    )

    response = run_agent_request(
        client,
        headers,
        workspace_id,
        "GMV 是多少？",
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "completed"
    assert len(model.sql_calls) == 2
    assert "undefined_column" in model.sql_calls[1][
        "previous_error"
    ]


def test_query_timeout_stops_without_repair(agent_env, monkeypatch):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    model = FakeAgentModel(["SELECT id FROM orders"])
    model_holder["model"] = model
    monkeypatch.setattr(
        agent_service,
        "execute_validated_sql",
        lambda **kwargs: {
            "success": False,
            "status": "error",
            "columns": [],
            "rows": [],
            "row_count": 0,
            "elapsed_ms": 3000,
            "error_code": "query_timeout",
            "message": "Query exceeded the database time limit",
            "audit_id": 1,
        },
    )

    response = run_agent_request(
        client,
        headers,
        workspace_id,
        "GMV 是多少？",
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "failed"
    assert data["error_code"] == "query_timeout"
    assert len(model.sql_calls) == 1


def test_unmatched_question_returns_no_results_without_model(agent_env):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    model = FakeAgentModel([])
    model_holder["model"] = model

    response = run_agent_request(
        client,
        headers,
        workspace_id,
        "火星天气怎么样？",
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "no_results"
    assert data["stop_reason"] == "no_catalog_matches"
    assert "没有找到" in data["answer"]
    assert model.sql_calls == []


def test_answer_generation_failure_returns_database_rows_fallback(
    agent_env,
):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    model = FakeAgentModel(
        [
            "SELECT SUM(paid_amount) AS gmv "
            "FROM orders WHERE status = 'paid'"
        ],
        fail_answer=True,
    )
    model_holder["model"] = model

    response = run_agent_request(
        client,
        headers,
        workspace_id,
        "GMV 是多少？",
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "completed"
    assert data["stop_reason"] == "answer_fallback"
    assert str(data["rows"][0]["gmv"]) in {"80", "80.00"}
    assert "详细结果请查看 rows 字段" in data["answer"]


def test_model_generation_failure_is_structured(agent_env):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    model = FakeAgentModel(fail_generation=True)
    model_holder["model"] = model

    response = run_agent_request(
        client,
        headers,
        workspace_id,
        "GMV 是多少？",
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "failed"
    assert data["error_code"] == "llm_error"
    assert data["message"] == "The model failed to generate SQL"


def test_excessive_model_tokens_stop_before_sql_execution(agent_env):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    model = FakeAgentModel(
        [
            "SELECT paid_amount AS gmv "
            "FROM orders WHERE status = 'paid'"
        ],
        sql_input_tokens=12_001,
        sql_output_tokens=100,
    )
    model_holder["model"] = model

    response = run_agent_request(
        client,
        headers,
        workspace_id,
        "GMV 是多少？",
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "failed"
    assert data["error_code"] == "token_budget_exhausted"
    assert data["rows"] == []
    assert data["row_count"] == 0
    assert data["input_tokens"] == 12_001
    assert data["output_tokens"] == 100
    assert model.answer_calls == []


def test_token_budget_skips_answer_model_and_returns_rows(agent_env):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )
    model = FakeAgentModel(
        [
            "SELECT paid_amount AS gmv "
            "FROM orders WHERE status = 'paid'"
        ],
        sql_input_tokens=6_000,
        sql_output_tokens=6_000,
    )
    model_holder["model"] = model

    response = run_agent_request(
        client,
        headers,
        workspace_id,
        "GMV 是多少？",
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "completed"
    assert data["stop_reason"] == "token_budget_exhausted"
    assert data["row_count"] == 1
    assert "详细结果请查看 rows 字段" in data["answer"]
    assert model.answer_calls == []


def test_unexpected_graph_error_still_persists_failure_trace(agent_env):
    client, testing_session, model_holder = agent_env
    headers = register_and_login(client, "owner@example.com")
    workspace_id = create_workspace(
        client,
        testing_session,
        headers,
    )

    class BrokenModel(FakeAgentModel):
        def generate_sql(self, **kwargs):
            raise RuntimeError("unexpected fake failure")

    model_holder["model"] = BrokenModel()

    response = run_agent_request(
        client,
        headers,
        workspace_id,
        "GMV 是多少？",
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "failed"
    assert data["error_code"] == "agent_internal_error"
    assert "unexpected fake failure" not in data["message"]

    with testing_session() as session:
        run = session.get(QueryRun, data["run_id"])
        assert run is not None
        assert run.status == "failed"


def test_viewer_cannot_run_agent_and_outsider_gets_404(agent_env):
    client, testing_session, model_holder = agent_env
    owner_headers = register_and_login(client, "owner@example.com")
    viewer_headers = register_and_login(client, "viewer@example.com")
    outsider_headers = register_and_login(
        client,
        "outsider@example.com",
    )
    workspace_id = create_workspace(
        client,
        testing_session,
        owner_headers,
    )
    added = client.post(
        f"/api/workspaces/{workspace_id}/members",
        headers=owner_headers,
        json={
            "email": "viewer@example.com",
            "role": "viewer",
        },
    )
    assert added.status_code == 201
    model_holder["model"] = FakeAgentModel([])

    viewer_response = run_agent_request(
        client,
        viewer_headers,
        workspace_id,
        "GMV 是多少？",
    )
    outsider_response = run_agent_request(
        client,
        outsider_headers,
        workspace_id,
        "GMV 是多少？",
    )

    assert viewer_response.status_code == 403
    assert outsider_response.status_code == 404
