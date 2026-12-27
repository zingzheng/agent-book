"""模型抽象协议与离线回放模型。

对应《驾驭 Agent》第 17 章（模型接口与可测试性）：定义最小模型协议
Model，以及无需网络与密钥、按剧本确定性回放响应的 MockModel。
"""

from __future__ import annotations

from typing import Any, Protocol, Sequence, runtime_checkable

from mini_agent.types import Message, ModelResponse


class TransientModelError(Exception):
    """可重试的瞬态模型错误（如临时超时或限流）。"""


@runtime_checkable
class Model(Protocol):
    """模型调用协议：任意实现 complete 的对象均可接入 Runtime。"""

    def complete(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]],
    ) -> ModelResponse:
        """根据消息历史与可用工具 schema 生成一次模型响应。"""
        ...


class MockModel:
    """按预设剧本顺序回放的离线模型，用于单元测试与教学演示。

    script 中的元素通常为 ModelResponse；也可放入 Exception 实例，
    用于离线模拟瞬态错误或不可恢复错误。剧本耗尽后再调用将抛出 RuntimeError。
    """

    def __init__(self, script: Sequence[ModelResponse | Exception]) -> None:
        self._script: list[ModelResponse | Exception] = list(script)
        self._index: int = 0
        self.calls: list[dict[str, Any]] = []

    @property
    def remaining(self) -> int:
        """剩余可回放的响应条数。"""
        return max(0, len(self._script) - self._index)

    def complete(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> ModelResponse:
        """记录本次调用快照并按序返回下一条预设响应。"""
        tool_list = list(tools) if tools is not None else []
        self.calls.append(
            {
                "messages": list(messages),
                "tools": tool_list,
            }
        )
        if self._index >= len(self._script):
            raise RuntimeError(
                f"MockModel script exhausted after {len(self._script)} step(s)"
            )
        item = self._script[self._index]
        self._index += 1
        if isinstance(item, Exception):
            raise item
        return item
