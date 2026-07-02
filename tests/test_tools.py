from tools import ToolRegistry


def test_register_course_compatible_schema_and_invoke():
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
    assert "strict" not in schema
    assert "additionalProperties" not in schema["parameters"]
    assert schema["parameters"]["required"] == ["name"]
    assert schema["parameters"]["properties"]["name"]["type"] == "string"
    assert schema["parameters"]["properties"]["excited"]["type"] == "boolean"
    assert registry.invoke("greet", {"name": "Codex", "excited": None}) == "Hello Codex."


def test_strict_schema_requires_every_property_and_disallows_extras():
    registry = ToolRegistry()

    @registry.register
    def greet(name: str, excited: bool = False) -> str:
        return name

    schema = registry.to_schemas(strict=True)[0]["function"]
    assert schema["strict"] is True
    assert schema["parameters"]["additionalProperties"] is False
    assert schema["parameters"]["required"] == ["name", "excited"]
    assert schema["parameters"]["properties"]["excited"]["type"] == ["boolean", "null"]


def test_invoke_returns_errors_as_text():
    registry = ToolRegistry()

    @registry.register
    def explode() -> str:
        raise RuntimeError("boom")

    assert registry.invoke("missing", {}) == "工具不存在: missing"
    assert "RuntimeError: boom" in registry.invoke("explode", {})
