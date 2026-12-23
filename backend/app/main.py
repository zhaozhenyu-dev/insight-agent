from __future__ import annotations

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.api.agent import (
    compat_router as ask_router,
    router as agent_router,
)
from app.api.auth import router as auth_router
from app.api.catalog import router as catalog_router
from app.api.runs import router as runs_router
from app.api.sql import router as sql_router
from app.api.workspaces import router as workspaces_router
from app.core.logging import configure_json_logging
from app.core.middleware import request_context_middleware
from app.db.session import check_database_health


configure_json_logging()

app = FastAPI(
    title="InsightAgent",
    version="0.1.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.middleware("http")(request_context_middleware)
app.include_router(auth_router)
app.include_router(workspaces_router)
app.include_router(catalog_router)
app.include_router(sql_router)
app.include_router(agent_router)
app.include_router(ask_router)
app.include_router(runs_router)


@app.get("/health")
def health() -> dict[str, str]:
    """检查 FastAPI 进程是否存活。"""
    return {
        "status": "ok",
        "service": "insight-agent",
    }


@app.get("/ready")
def ready():
    """检查 PostgreSQL 是否可连接。"""
    if not check_database_health():
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "code": "database_unavailable",
                "message": "PostgreSQL is not available",
            },
        )

    return {
        "status": "ready",
        "service": "insight-agent",
    }


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    """暴露 Prometheus 抓取指标。"""
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )
