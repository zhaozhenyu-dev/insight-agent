from __future__ import annotations

from contextvars import ContextVar, Token
from uuid import uuid4


request_id_var: ContextVar[str | None] = ContextVar(
    "request_id",
    default=None,
)
trace_id_var: ContextVar[str | None] = ContextVar(
    "trace_id",
    default=None,
)


def reset_request_context(request_id: str | None = None) -> tuple[
    Token[str | None],
    Token[str | None],
]:
    """为当前请求设置新的关联上下文。"""
    return (
        request_id_var.set(request_id or str(uuid4())),
        trace_id_var.set(None),
    )


def restore_request_context(
    tokens: tuple[Token[str | None], Token[str | None]],
) -> None:
    request_id_var.reset(tokens[0])
    trace_id_var.reset(tokens[1])


def set_trace_id(trace_id: str) -> None:
    trace_id_var.set(trace_id)
