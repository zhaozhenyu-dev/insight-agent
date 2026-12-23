import json
import logging

from fastapi.testclient import TestClient

from app.core.context import (
    restore_request_context,
    reset_request_context,
    set_trace_id,
)
from app.core.logging import JsonFormatter
from app.core.middleware import access_logger
from app.main import app


def test_json_formatter_includes_context_and_event_fields():
    tokens = reset_request_context("request-test")
    set_trace_id("trace-test")
    try:
        record = logging.LogRecord(
            name="insight_agent.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="agent_run_completed",
            args=(),
            exc_info=None,
        )
        record.event = "agent_run_completed"
        record.run_status = "completed"
        record.elapsed_ms = 12.5

        payload = json.loads(
            JsonFormatter().format(record)
        )
    finally:
        restore_request_context(tokens)

    assert payload["service"] == "insight-agent"
    assert payload["message"] == "agent_run_completed"
    assert payload["request_id"] == "request-test"
    assert payload["trace_id"] == "trace-test"
    assert payload["event"] == "agent_run_completed"
    assert payload["run_status"] == "completed"


def test_http_middleware_logs_request_context():
    records: list[logging.LogRecord] = []

    class CaptureHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    handler = CaptureHandler()
    access_logger.addHandler(handler)
    try:
        with TestClient(app) as client:
            response = client.get("/health")
    finally:
        access_logger.removeHandler(handler)

    assert response.status_code == 200
    request_record = next(
        record
        for record in records
        if getattr(record, "event", None)
        == "http_request_completed"
    )
    assert request_record.http_method == "GET"
    assert request_record.http_route == "/health"
    assert request_record.status_code == 200
    assert request_record.request_id
    assert request_record.duration_ms >= 0


def test_prometheus_metrics_endpoint_exposes_application_metrics():
    with TestClient(app) as client:
        health = client.get("/health")
        response = client.get("/metrics")

    assert health.status_code == 200
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "text/plain"
    )
    body = response.text
    assert "insight_agent_http_requests_total" in body
    assert "insight_agent_http_request_duration_seconds" in body
    assert "insight_agent_runs_total" in body
    assert "insight_agent_tokens_total" in body
    assert "insight_agent_sql_executions_total" in body
    assert (
        'route="/health",status="200"' in body
    )
