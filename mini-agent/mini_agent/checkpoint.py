"""断点持久化模块：运行状态的 JSON 保存/恢复与幂等步记录。

对应《驾驭 Agent》第 20 章（可恢复执行、断点续跑与幂等步控制）。
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from mini_agent.types import Message, ToolCall, ToolResult

_SAFE_RUN_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$")


def _utc_now_iso() -> str:
    """生成带 UTC 时区的 ISO-8601 时间戳。"""
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class StepRecord:
    """单步执行记录，按 step_id 保证幂等不重复落账。"""

    step_id: str
    step_index: int
    action: str = ""
    output: Any = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_results: list[ToolResult] = field(default_factory=list)
    status: str = "completed"
    recorded_at: str = ""


@dataclass
class CheckpointState:
    """Agent 运行态快照，可直接序列化为 JSON 并在重启后恢复。"""

    run_id: str
    task: str
    step: int = 0
    status: str = "running"
    messages: list[Message] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    steps: dict[str, StepRecord] = field(default_factory=dict)
    updated_at: str = ""


def _serialize_message(msg: Message) -> dict[str, Any]:
    return {
        "role": msg.role,
        "content": msg.content,
        "name": msg.name,
        "tool_call_id": msg.tool_call_id,
    }


def _deserialize_message(data: dict[str, Any]) -> Message:
    return Message(
        role=str(data["role"]),
        content=str(data["content"]),
        name=data.get("name"),
        tool_call_id=data.get("tool_call_id"),
    )


def _serialize_tool_call(call: ToolCall) -> dict[str, Any]:
    return {
        "id": call.id,
        "name": call.name,
        "arguments": dict(call.arguments),
    }


def _deserialize_tool_call(data: dict[str, Any]) -> ToolCall:
    return ToolCall(
        id=str(data["id"]),
        name=str(data["name"]),
        arguments=dict(data.get("arguments", {})),
    )


def _serialize_tool_result(result: ToolResult) -> dict[str, Any]:
    return {
        "ok": bool(result.ok),
        "content": result.content,
        "error": result.error,
    }


def _deserialize_tool_result(data: dict[str, Any]) -> ToolResult:
    return ToolResult(
        ok=bool(data["ok"]),
        content=str(data["content"]),
        error=data.get("error"),
    )


def _serialize_step(record: StepRecord) -> dict[str, Any]:
    return {
        "step_id": record.step_id,
        "step_index": record.step_index,
        "action": record.action,
        "output": record.output,
        "tool_calls": [_serialize_tool_call(c) for c in record.tool_calls],
        "tool_results": [_serialize_tool_result(r) for r in record.tool_results],
        "status": record.status,
        "recorded_at": record.recorded_at,
    }


def _deserialize_step(data: dict[str, Any]) -> StepRecord:
    return StepRecord(
        step_id=str(data["step_id"]),
        step_index=int(data["step_index"]),
        action=str(data.get("action", "")),
        output=data.get("output"),
        tool_calls=[_deserialize_tool_call(c) for c in data.get("tool_calls", [])],
        tool_results=[_deserialize_tool_result(r) for r in data.get("tool_results", [])],
        status=str(data.get("status", "completed")),
        recorded_at=str(data.get("recorded_at", "")),
    )


class CheckpointStore:
    """基于 JSON 文件的断点存储，提供原子写入与幂等步记录。"""

    def __init__(self, directory: Path | str) -> None:
        self.directory = Path(directory).resolve()
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path_for(self, run_id: str) -> Path:
        """校验 run_id 并映射为当前目录内的 JSON 文件路径。"""
        if not run_id or not _SAFE_RUN_ID_RE.match(run_id) or ".." in run_id:
            raise ValueError(f"invalid run_id: {run_id!r}")
        target = (self.directory / f"{run_id}.json").resolve()
        try:
            target.relative_to(self.directory)
        except ValueError as exc:
            raise ValueError(f"run_id escapes checkpoint directory: {run_id!r}") from exc
        return target

    def save(self, state: CheckpointState) -> Path:
        """将运行状态原子写入 JSON 文件。"""
        target = self._path_for(state.run_id)
        state.updated_at = _utc_now_iso()
        payload = {
            "run_id": state.run_id,
            "task": state.task,
            "step": state.step,
            "status": state.status,
            "messages": [_serialize_message(m) for m in state.messages],
            "usage": dict(state.usage),
            "metadata": dict(state.metadata),
            "steps": {sid: _serialize_step(rec) for sid, rec in state.steps.items()},
            "updated_at": state.updated_at,
        }
        serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        tmp_path = target.with_name(f".{target.name}.tmp")
        tmp_path.write_text(serialized, encoding="utf-8")
        os.replace(tmp_path, target)
        return target

    def load(self, run_id: str) -> CheckpointState | None:
        """从 JSON 文件恢复运行状态；不存在时返回 None。"""
        target = self._path_for(run_id)
        if not target.is_file():
            return None
        raw = json.loads(target.read_text(encoding="utf-8"))
        steps_raw = raw.get("steps", {})
        return CheckpointState(
            run_id=str(raw["run_id"]),
            task=str(raw["task"]),
            step=int(raw.get("step", 0)),
            status=str(raw.get("status", "running")),
            messages=[_deserialize_message(m) for m in raw.get("messages", [])],
            usage={str(k): int(v) for k, v in raw.get("usage", {}).items()},
            metadata=dict(raw.get("metadata", {})),
            steps={str(sid): _deserialize_step(rec) for sid, rec in steps_raw.items()},
            updated_at=str(raw.get("updated_at", "")),
        )

    def exists(self, run_id: str) -> bool:
        """判断指定运行的断点是否存在。"""
        return self._path_for(run_id).is_file()

    def delete(self, run_id: str) -> bool:
        """删除指定运行的断点文件。"""
        target = self._path_for(run_id)
        if not target.is_file():
            return False
        target.unlink()
        return True

    def list_runs(self) -> list[str]:
        """列出所有已持久化断点的 run_id。"""
        if not self.directory.is_dir():
            return []
        return sorted(p.stem for p in self.directory.glob("*.json") if p.is_file())

    def has_step(self, run_id: str, step_id: str) -> bool:
        """检查指定 step_id 是否已提交记录。"""
        state = self.load(run_id)
        return state is not None and step_id in state.steps

    def get_step(self, run_id: str, step_id: str) -> StepRecord | None:
        """读取已记录的 StepRecord；未记录时返回 None。"""
        state = self.load(run_id)
        if state is None:
            return None
        return state.steps.get(step_id)

    def record_step(
        self,
        run_id: str,
        step_id: str,
        *,
        action: str = "",
        output: Any = None,
        step_index: int | None = None,
        tool_calls: Sequence[ToolCall] = (),
        tool_results: Sequence[ToolResult] = (),
        status: str = "completed",
    ) -> tuple[StepRecord, bool]:
        """幂等记录单步结果。

        Returns:
            (record, created): 首次提交时落盘并返回 created=True；
            重复提交同一 step_id 时保持原记录不变并返回 created=False。
        """
        if not step_id.strip():
            raise ValueError("step_id must be non-empty")
        state = self.load(run_id)
        if state is None:
            raise KeyError(f"checkpoint not found: {run_id!r}")

        existing = state.steps.get(step_id)
        if existing is not None:
            return existing, False

        next_index = state.step + 1 if step_index is None else step_index
        record = StepRecord(
            step_id=step_id,
            step_index=next_index,
            action=action,
            output=output,
            tool_calls=list(tool_calls),
            tool_results=list(tool_results),
            status=status,
            recorded_at=_utc_now_iso(),
        )
        state.steps[step_id] = record
        state.step = max(state.step, next_index)
        self.save(state)
        return record, True

    def run_step_once(
        self,
        run_id: str,
        step_id: str,
        fn: Callable[[], Any],
        *,
        action: str = "",
        step_index: int | None = None,
    ) -> tuple[StepRecord, bool]:
        """幂等执行单步函数：已记录则直接返回历史结果，避免崩溃重放产生重复副作用。"""
        if not step_id.strip():
            raise ValueError("step_id must be non-empty")
        state = self.load(run_id)
        if state is None:
            raise KeyError(f"checkpoint not found: {run_id!r}")
        existing = state.steps.get(step_id)
        if existing is not None:
            return existing, False
        output = fn()
        return self.record_step(
            run_id,
            step_id,
            action=action,
            output=output,
            step_index=step_index,
        )
