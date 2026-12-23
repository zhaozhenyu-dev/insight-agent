from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from app.core.config import get_settings


class AgentModelError(Exception):
    """模型调用失败或返回了不可用结果。"""


class LLMConfigurationError(AgentModelError):
    """尚未配置可用的大模型接口。"""


class SqlDraft(BaseModel):
    """模型通过结构化输出返回的一条 SQL。"""

    sql: str = Field(
        description=(
            "One safe PostgreSQL SELECT statement using only the "
            "provided catalog tables and columns"
        )
    )


class AnswerDraft(BaseModel):
    """模型根据真实查询结果生成的中文回答。"""

    answer: str = Field(
        description=(
            "A concise Chinese answer using only the provided database rows"
        )
    )


@dataclass(frozen=True)
class ModelResult:
    """模型文本结果及本次调用 Token 用量。"""

    text: str
    input_tokens: int = 0
    output_tokens: int = 0


class AgentModel(Protocol):
    """InsightAgent 所需的最小模型能力。"""

    def generate_sql(
        self,
        *,
        question: str,
        catalog_context: dict[str, Any],
        selected_metric_code: str | None,
        previous_sql: str | None,
        previous_error: str | None,
    ) -> ModelResult:
        """根据问题与目录生成一条 PostgreSQL 查询。"""

    def generate_answer(
        self,
        *,
        question: str,
        sql: str,
        columns: list[str],
        rows: list[dict[str, Any]],
    ) -> ModelResult:
        """根据数据库真实结果生成中文回答。"""


def _extract_usage(raw_message: Any) -> tuple[int, int]:
    """兼容 LangChain 标准化 usage_metadata 与供应商 token_usage。"""
    usage = getattr(raw_message, "usage_metadata", None) or {}
    if not usage:
        metadata = (
            getattr(raw_message, "response_metadata", None)
            or {}
        )
        usage = metadata.get("token_usage") or {}

    input_tokens = (
        usage.get("input_tokens")
        or usage.get("prompt_tokens")
        or 0
    )
    output_tokens = (
        usage.get("output_tokens")
        or usage.get("completion_tokens")
        or 0
    )
    return int(input_tokens), int(output_tokens)


class OpenAICompatibleAgentModel:
    """使用 OpenAI 兼容 Function Calling 的模型适配器。"""

    def __init__(self, chat_model: BaseChatModel):
        self._chat_model = chat_model

    def generate_sql(
        self,
        *,
        question: str,
        catalog_context: dict[str, Any],
        selected_metric_code: str | None,
        previous_sql: str | None,
        previous_error: str | None,
    ) -> ModelResult:
        structured = self._chat_model.with_structured_output(
            SqlDraft,
            method="function_calling",
            include_raw=True,
        )
        system_message = SystemMessage(
            content=(
                "你是 InsightAgent 的 SQL 生成组件。"
                "只生成一条 PostgreSQL SELECT 查询。"
                "只能使用提供的数据目录中的表和字段，"
                "不得访问系统表、敏感字段或执行任何写入操作。"
                "业务指标必须遵循给定口径，不能自行猜测。"
                "必须保留用户问题中的时间、地区、状态和分类等筛选条件，"
                "不能生成丢失过滤条件的查询。"
                "涉及月份或日期时默认使用 Asia/Shanghai（UTC+8）业务时区，"
                "不要把自然月擅自换算成 UTC 月边界。"
                "不要输出 Markdown 代码块或解释，只通过结构化输出返回 SQL。"
            )
        )
        payload = {
            "question": question,
            "selected_metric_code": selected_metric_code,
            "catalog": catalog_context,
            "previous_sql": previous_sql,
            "previous_error": previous_error,
        }
        human_message = HumanMessage(
            content=(
                "请根据以下 JSON 生成安全 SQL：\n"
                + json.dumps(payload, ensure_ascii=False)
            )
        )
        try:
            response = structured.invoke(
                [system_message, human_message]
            )
        except Exception as exc:
            raise AgentModelError("SQL generation failed") from exc

        draft = response.get("parsed")
        parsing_error = response.get("parsing_error")
        if (
            parsing_error is not None
            or not isinstance(draft, SqlDraft)
            or not draft.sql.strip()
        ):
            raise AgentModelError("Model returned empty SQL")
        input_tokens, output_tokens = _extract_usage(
            response.get("raw")
        )
        return ModelResult(
            text=draft.sql.strip(),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )

    def generate_answer(
        self,
        *,
        question: str,
        sql: str,
        columns: list[str],
        rows: list[dict[str, Any]],
    ) -> ModelResult:
        structured = self._chat_model.with_structured_output(
            AnswerDraft,
            method="function_calling",
            include_raw=True,
        )
        system_message = SystemMessage(
            content=(
                "你是 InsightAgent 的回答组件。"
                "只能使用数据库返回的真实结果回答用户，"
                "不得自行计算、猜测或编造数字。"
                "金额字符串要原样保留精度，回答使用简洁中文。"
            )
        )
        payload = {
            "question": question,
            "sql": sql,
            "columns": columns,
            "rows": rows,
        }
        human_message = HumanMessage(
            content=(
                "数据库查询结果如下：\n"
                + json.dumps(payload, ensure_ascii=False)
            )
        )
        try:
            response = structured.invoke(
                [system_message, human_message]
            )
        except Exception as exc:
            raise AgentModelError("Answer generation failed") from exc

        draft = response.get("parsed")
        parsing_error = response.get("parsing_error")
        if (
            parsing_error is not None
            or not isinstance(draft, AnswerDraft)
            or not draft.answer.strip()
        ):
            raise AgentModelError("Model returned empty answer")
        input_tokens, output_tokens = _extract_usage(
            response.get("raw")
        )
        return ModelResult(
            text=draft.answer.strip(),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )


def create_configured_agent_model() -> OpenAICompatibleAgentModel:
    """根据当前环境变量创建 DeepSeek/OpenAI 兼容模型。"""
    settings = get_settings()
    if not settings.llm_api_key:
        raise LLMConfigurationError(
            "LLM_API_KEY is not configured"
        )

    chat_model = ChatOpenAI(
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        temperature=settings.llm_temperature,
        timeout=settings.llm_timeout_seconds,
        max_retries=1,
    )
    return OpenAICompatibleAgentModel(chat_model)
