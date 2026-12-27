"""结构化执行追踪与离线回放（对应《驾驭 Agent》第22章）。

提供：
- Span / SpanEvent: 记录起止时间、父子关系、属性与错误状态
- Tracer: 上下文管理与手工启停 span，支持 JSON 导出与加载
- TraceReplay: 按时间线与调用树离线回放已导出的追踪轨迹
"""

from __future__ import annotations

import contextvars
import dataclasses
import json
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

_ACTIVE_SPAN_STACK: contextvars.ContextVar[tuple[str, ...]] = contextvars.ContextVar(
    "mini_agent_active_span_stack",
    default=(),
)


def _json_safe(value: Any) -> Any:
    """将 dataclass/Path 等常见对象安全转换为可 JSON 序列化的基础类型。"""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return _json_safe(dataclasses.asdict(value))
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    return repr(value)


@dataclass
class SpanEvent:
    """Span 内部的时间点事件（如重试、工具调用、预算告警）。"""

    name: str
    timestamp: float
    attributes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "timestamp": self.timestamp,
            "attributes": _json_safe(self.attributes),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SpanEvent:
        return cls(
            name=str(data["name"]),
            timestamp=float(data["timestamp"]),
            attributes=dict(data.get("attributes", {})),
        )


@dataclass
class Span:
    """单次操作（LLM 调用、工具执行、子任务等）的追踪记录。"""

    trace_id: str
    span_id: str
    name: str
    start_time: float
    parent_id: str | None = None
    end_time: float | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    events: list[SpanEvent] = field(default_factory=list)
    status: str = "running"
    error: str | None = None

    @property
    def duration_ms(self) -> float | None:
        if self.end_time is None:
            return None
        return max(0.0, (self.end_time - self.start_time) * 1000.0)

    def set_attribute(self, key: str, value: Any) -> None:
        self.attributes[key] = _json_safe(value)

    def set_attributes(self, attrs: dict[str, Any]) -> None:
        for key, value in attrs.items():
            self.set_attribute(key, value)

    def add_event(
        self,
        name: str,
        attributes: dict[str, Any] | None = None,
        *,
        timestamp: float | None = None,
    ) -> None:
        self.events.append(
            SpanEvent(
                name=name,
                timestamp=time.time() if timestamp is None else float(timestamp),
                attributes=_json_safe(attributes or {}),
            )
        )

    def set_error(self, exc: BaseException | str) -> None:
        self.status = "error"
        self.error = f"{type(exc).__name__}: {exc}" if isinstance(exc, BaseException) else str(exc)

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_id": self.parent_id,
            "name": self.name,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "error": self.error,
            "attributes": _json_safe(self.attributes),
            "events": [e.to_dict() for e in self.events],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Span:
        return cls(
            trace_id=str(data["trace_id"]),
            span_id=str(data["span_id"]),
            parent_id=data.get("parent_id"),
            name=str(data["name"]),
            start_time=float(data["start_time"]),
            end_time=float(data["end_time"]) if data.get("end_time") is not None else None,
            status=str(data.get("status", "ok")),
            error=data.get("error"),
            attributes=dict(data.get("attributes", {})),
            events=[SpanEvent.from_dict(e) for e in data.get("events", [])],
        )


class TraceReplay:
    """离线回放读取器：按时间序遍历、重建调用树并检索异常 span。"""

    def __init__(self, trace_id: str, spans: list[Span], metadata: dict[str, Any] | None = None) -> None:
        self.trace_id = trace_id
        self.spans = sorted(spans, key=lambda s: s.start_time)
        self.metadata = dict(metadata or {})
        self._by_id = {s.span_id: s for s in self.spans}

    def get(self, span_id: str) -> Span | None:
        return self._by_id.get(span_id)

    def iter_spans(self, name: str | None = None) -> Iterator[Span]:
        """按开始时间顺序回放 span，可选按名称过滤。"""
        for sp in self.spans:
            if name is None or sp.name == name:
                yield sp

    def children_of(self, parent_id: str | None) -> list[Span]:
        """返回指定父 span 下的直接子 span（parent_id=None 返回根 span）。"""
        return [sp for sp in self.spans if sp.parent_id == parent_id]

    def find_errors(self) -> list[Span]:
        """返回所有失败的 span。"""
        return [sp for sp in self.spans if sp.status == "error"]

    def timeline(self) -> list[dict[str, Any]]:
        """生成相对起点的可读时间线，便于故障复盘。"""
        if not self.spans:
            return []
        origin = self.spans[0].start_time
        return [
            {
                "span_id": sp.span_id,
                "parent_id": sp.parent_id,
                "name": sp.name,
                "offset_ms": round((sp.start_time - origin) * 1000.0, 3),
                "duration_ms": round(sp.duration_ms, 3) if sp.duration_ms is not None else None,
                "status": sp.status,
                "error": sp.error,
                "attributes": dict(sp.attributes),
            }
            for sp in self.spans
        ]

    def summary(self) -> dict[str, Any]:
        """汇总本次追踪的关键统计指标。"""
        counts: dict[str, int] = {}
        for sp in self.spans:
            counts[sp.name] = counts.get(sp.name, 0) + 1
        if self.spans:
            start = min(s.start_time for s in self.spans)
            ends = [s.end_time for s in self.spans if s.end_time is not None]
            total_ms = round((max(ends) - start) * 1000.0, 3) if ends else None
        else:
            total_ms = 0.0
        return {
            "trace_id": self.trace_id,
            "span_count": len(self.spans),
            "error_count": len(self.find_errors()),
            "total_duration_ms": total_ms,
            "by_name": counts,
        }


class Tracer:
    """轻量级 Span 追踪器，支持嵌套 span、JSON 导出与回放读取。"""

    SCHEMA_VERSION = "1.0"

    def __init__(
        self,
        trace_id: str | None = None,
        *,
        metadata: dict[str, Any] | None = None,
        clock: Any | None = None,
    ) -> None:
        self.trace_id = trace_id or uuid.uuid4().hex[:16]
        self.metadata: dict[str, Any] = _json_safe(metadata or {})
        self._clock = clock or time.time
        self._spans: list[Span] = []
        self._lock = threading.Lock()

    @property
    def spans(self) -> list[Span]:
        with self._lock:
            return list(self._spans)

    def current_span_id(self) -> str | None:
        stack = _ACTIVE_SPAN_STACK.get()
        return stack[-1] if stack else None

    def start_span(
        self,
        name: str,
        attributes: dict[str, Any] | None = None,
        *,
        parent_id: str | None = None,
    ) -> Span:
        """开启一个新 span 并压入当前上下文栈。"""
        stack = _ACTIVE_SPAN_STACK.get()
        resolved_parent = parent_id if parent_id is not None else (stack[-1] if stack else None)
        sp = Span(
            trace_id=self.trace_id,
            span_id=uuid.uuid4().hex[:12],
            parent_id=resolved_parent,
            name=name,
            start_time=float(self._clock()),
            attributes=_json_safe(attributes or {}),
            status="running",
        )
        with self._lock:
            self._spans.append(sp)
        _ACTIVE_SPAN_STACK.set(stack + (sp.span_id,))
        return sp

    def end_span(
        self,
        span: Span,
        *,
        status: str | None = None,
        error: str | None = None,
        attributes: dict[str, Any] | None = None,
    ) -> Span:
        """结束指定 span 并从上下文栈中弹出。"""
        if attributes:
            span.set_attributes(attributes)
        if error is not None:
            span.set_error(error)
        elif status is not None:
            span.status = status
        elif span.status == "running":
            span.status = "ok"
        if span.end_time is None:
            span.end_time = float(self._clock())

        stack = _ACTIVE_SPAN_STACK.get()
        if stack and stack[-1] == span.span_id:
            _ACTIVE_SPAN_STACK.set(stack[:-1])
        elif span.span_id in stack:
            _ACTIVE_SPAN_STACK.set(tuple(sid for sid in stack if sid != span.span_id))
        return span

    @contextmanager
    def span(
        self,
        name: str,
        attributes: dict[str, Any] | None = None,
        *,
        parent_id: str | None = None,
    ) -> Iterator[Span]:
        """上下文管理器方式记录 span，自动捕获异常状态并记录结束时间。"""
        sp = self.start_span(name, attributes=attributes, parent_id=parent_id)
        try:
            yield sp
        except Exception as exc:
            sp.set_error(exc)
            raise
        finally:
            self.end_span(sp)

    def to_dict(self) -> dict[str, Any]:
        with self._lock:
            spans_data = [s.to_dict() for s in self._spans]
        return {
            "schema_version": self.SCHEMA_VERSION,
            "trace_id": self.trace_id,
            "metadata": dict(self.metadata),
            "spans": spans_data,
        }

    def export_json(self, path: str | Path | None = None, *, indent: int = 2) -> str:
        """导出为 JSON 字符串；若提供 path 则同时落盘。"""
        text = json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)
        if path is not None:
            out = Path(path)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")
        return text

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Tracer:
        tracer = cls(
            trace_id=str(data["trace_id"]),
            metadata=dict(data.get("metadata", {})),
        )
        tracer._spans = [Span.from_dict(item) for item in data.get("spans", [])]
        return tracer

    @classmethod
    def from_json(cls, raw: str) -> Tracer:
        """从 JSON 字符串反序列化 Tracer。"""
        return cls.from_dict(json.loads(raw))

    @classmethod
    def load_json(cls, path: str | Path) -> Tracer:
        """从 JSON 文件读取追踪记录，用于离线回放。"""
        text = Path(path).read_text(encoding="utf-8")
        return cls.from_json(text)

    def replay(self) -> TraceReplay:
        """返回只读的 TraceReplay 对象用于离线回放分析。"""
        return TraceReplay(self.trace_id, self.spans, metadata=self.metadata)
