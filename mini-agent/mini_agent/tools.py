"""工具注册表、参数校验与权限分级。

对应《驾驭 Agent》第 17 章（工具层设计）：通过 ToolRegistry 统一管理
工具 schema、JSON Schema 子集参数校验、读写权限分级与异常兜底。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Callable, Dict

from mini_agent.types import ToolCall, ToolResult

ToolFn = Callable[[Dict[str, Any]], ToolResult]
VALID_PERMISSIONS: frozenset[str] = frozenset({"read", "write"})


@dataclass(frozen=True)
class ToolSpec:
    """单个已注册工具的元信息与执行函数。"""

    name: str
    description: str
    parameters_schema: dict[str, Any]
    fn: ToolFn
    permission: str = "read"


def _matches_json_type(value: Any, expected_type: str) -> bool:
    """检查 Python 值是否匹配指定的 JSON Schema 基础类型。"""
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "object":
        return isinstance(value, dict)
    if expected_type == "null":
        return value is None
    return True


def validate_arguments(arguments: Any, schema: dict[str, Any]) -> str | None:
    """按 JSON Schema 子集校验工具参数；通过返回 None，否则返回错误说明。"""
    if not isinstance(arguments, dict):
        return "invalid_arguments: arguments must be a dict"

    required = schema.get("required", [])
    missing = [key for key in required if key not in arguments]
    if missing:
        keys = ", ".join(missing)
        return f"missing_argument: required parameter(s) missing: {keys}"

    properties = schema.get("properties", {})
    if schema.get("additionalProperties") is False:
        unexpected = [key for key in arguments if key not in properties]
        if unexpected:
            keys = ", ".join(sorted(unexpected))
            return f"invalid_arguments: unexpected parameter(s): {keys}"

    for key, value in arguments.items():
        if key not in properties:
            continue
        prop_schema = properties[key]
        if not isinstance(prop_schema, dict):
            continue

        expected_type = prop_schema.get("type")
        if expected_type is not None:
            allowed = (
                expected_type
                if isinstance(expected_type, list)
                else [expected_type]
            )
            if not any(_matches_json_type(value, t) for t in allowed):
                return (
                    f"invalid_arguments: parameter '{key}' expected type "
                    f"{expected_type}, got {type(value).__name__}"
                )

        if "enum" in prop_schema and value not in prop_schema["enum"]:
            return (
                f"invalid_arguments: parameter '{key}' must be one of "
                f"{prop_schema['enum']!r}"
            )

        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if "minimum" in prop_schema and value < prop_schema["minimum"]:
                return (
                    f"invalid_arguments: parameter '{key}' must be >= "
                    f"{prop_schema['minimum']}"
                )
            if "maximum" in prop_schema and value > prop_schema["maximum"]:
                return (
                    f"invalid_arguments: parameter '{key}' must be <= "
                    f"{prop_schema['maximum']}"
                )

        if isinstance(value, str):
            if "minLength" in prop_schema and len(value) < prop_schema["minLength"]:
                return (
                    f"invalid_arguments: parameter '{key}' length must be >= "
                    f"{prop_schema['minLength']}"
                )
            if "maxLength" in prop_schema and len(value) > prop_schema["maxLength"]:
                return (
                    f"invalid_arguments: parameter '{key}' length must be <= "
                    f"{prop_schema['maxLength']}"
                )

    return None


class ToolRegistry:
    """工具注册、schema 导出与安全调用入口。"""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(
        self,
        name: str,
        description: str,
        parameters_schema: dict[str, Any],
        fn: ToolFn,
        permission: str = "read",
    ) -> None:
        """注册一个工具及其参数 schema 与权限级别（read / write）。"""
        if not isinstance(name, str) or not name.strip():
            raise ValueError("tool name must be a non-empty string")
        if permission not in VALID_PERMISSIONS:
            raise ValueError(
                f"invalid permission {permission!r}; expected 'read' or 'write'"
            )
        if not callable(fn):
            raise TypeError("tool fn must be callable")
        self._tools[name] = ToolSpec(
            name=name,
            description=description,
            parameters_schema=copy.deepcopy(parameters_schema),
            fn=fn,
            permission=permission,
        )

    def get(self, name: str) -> ToolSpec | None:
        """按名称查找工具定义。"""
        return self._tools.get(name)

    def names(self) -> list[str]:
        """返回所有已注册工具名称列表。"""
        return list(self._tools.keys())

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def __len__(self) -> int:
        return len(self._tools)

    def schemas(self) -> list[dict[str, Any]]:
        """导出可供模型消费的工具定义列表。"""
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "parameters": copy.deepcopy(spec.parameters_schema),
                "permission": spec.permission,
            }
            for spec in self._tools.values()
        ]

    def call(self, call: ToolCall, allow_write: bool = False) -> ToolResult:
        """安全分发并执行工具调用；所有错误均转为 ok=False 的结构化结果。"""
        spec = self._tools.get(call.name)
        if spec is None:
            return ToolResult(
                ok=False,
                content="",
                error=f"unknown_tool: tool '{call.name}' is not registered",
            )

        if spec.permission == "write" and not allow_write:
            return ToolResult(
                ok=False,
                content="",
                error=(
                    f"permission_denied: tool '{call.name}' requires write "
                    "permission"
                ),
            )

        validation_error = validate_arguments(
            call.arguments, spec.parameters_schema
        )
        if validation_error is not None:
            return ToolResult(ok=False, content="", error=validation_error)

        try:
            result = spec.fn(dict(call.arguments))
        except Exception as exc:  # noqa: BLE001
            return ToolResult(
                ok=False,
                content="",
                error=f"tool_error: {type(exc).__name__}: {exc}",
            )

        if not isinstance(result, ToolResult):
            return ToolResult(
                ok=False,
                content="",
                error=(
                    f"tool_error: tool '{call.name}' returned "
                    f"{type(result).__name__}, expected ToolResult"
                ),
            )
        return result
