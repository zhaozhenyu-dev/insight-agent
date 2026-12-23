from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

from app.core.rbac import Permission


class SearchCatalogArguments(BaseModel):
    """search_catalog 工具参数。"""

    question: str = Field(min_length=1, max_length=2_000)
    limit: int = Field(default=5, ge=1, le=20)


class AskClarificationArguments(BaseModel):
    """ask_clarification 工具参数。"""

    question: str = Field(min_length=1, max_length=500)
    option_codes: list[str] = Field(min_length=2, max_length=10)


class ValidateSqlArguments(BaseModel):
    """validate_sql 工具参数。"""

    sql: str = Field(min_length=1, max_length=20_000)


class ExecuteReadonlySqlArguments(BaseModel):
    """execute_readonly_sql 工具参数。"""

    sql: str = Field(min_length=1, max_length=20_000)
    timeout_ms: int = Field(default=3_000, ge=100, le=10_000)


class FinishArguments(BaseModel):
    """finish 工具参数。"""

    status: str
    answer: str | None = None
    stop_reason: str


@dataclass(frozen=True)
class ToolDefinition:
    """一个受控工具的注册信息。"""

    name: str
    description: str
    arguments_model: type[BaseModel]
    required_permission: Permission
    model_can_call: bool = False

    def schema(self) -> dict[str, Any]:
        return self.arguments_model.model_json_schema()


class ToolRegistry:
    """保存 Agent 可调用的确定性工具与输入契约。"""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, definition: ToolDefinition) -> None:
        if definition.name in self._tools:
            raise ValueError(
                f"Tool already registered: {definition.name}"
            )
        self._tools[definition.name] = definition

    def get(self, name: str) -> ToolDefinition:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise KeyError(f"Unknown tool: {name}") from exc

    def all(self) -> list[ToolDefinition]:
        return list(self._tools.values())


TOOL_REGISTRY = ToolRegistry()
TOOL_REGISTRY.register(
    ToolDefinition(
        name="search_catalog",
        description="检索当前 Workspace 的相关指标、表和字段",
        arguments_model=SearchCatalogArguments,
        required_permission=Permission.ANALYSIS_RUN,
    )
)
TOOL_REGISTRY.register(
    ToolDefinition(
        name="ask_clarification",
        description="当指标存在多个业务口径时暂停并请求用户确认",
        arguments_model=AskClarificationArguments,
        required_permission=Permission.ANALYSIS_RUN,
    )
)
TOOL_REGISTRY.register(
    ToolDefinition(
        name="validate_sql",
        description="使用 sqlglot AST 校验只读 SQL 安全边界",
        arguments_model=ValidateSqlArguments,
        required_permission=Permission.ANALYSIS_RUN,
    )
)
TOOL_REGISTRY.register(
    ToolDefinition(
        name="execute_readonly_sql",
        description="使用独立只读角色执行已通过校验的 SQL",
        arguments_model=ExecuteReadonlySqlArguments,
        required_permission=Permission.ANALYSIS_RUN,
    )
)
TOOL_REGISTRY.register(
    ToolDefinition(
        name="finish",
        description="提交完成、澄清、无结果或失败状态",
        arguments_model=FinishArguments,
        required_permission=Permission.ANALYSIS_RUN,
    )
)
