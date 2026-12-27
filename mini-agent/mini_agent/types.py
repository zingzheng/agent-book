"""核心数据结构定义。

对应《驾驭 Agent》第 17 章（核心抽象与协议）：定义消息、工具调用、
模型响应、工具结果以及运行时返回结果等基础 dataclass。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

STOPPED_REASONS: frozenset[str] = frozenset(
    {"done", "max_steps", "budget", "cancelled", "error"}
)


@dataclass
class Message:
    """对话历史中的单条消息。"""

    role: str
    content: str
    name: str | None = None
    tool_call_id: str | None = None


@dataclass
class ToolCall:
    """模型发出的一次工具调用请求。"""

    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class ModelResponse:
    """模型单次补全返回的结构化响应。"""

    text: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolResult:
    """工具执行后的结构化返回结果。"""

    ok: bool
    content: str = ""
    error: str | None = None


@dataclass
class RunResult:
    """Runtime.run() 的最终执行结果。"""

    final_text: str
    messages: list[Message]
    steps: int
    stopped_reason: str
    usage: dict[str, int] = field(default_factory=dict)
