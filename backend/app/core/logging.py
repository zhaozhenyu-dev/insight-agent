from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

from app.core.context import request_id_var, trace_id_var


STANDARD_RECORD_FIELDS = frozenset(
    logging.LogRecord(
        name="",
        level=0,
        pathname="",
        lineno=0,
        msg="",
        args=(),
        exc_info=None,
    ).__dict__
)


class JsonFormatter(logging.Formatter):
    """将应用日志转换为一行一个的 JSON。"""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "service": "insight-agent",
        }
        if request_id_var.get() is not None:
            payload["request_id"] = request_id_var.get()
        if trace_id_var.get() is not None:
            payload["trace_id"] = trace_id_var.get()

        for key, value in record.__dict__.items():
            if (
                key not in STANDARD_RECORD_FIELDS
                and key not in {"message", "asctime"}
                and not key.startswith("_")
            ):
                payload[key] = value

        if record.exc_info:
            payload["exception"] = self.formatException(
                record.exc_info
            )
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_json_logging() -> None:
    """配置应用日志为 JSON，并避免重复添加 Handler。"""
    logger = logging.getLogger("insight_agent")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if any(
        getattr(handler, "_insight_agent_json", False)
        for handler in logger.handlers
    ):
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler._insight_agent_json = True
    logger.addHandler(handler)
