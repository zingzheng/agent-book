"""Agent 核心运行时状态机与护栏。

对应《驾驭 Agent》第 18 章（运行时与护栏）：实现思考-行动循环状态机、
步数与 token 预算护栏、重复工具调用检测、线程安全取消以及三层错误恢复
（工具错误反馈给模型 / 模型瞬态错误自动重试 / 不可恢复错误安全停机）。
"""

from __future__ import annotations

import json
import threading
from enum import Enum
from typing import Any

from mini_agent.model import Model, TransientModelError
from mini_agent.tools import ToolRegistry
from mini_agent.types import Message, ModelResponse, RunResult, ToolCall

TRANSIENT_ERRORS: tuple[type[Exception], ...] = (
    TransientModelError,
    TimeoutError,
    ConnectionError,
)


class RuntimeState(str, Enum):
    """Runtime 循环状态机枚举。"""

    IDLE = "idle"
    THINKING = "thinking"
    ACTING = "acting"
    DONE = "done"
    STOPPED = "stopped"


def _accumulate_usage(total: dict[str, int], delta: dict[str, Any]) -> None:
    """将单步模型用量累加至总 usage 字典，统一维护 total_tokens。"""
    if not delta:
        return

    step_total = delta.get("total_tokens")
    if isinstance(step_total, int) and not isinstance(step_total, bool):
        total["total_tokens"] = total.get("total_tokens", 0) + step_total
    else:
        in_tok = delta.get("prompt_tokens", delta.get("input_tokens", 0))
        out_tok = delta.get("completion_tokens", delta.get("output_tokens", 0))
        in_val = in_tok if isinstance(in_tok, int) and not isinstance(in_tok, bool) else 0
        out_val = out_tok if isinstance(out_tok, int) and not isinstance(out_tok, bool) else 0
        if in_val or out_val:
            total["total_tokens"] = total.get("total_tokens", 0) + in_val + out_val

    for key in ("prompt_tokens", "completion_tokens", "input_tokens", "output_tokens"):
        val = delta.get(key)
        if isinstance(val, int) and not isinstance(val, bool):
            total[key] = total.get(key, 0) + val


def _call_signature(call: ToolCall) -> str:
    """计算工具调用的规范签名，用于重复调用检测。"""
    try:
        args_repr = json.dumps(call.arguments, sort_keys=True, default=str)
    except TypeError:
        args_repr = repr(call.arguments)
    return f"{call.name}:{args_repr}"


def _format_tool_calls(tool_calls: list[ToolCall]) -> str:
    """当模型仅发出工具调用而无文本时，生成可读的助手消息摘要。"""
    parts: list[str] = []
    for call in tool_calls:
        try:
            args_str = json.dumps(call.arguments, sort_keys=True, default=str)
        except TypeError:
            args_str = repr(call.arguments)
        parts.append(f"{call.name}({args_str})")
    return "; ".join(parts)


class Runtime:
    """最小可观测、可护栏的 Agent 循环运行时。"""

    def __init__(
        self,
        model: Model,
        registry: ToolRegistry,
        max_steps: int = 10,
        max_tokens: int = 100000,
        allow_write: bool = False,
        *,
        max_repeat_calls: int = 3,
        max_model_retries: int = 1,
    ) -> None:
        if max_steps < 0:
            raise ValueError("max_steps must be >= 0")
        if max_tokens < 0:
            raise ValueError("max_tokens must be >= 0")
        if max_repeat_calls < 2:
            raise ValueError("max_repeat_calls must be >= 2")
        if max_model_retries < 0:
            raise ValueError("max_model_retries must be >= 0")

        self.model = model
        self.registry = registry
        self.max_steps = max_steps
        self.max_tokens = max_tokens
        self.allow_write = allow_write
        self.max_repeat_calls = max_repeat_calls
        self.max_model_retries = max_model_retries

        self._state: RuntimeState = RuntimeState.IDLE
        self._cancel_event: threading.Event = threading.Event()

    @property
    def state(self) -> RuntimeState:
        """当前状态机状态。"""
        return self._state

    @property
    def is_cancelled(self) -> bool:
        """是否已收到取消信号。"""
        return self._cancel_event.is_set()

    def cancel(self) -> None:
        """请求中断当前或即将开始的运行（线程安全）。"""
        self._cancel_event.set()

    def reset_cancel(self) -> None:
        """清除取消标志，便于复用同一个 Runtime 实例。"""
        self._cancel_event.clear()

    def _complete_with_retry(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]],
    ) -> tuple[ModelResponse | None, str | None, str | None]:
        """调用模型并在瞬态错误时有限重试。

        返回 (response, stopped_reason, error_text)。
        """
        attempts = self.max_model_retries + 1
        for attempt in range(attempts):
            if self._cancel_event.is_set():
                return None, "cancelled", None
            try:
                response = self.model.complete(messages, tools)
                return response, None, None
            except TRANSIENT_ERRORS as exc:
                if attempt + 1 < attempts:
                    continue
                return None, "error", f"Error: {type(exc).__name__}: {exc}"
            except Exception as exc:  # noqa: BLE001
                return None, "error", f"Error: {type(exc).__name__}: {exc}"
        return None, "error", "Error: model invocation failed"

    def run(self, task: str, system: str = "") -> RunResult:
        """运行主循环直至完成、触发护栏、被取消或遇到不可恢复错误。"""
        messages: list[Message] = []
        if system:
            messages.append(Message(role="system", content=system))
        messages.append(Message(role="user", content=task))

        tools = self.registry.schemas()
        usage: dict[str, int] = {"total_tokens": 0}
        call_counts: dict[str, int] = {}
        steps = 0
        last_text = ""

        while steps < self.max_steps:
            if self._cancel_event.is_set():
                self._state = RuntimeState.STOPPED
                return RunResult(
                    final_text=last_text,
                    messages=messages,
                    steps=steps,
                    stopped_reason="cancelled",
                    usage=usage,
                )

            if usage["total_tokens"] >= self.max_tokens:
                self._state = RuntimeState.STOPPED
                return RunResult(
                    final_text=last_text,
                    messages=messages,
                    steps=steps,
                    stopped_reason="budget",
                    usage=usage,
                )

            self._state = RuntimeState.THINKING
            steps += 1
            response, err_reason, err_text = self._complete_with_retry(
                messages, tools
            )
            if err_reason is not None or response is None:
                self._state = RuntimeState.STOPPED
                return RunResult(
                    final_text=err_text if err_text is not None else last_text,
                    messages=messages,
                    steps=steps,
                    stopped_reason=err_reason or "error",
                    usage=usage,
                )

            _accumulate_usage(usage, response.usage)
            if response.text:
                last_text = response.text

            if usage["total_tokens"] > self.max_tokens:
                self._state = RuntimeState.STOPPED
                return RunResult(
                    final_text=last_text,
                    messages=messages,
                    steps=steps,
                    stopped_reason="budget",
                    usage=usage,
                )

            if not response.tool_calls:
                final_text = response.text or ""
                messages.append(Message(role="assistant", content=final_text))
                self._state = RuntimeState.DONE
                return RunResult(
                    final_text=final_text,
                    messages=messages,
                    steps=steps,
                    stopped_reason="done",
                    usage=usage,
                )

            assistant_text = response.text or _format_tool_calls(
                response.tool_calls
            )
            messages.append(Message(role="assistant", content=assistant_text))

            if self._cancel_event.is_set():
                self._state = RuntimeState.STOPPED
                return RunResult(
                    final_text=last_text,
                    messages=messages,
                    steps=steps,
                    stopped_reason="cancelled",
                    usage=usage,
                )

            self._state = RuntimeState.ACTING
            for call in response.tool_calls:
                if self._cancel_event.is_set():
                    self._state = RuntimeState.STOPPED
                    return RunResult(
                        final_text=last_text,
                        messages=messages,
                        steps=steps,
                        stopped_reason="cancelled",
                        usage=usage,
                    )

                sig = _call_signature(call)
                count = call_counts.get(sig, 0) + 1
                call_counts[sig] = count

                if count > self.max_repeat_calls:
                    self._state = RuntimeState.STOPPED
                    return RunResult(
                        final_text=(
                            f"Error: repeated tool call loop detected for "
                            f"'{call.name}'"
                        ),
                        messages=messages,
                        steps=steps,
                        stopped_reason="error",
                        usage=usage,
                    )

                if count == self.max_repeat_calls:
                    warning = (
                        f"ERROR: duplicate_tool_call: tool '{call.name}' "
                        f"was already called with identical arguments; "
                        "change strategy or conclude."
                    )
                    messages.append(
                        Message(
                            role="tool",
                            content=warning,
                            name=call.name,
                            tool_call_id=call.id,
                        )
                    )
                    continue

                result = self.registry.call(call, allow_write=self.allow_write)
                if result.ok:
                    tool_content = result.content
                    spec = self.registry.get(call.name)
                    if spec is not None and spec.permission == "write":
                        call_counts = {sig: count}
                else:
                    err_msg = result.error or "unknown error"
                    tool_content = (
                        f"ERROR: {err_msg}\n{result.content}"
                        if result.content
                        else f"ERROR: {err_msg}"
                    )

                messages.append(
                    Message(
                        role="tool",
                        content=tool_content,
                        name=call.name,
                        tool_call_id=call.id,
                    )
                )

            if self._cancel_event.is_set():
                self._state = RuntimeState.STOPPED
                return RunResult(
                    final_text=last_text,
                    messages=messages,
                    steps=steps,
                    stopped_reason="cancelled",
                    usage=usage,
                )

        if self._cancel_event.is_set():
            self._state = RuntimeState.STOPPED
            return RunResult(
                final_text=last_text,
                messages=messages,
                steps=steps,
                stopped_reason="cancelled",
                usage=usage,
            )

        self._state = RuntimeState.STOPPED
        return RunResult(
            final_text=last_text,
            messages=messages,
            steps=steps,
            stopped_reason="max_steps",
            usage=usage,
        )


__all__ = ["RunResult", "Runtime", "RuntimeState", "TRANSIENT_ERRORS"]
