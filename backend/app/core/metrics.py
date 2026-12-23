from __future__ import annotations

from prometheus_client import Counter, Histogram


HTTP_REQUESTS_TOTAL = Counter(
    "insight_agent_http_requests_total",
    "Total HTTP requests handled by InsightAgent",
    ("method", "route", "status"),
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "insight_agent_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ("method", "route"),
)

AGENT_RUNS_TOTAL = Counter(
    "insight_agent_runs_total",
    "Total controlled Agent runs",
    ("status", "stop_reason"),
)

AGENT_RUN_DURATION_SECONDS = Histogram(
    "insight_agent_run_duration_seconds",
    "Controlled Agent end-to-end latency in seconds",
)

AGENT_TOKENS_TOTAL = Counter(
    "insight_agent_tokens_total",
    "Model tokens consumed by Agent runs",
    ("direction",),
)

SQL_EXECUTIONS_TOTAL = Counter(
    "insight_agent_sql_executions_total",
    "SQL executions after validation",
    ("status", "error_code"),
)
