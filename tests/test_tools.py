from tools import ToolRegistry


def test_register_schema_and_invoke():
    registry = ToolRegistry()

    @registry.register
    def greet(name: str, excited: bool = False) -> str:
        """向用户问好。"""
        suffix = "!" if excited else "."
        return f"Hello {name}{suffix}"

    assert registry.tool_names == ["greet"]
    schema = registry.to_schemas()[0]["function"]
    assert schema["name"] == "greet"
    assert schema["description"] == "向用户问好。"
    assert schema["strict"] is True
    assert schema["parameters"]["additionalProperties"] is False
    assert schema["parameters"]["required"] == ["name", "excited"]
    assert schema["parameters"]["properties"]["name"]["type"] == "string"
    assert schema["parameters"]["properties"]["excited"]["type"] == ["boolean", "null"]
    assert registry.invoke("greet", {"name": "Codex", "excited": None}) == "Hello Codex."


def test_invoke_returns_errors_as_text():
    registry = ToolRegistry()

    @registry.register
    def explode() -> str:
        raise RuntimeError("boom")

    assert registry.invoke("missing", {}) == "工具不存在: missing"
    assert "RuntimeError: boom" in registry.invoke("explode", {})

