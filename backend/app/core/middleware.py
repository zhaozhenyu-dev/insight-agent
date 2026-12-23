from __future__ import annotations

import logging
from time import perf_counter

from fastapi import Request, Response

from app.core.context import (
    request_id_var,
    restore_request_context,
    reset_request_context,
    trace_id_var,
)
from app.core.metrics import (
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
)


access_logger = logging.getLogger("insight_agent.access")


async def request_context_middleware(
    request: Request,
    call_next,
) -> Response:
    """记录 HTTP 耗时、Prometheus 指标和结构化访问日志。"""
    tokens = reset_request_context()
    started = perf_counter()

    try:
        response = await call_next(request)
    except Exception:
        duration = perf_counter() - started
        route = request.url.path
        HTTP_REQUESTS_TOTAL.labels(
            method=request.method,
            route=route,
            status="500",
        ).inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(
            method=request.method,
            route=route,
        ).observe(duration)
        access_logger.exception(
            "http_request_failed",
            extra={
                "event": "http_request_failed",
                "http_method": request.method,
                "http_route": route,
                "status_code": 500,
                "duration_ms": round(duration * 1000, 2),
            },
        )
        raise
    finally:
        if "response" not in locals():
            restore_request_context(tokens)

    duration = perf_counter() - started
    route_object = request.scope.get("route")
    route = getattr(route_object, "path", request.url.path)
    HTTP_REQUESTS_TOTAL.labels(
        method=request.method,
        route=route,
        status=str(response.status_code),
    ).inc()
    HTTP_REQUEST_DURATION_SECONDS.labels(
        method=request.method,
        route=route,
    ).observe(duration)
    access_logger.info(
        "http_request_completed",
        extra={
            "event": "http_request_completed",
            "http_method": request.method,
            "http_route": route,
            "status_code": response.status_code,
            "duration_ms": round(duration * 1000, 2),
            "request_id": request_id_var.get(),
            "trace_id": trace_id_var.get(),
        },
    )
    restore_request_context(tokens)
    return response
