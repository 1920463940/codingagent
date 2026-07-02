"""Tool registration and OpenAI function schema generation."""

from __future__ import annotations

import inspect
import types
from collections.abc import Callable
from typing import Any, Union, get_args, get_origin, get_type_hints


class ToolRegistry:
    """Register Python functions and expose them as OpenAI tools."""

    def __init__(self) -> None:
        self._tools: dict[str, Callable[..., Any]] = {}

    @property
    def tool_names(self) -> list[str]:
        return list(self._tools)

    def register(self, func: Callable[..., Any]) -> Callable[..., Any]:
        self._tools[func.__name__] = func
        return func

    @staticmethod
    def _json_type(annotation: Any) -> str:
        mapping = {str: "string", int: "integer", float: "number", bool: "boolean"}
        return mapping.get(annotation, "string")

    @classmethod
    def _property_schema(cls, annotation: Any, nullable_default: bool = False) -> dict[str, Any]:
        origin = get_origin(annotation)
        args = get_args(annotation)
        nullable = nullable_default

        if origin in (Union, types.UnionType):
            nullable = nullable or type(None) in args
            annotation = next((arg for arg in args if arg is not type(None)), str)

        json_type = cls._json_type(annotation)
        return {"type": [json_type, "null"] if nullable else json_type}

    def to_schemas(self, strict: bool = False) -> list[dict[str, Any]]:
        """Generate course-compatible schemas or strict enhanced schemas."""
        schemas: list[dict[str, Any]] = []
        for func in self._tools.values():
            signature = inspect.signature(func)
            hints = get_type_hints(func)
            properties: dict[str, Any] = {}
            required: list[str] = []

            for name, parameter in signature.parameters.items():
                has_default = parameter.default is not inspect.Parameter.empty
                annotation = hints.get(name, str)
                properties[name] = self._property_schema(
                    annotation, nullable_default=strict and has_default
                )
                if strict or not has_default:
                    required.append(name)

            parameters: dict[str, Any] = {
                "type": "object",
                "properties": properties,
                "required": required,
            }
            function_schema: dict[str, Any] = {
                "name": func.__name__,
                "description": func.__doc__ or "",
                "parameters": parameters,
            }
            if strict:
                function_schema["strict"] = True
                parameters["additionalProperties"] = False

            schemas.append({"type": "function", "function": function_schema})
        return schemas

    def invoke(self, name: str, args: dict[str, Any]) -> str:
        try:
            func = self._tools[name]
            signature = inspect.signature(func)
            cleaned_args = {
                key: value
                for key, value in args.items()
                if not (
                    value is None
                    and key in signature.parameters
                    and signature.parameters[key].default is not inspect.Parameter.empty
                )
            }
            return str(func(**cleaned_args))
        except KeyError:
            return f"工具不存在: {name}"
        except Exception as exc:  # Tools must report failures to the model.
            return f"工具执行失败: {type(exc).__name__}: {exc}"
