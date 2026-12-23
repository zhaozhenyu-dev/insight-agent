from app.services.tool_registry import TOOL_REGISTRY


def test_required_agent_tools_are_registered():
    assert {tool.name for tool in TOOL_REGISTRY.all()} == {
        "search_catalog",
        "ask_clarification",
        "validate_sql",
        "execute_readonly_sql",
        "finish",
    }


def test_tool_schemas_expose_structured_arguments():
    search_schema = TOOL_REGISTRY.get("search_catalog").schema()
    validate_schema = TOOL_REGISTRY.get("validate_sql").schema()
    execute_schema = TOOL_REGISTRY.get(
        "execute_readonly_sql"
    ).schema()

    assert "question" in search_schema["properties"]
    assert "limit" in search_schema["properties"]
    assert "sql" in validate_schema["properties"]
    assert "sql" in execute_schema["properties"]
    assert "timeout_ms" in execute_schema["properties"]


def test_privileged_tools_are_not_exposed_for_free_model_calling():
    assert all(
        tool.model_can_call is False
        for tool in TOOL_REGISTRY.all()
    )
