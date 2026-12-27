"""mini_agent 核心包入口。

对应《驾驭 Agent》第 17-18 章：导出消息与协议类型、回放模型、
工具注册与权限系统、文件沙箱以及 Agent 运行时状态机。
"""

from __future__ import annotations

from mini_agent.model import MockModel, Model, TransientModelError
from mini_agent.runtime import Runtime, RuntimeState
from mini_agent.sandbox import SandboxError, SandboxedFS, register_fs_tools
from mini_agent.tools import ToolFn, ToolRegistry, ToolSpec
from mini_agent.types import (
    Message,
    ModelResponse,
    RunResult,
    ToolCall,
    ToolResult,
)

__all__ = [
    "Message",
    "ToolCall",
    "ModelResponse",
    "ToolResult",
    "RunResult",
    "Model",
    "MockModel",
    "TransientModelError",
    "ToolFn",
    "ToolSpec",
    "ToolRegistry",
    "SandboxError",
    "SandboxedFS",
    "register_fs_tools",
    "RuntimeState",
    "Runtime",
]
