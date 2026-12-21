from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.responses import JSONResponse

# 创建 FastAPI 应用，title 和 version 会显示在 /docs 接口文档中
app = FastAPI(
    title="InsightAgent",
    version="0.1.0",
)


@app.get("/health")
def health() -> dict[str, str]:
    # 健康检查：只证明后端进程可以正常响应
    return {
        "status": "ok",
        "service": "insight-agent",
    }


@app.get("/ready")
def ready():
    # 就绪检查：数据库地址不存在时，暂时返回 503
    if not os.getenv("DATABASE_URL"):
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "code": "database_not_configured",
                "message": "DATABASE_URL is not configured",
            },
        )

    return {
        "status": "ready",
        "service": "insight-agent",
    }