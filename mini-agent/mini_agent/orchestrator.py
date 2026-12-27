"""多 Agent 主控编排与结构化交接（对应《驾驭 Agent》第21章）。

提供：
- Handoff: 主控与子 Agent 之间的结构化交接包
- SubTask / SubTaskResult / OrchestratorResult: 子任务拆解与汇总数据结构
- Orchestrator: 任务拆解、串行/并行执行子 runner、全局预算与超时控制、结果汇总
"""

from __future__ import annotations

import concurrent.futures
import json
import re
import threading
import time
from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from mini_agent.types import Message, ToolResult

ExecutionMode = Literal["serial", "parallel"]
SubRunner = Callable[["Handoff"], Any]
Decomposer = Callable[[str], "list[SubTask]"]
Aggregator = Callable[[str, "list[SubTaskResult]"], str]


@dataclass
class Handoff:
    """主控与子 Agent（或上下游子 Agent）之间的结构化交接包。"""

    task_id: str
    goal: str
    sender: str = "orchestrator"
    receiver: str = "worker"
    context: dict[str, Any] = field(default_factory=dict)
    messages: list[Message] = field(default_factory=list)
    constraints: dict[str, Any] = field(default_factory=dict)
    artifacts: dict[str, Any] = field(default_factory=dict)

    def to_message(self) -> Message:
        """将交接包压缩为发给子 Agent 的标准 Message。"""
        payload = {
            "task_id": self.task_id,
            "goal": self.goal,
            "sender": self.sender,
            "receiver": self.receiver,
            "context": self.context,
            "constraints": self.constraints,
            "artifacts": self.artifacts,
        }
        return Message(
            role="user",
            content=json.dumps(payload, ensure_ascii=False, default=str),
            name=self.sender,
        )

    def to_dict(self) -> dict[str, Any]:
        """导出为可序列化字典。"""
        return {
            "task_id": self.task_id,
            "goal": self.goal,
            "sender": self.sender,
            "receiver": self.receiver,
            "context": dict(self.context),
            "messages": [
                {
                    "role": m.role,
                    "content": m.content,
                    "name": m.name,
                    "tool_call_id": m.tool_call_id,
                }
                for m in self.messages
            ],
            "constraints": dict(self.constraints),
            "artifacts": dict(self.artifacts),
        }


@dataclass
class SubTask:
    """主控拆解出的单个子任务定义。"""

    id: str
    goal: str
    runner_name: str = "default"
    context: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    max_tokens: int | None = None
    timeout_s: float | None = None


@dataclass
class SubTaskResult:
    """单个子任务的执行结果与资源消耗。"""

    task_id: str
    ok: bool
    output: str
    handoff: Handoff
    tokens: int = 0
    cost: float = 0.0
    duration_s: float = 0.0
    stopped_reason: str = "done"
    error: str | None = None
    artifacts: dict[str, Any] = field(default_factory=dict)
    messages: list[Message] = field(default_factory=list)


@dataclass
class OrchestratorResult:
    """主控编排完成后的全局汇总结果。"""

    task: str
    final_output: str
    subtask_results: list[SubTaskResult]
    stopped_reason: str
    total_tokens: int
    total_cost: float
    duration_s: float
    messages: list[Message] = field(default_factory=list)


def default_decompose(task: str) -> list[SubTask]:
    """默认确定性拆解器：按换行、分号或编号条目切分为子任务列表。"""
    raw_lines = [line.strip() for line in re.split(r"[\n;；]+", task) if line.strip()]
    parts: list[str] = []
    for line in raw_lines:
        cleaned = re.sub(r"^\s*(?:[-*]|\d+[.)、])\s*", "", line).strip()
        if cleaned:
            parts.append(cleaned)
    if not parts:
        parts = [task.strip()]
    return [SubTask(id=f"t{idx}", goal=goal) for idx, goal in enumerate(parts, start=1)]


def make_model_decomposer(model: Any, *, system_prompt: str = "") -> Decomposer:
    """基于模型协议构造拆解器：期望模型返回 JSON 子任务列表或分行文本。"""

    def _decompose(task: str) -> list[SubTask]:
        messages: list[Message] = []
        if system_prompt:
            messages.append(Message(role="system", content=system_prompt))
        messages.append(
            Message(
                role="user",
                content=(
                    "请将以下任务拆解为子任务列表（JSON 数组，每项含 goal，可选 id/runner_name/depends_on）：\n"
                    f"{task}"
                ),
            )
        )
        resp = model.complete(messages, [])
        text = (resp.text or "").strip()
        if not text:
            return default_decompose(task)
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return default_decompose(text)
        if not isinstance(data, list) or not data:
            return default_decompose(task)
        subtasks: list[SubTask] = []
        for idx, item in enumerate(data, start=1):
            if isinstance(item, str):
                subtasks.append(SubTask(id=f"t{idx}", goal=item))
            elif isinstance(item, dict) and item.get("goal"):
                subtasks.append(
                    SubTask(
                        id=str(item.get("id", f"t{idx}")),
                        goal=str(item["goal"]),
                        runner_name=str(item.get("runner_name", "default")),
                        context=dict(item.get("context", {})),
                        depends_on=[str(d) for d in item.get("depends_on", [])],
                    )
                )
        return subtasks or default_decompose(task)

    return _decompose


def default_aggregate(task: str, results: list[SubTaskResult]) -> str:
    """默认汇总器：按子任务顺序拼接有效产出与失败摘要。"""
    del task
    lines: list[str] = []
    for res in results:
        if res.ok:
            lines.append(f"[{res.task_id}] {res.output}")
        else:
            reason = res.error or res.stopped_reason
            lines.append(f"[{res.task_id}] FAILED ({reason})")
    return "\n".join(lines)


def _extract_tokens(usage: dict[str, Any] | None) -> int:
    if not usage:
        return 0
    if "total_tokens" in usage:
        return int(usage["total_tokens"])
    return int(usage.get("input_tokens", usage.get("prompt_tokens", 0))) + int(
        usage.get("output_tokens", usage.get("completion_tokens", 0))
    )


def _normalize_output(raw: Any, handoff: Handoff, duration_s: float) -> SubTaskResult:
    """将子 runner 返回值统一转换为 SubTaskResult（兼容 RunResult / ToolResult / dict / str）。"""
    if isinstance(raw, SubTaskResult):
        raw.duration_s = duration_s if raw.duration_s == 0.0 else raw.duration_s
        return raw

    if isinstance(raw, ToolResult):
        return SubTaskResult(
            task_id=handoff.task_id,
            ok=raw.ok,
            output=raw.content,
            handoff=handoff,
            duration_s=duration_s,
            stopped_reason="done" if raw.ok else "error",
            error=raw.error,
        )

    if hasattr(raw, "final_text") and hasattr(raw, "stopped_reason"):
        usage = getattr(raw, "usage", None) or {}
        stopped = str(getattr(raw, "stopped_reason", "done"))
        ok = stopped == "done"
        msgs = list(getattr(raw, "messages", []) or [])
        return SubTaskResult(
            task_id=handoff.task_id,
            ok=ok,
            output=str(getattr(raw, "final_text", "")),
            handoff=handoff,
            tokens=_extract_tokens(usage),
            cost=float(usage.get("cost", 0.0)),
            duration_s=duration_s,
            stopped_reason=stopped,
            error=None if ok else stopped,
            messages=msgs,
        )

    if isinstance(raw, dict):
        usage = raw.get("usage") if isinstance(raw.get("usage"), dict) else None
        tokens = int(raw.get("tokens", _extract_tokens(usage)))
        cost = float(raw.get("cost", (usage or {}).get("cost", 0.0)))
        ok = bool(raw.get("ok", True))
        stopped = str(raw.get("stopped_reason", "done" if ok else "error"))
        return SubTaskResult(
            task_id=handoff.task_id,
            ok=ok,
            output=str(raw.get("output", raw.get("content", ""))),
            handoff=handoff,
            tokens=tokens,
            cost=cost,
            duration_s=duration_s,
            stopped_reason=stopped,
            error=raw.get("error"),
            artifacts=dict(raw.get("artifacts", {})),
            messages=list(raw.get("messages", [])),
        )

    return SubTaskResult(
        task_id=handoff.task_id,
        ok=True,
        output=str(raw),
        handoff=handoff,
        duration_s=duration_s,
        stopped_reason="done",
    )


class Orchestrator:
    """多 Agent 主控编排器：拆解、交接、串行/并行执行、全局预算与超时、汇总。"""

    def __init__(
        self,
        runners: SubRunner | dict[str, SubRunner],
        *,
        decomposer: Decomposer | None = None,
        aggregator: Aggregator | None = None,
        mode: ExecutionMode = "serial",
        max_workers: int = 4,
        max_tokens: int = 100_000,
        max_cost: float | None = None,
        timeout_s: float = 30.0,
        subtask_timeout_s: float | None = None,
        tracer: Any | None = None,
        budget_guard: Any | None = None,
    ) -> None:
        if callable(runners):
            self.runners: dict[str, SubRunner] = {"default": runners}
        else:
            self.runners = dict(runners)
        if not self.runners:
            raise ValueError("runners must not be empty")
        self.decomposer: Decomposer = decomposer or default_decompose
        self.aggregator: Aggregator = aggregator or default_aggregate
        self.mode: ExecutionMode = mode
        self.max_workers = max(1, int(max_workers))
        self.max_tokens = int(max_tokens)
        self.max_cost = max_cost
        self.timeout_s = float(timeout_s)
        self.subtask_timeout_s = subtask_timeout_s
        self.tracer = tracer
        self.budget_guard = budget_guard
        self._cancel_event = threading.Event()
        self._lock = threading.Lock()

    def cancel(self) -> None:
        """请求取消当前编排执行。"""
        self._cancel_event.set()

    def reset_cancel(self) -> None:
        """重置取消标记以便复用实例。"""
        self._cancel_event.clear()

    def _resolve_runner(self, name: str) -> SubRunner | None:
        if name in self.runners:
            return self.runners[name]
        if len(self.runners) == 1:
            return next(iter(self.runners.values()))
        return self.runners.get("default")

    def _budget_exceeded(self, total_tokens: int, total_cost: float) -> bool:
        if total_tokens >= self.max_tokens:
            return True
        if self.max_cost is not None and total_cost >= self.max_cost:
            return True
        if self.budget_guard is not None and getattr(self.budget_guard, "is_tripped", False):
            return True
        return False

    def _record_usage(self, tokens: int, cost: float) -> bool:
        """若配置了 BudgetGuard，上报消耗；若触发熔断返回 True。"""
        if self.budget_guard is None:
            return False
        try:
            self.budget_guard.record(tokens=tokens, cost=cost)
            return False
        except Exception:
            return True

    def _build_handoff(
        self,
        subtask: SubTask,
        *,
        shared_context: dict[str, Any],
        upstream_results: dict[str, SubTaskResult],
        history: list[Message],
        remaining_tokens: int,
        remaining_timeout: float,
    ) -> Handoff:
        ctx = dict(shared_context)
        ctx.update(subtask.context)
        artifacts: dict[str, Any] = {}
        upstream_outputs: dict[str, str] = {}
        dep_ids = subtask.depends_on or list(upstream_results.keys())
        for dep_id in dep_ids:
            dep = upstream_results.get(dep_id)
            if dep is not None and dep.ok:
                upstream_outputs[dep_id] = dep.output
                artifacts.update(dep.artifacts)
        if upstream_outputs:
            ctx["upstream_outputs"] = upstream_outputs

        eff_tokens = remaining_tokens
        if subtask.max_tokens is not None:
            eff_tokens = min(eff_tokens, subtask.max_tokens)
        eff_timeout = remaining_timeout
        if self.subtask_timeout_s is not None:
            eff_timeout = min(eff_timeout, self.subtask_timeout_s)
        if subtask.timeout_s is not None:
            eff_timeout = min(eff_timeout, subtask.timeout_s)

        return Handoff(
            task_id=subtask.id,
            goal=subtask.goal,
            sender="orchestrator",
            receiver=subtask.runner_name,
            context=ctx,
            messages=list(history),
            constraints={
                "remaining_tokens": max(0, eff_tokens),
                "timeout_s": max(0.0, eff_timeout),
            },
            artifacts=artifacts,
        )

    def _invoke_subtask(
        self,
        subtask: SubTask,
        handoff: Handoff,
        eff_timeout: float,
        parent_span_id: str | None = None,
    ) -> SubTaskResult:
        runner = self._resolve_runner(subtask.runner_name)
        if runner is None:
            return SubTaskResult(
                task_id=subtask.id,
                ok=False,
                output="",
                handoff=handoff,
                stopped_reason="error",
                error=f"unknown runner: {subtask.runner_name}",
            )

        t0 = time.monotonic()

        def _call() -> Any:
            if self.tracer is not None:
                with self.tracer.span(
                    "orchestrator.subtask",
                    attributes={"task_id": subtask.id, "runner": subtask.runner_name},
                    parent_id=parent_span_id,
                ):
                    return runner(handoff)
            return runner(handoff)

        if eff_timeout <= 0:
            return SubTaskResult(
                task_id=subtask.id,
                ok=False,
                output="",
                handoff=handoff,
                duration_s=0.0,
                stopped_reason="timeout",
                error="global timeout exceeded before start",
            )

        executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = executor.submit(_call)
        try:
            raw = future.result(timeout=eff_timeout)
            return _normalize_output(raw, handoff, time.monotonic() - t0)
        except concurrent.futures.TimeoutError:
            future.cancel()
            return SubTaskResult(
                task_id=subtask.id,
                ok=False,
                output="",
                handoff=handoff,
                duration_s=time.monotonic() - t0,
                stopped_reason="timeout",
                error=f"subtask {subtask.id} timed out after {eff_timeout:.2f}s",
            )
        except Exception as exc:
            return SubTaskResult(
                task_id=subtask.id,
                ok=False,
                output="",
                handoff=handoff,
                duration_s=time.monotonic() - t0,
                stopped_reason="error",
                error=f"{type(exc).__name__}: {exc}",
            )
        finally:
            executor.shutdown(wait=False)

    def _group_parallel_waves(self, subtasks: list[SubTask]) -> list[list[SubTask]]:
        """按 depends_on 将子任务划分为可并发执行的波次。"""
        known_ids = {st.id for st in subtasks}
        remaining = list(subtasks)
        completed: set[str] = set()
        waves: list[list[SubTask]] = []
        while remaining:
            ready = [
                st
                for st in remaining
                if all(dep not in known_ids or dep in completed for dep in st.depends_on)
            ]
            if not ready:
                raise ValueError("cyclic depends_on detected among subtasks")
            waves.append(ready)
            completed.update(st.id for st in ready)
            ready_ids = {st.id for st in ready}
            remaining = [st for st in remaining if st.id not in ready_ids]
        return waves

    def run(
        self,
        task: str,
        *,
        subtasks: list[SubTask] | None = None,
        mode: ExecutionMode | None = None,
        initial_context: dict[str, Any] | None = None,
    ) -> OrchestratorResult:
        """拆解任务并按串行或并行模式执行，受全局预算与超时约束。"""
        run_mode: ExecutionMode = mode or self.mode
        start_t = time.monotonic()
        deadline = start_t + self.timeout_s
        shared_context = dict(initial_context or {})
        history: list[Message] = [Message(role="user", content=task, name="orchestrator")]

        span_cm = (
            self.tracer.span(
                "orchestrator.run",
                attributes={"mode": run_mode, "max_tokens": self.max_tokens, "timeout_s": self.timeout_s},
            )
            if self.tracer is not None
            else nullcontext()
        )

        with span_cm:
            root_span_id = self.tracer.current_span_id() if self.tracer is not None else None
            plan = list(subtasks) if subtasks is not None else self.decomposer(task)
            results_by_id: dict[str, SubTaskResult] = {}
            total_tokens = 0
            total_cost = 0.0
            stopped_reason = "done"

            def _skip_remaining(pending: list[SubTask], reason: str) -> None:
                for st in pending:
                    if st.id in results_by_id:
                        continue
                    ho = Handoff(task_id=st.id, goal=st.goal, receiver=st.runner_name)
                    results_by_id[st.id] = SubTaskResult(
                        task_id=st.id,
                        ok=False,
                        output="",
                        handoff=ho,
                        stopped_reason=reason,
                        error=f"skipped due to {reason}",
                    )

            if run_mode == "serial":
                for idx, st in enumerate(plan):
                    if self._cancel_event.is_set():
                        stopped_reason = "cancelled"
                        _skip_remaining(plan[idx:], "cancelled")
                        break
                    if self._budget_exceeded(total_tokens, total_cost):
                        stopped_reason = "budget"
                        _skip_remaining(plan[idx:], "budget")
                        break
                    remaining_t = deadline - time.monotonic()
                    if remaining_t <= 0:
                        stopped_reason = "timeout"
                        _skip_remaining(plan[idx:], "timeout")
                        break

                    handoff = self._build_handoff(
                        st,
                        shared_context=shared_context,
                        upstream_results=results_by_id,
                        history=history,
                        remaining_tokens=self.max_tokens - total_tokens,
                        remaining_timeout=remaining_t,
                    )
                    eff_timeout = float(handoff.constraints["timeout_s"])
                    res = self._invoke_subtask(st, handoff, eff_timeout, parent_span_id=root_span_id)
                    results_by_id[st.id] = res
                    total_tokens += res.tokens
                    total_cost += res.cost
                    guard_tripped = self._record_usage(res.tokens, res.cost)

                    if res.ok:
                        history.append(Message(role="assistant", content=res.output, name=st.id))
                    if guard_tripped or self._budget_exceeded(total_tokens, total_cost):
                        if idx + 1 < len(plan) or guard_tripped or total_tokens > self.max_tokens or (
                            self.max_cost is not None and total_cost > self.max_cost
                        ):
                            stopped_reason = "budget"
                            _skip_remaining(plan[idx + 1 :], "budget")
                            break
                    if res.stopped_reason == "timeout" and time.monotonic() >= deadline:
                        stopped_reason = "timeout"
                        _skip_remaining(plan[idx + 1 :], "timeout")
                        break
            else:
                waves = self._group_parallel_waves(plan)
                for wave_idx, wave in enumerate(waves):
                    pending_all = [st for w in waves[wave_idx:] for st in w]
                    if self._cancel_event.is_set():
                        stopped_reason = "cancelled"
                        _skip_remaining(pending_all, "cancelled")
                        break
                    if self._budget_exceeded(total_tokens, total_cost):
                        stopped_reason = "budget"
                        _skip_remaining(pending_all, "budget")
                        break
                    remaining_t = deadline - time.monotonic()
                    if remaining_t <= 0:
                        stopped_reason = "timeout"
                        _skip_remaining(pending_all, "timeout")
                        break

                    handoffs = {
                        st.id: self._build_handoff(
                            st,
                            shared_context=shared_context,
                            upstream_results=results_by_id,
                            history=history,
                            remaining_tokens=self.max_tokens - total_tokens,
                            remaining_timeout=remaining_t,
                        )
                        for st in wave
                    }
                    worker_count = min(self.max_workers, len(wave))
                    pool = concurrent.futures.ThreadPoolExecutor(max_workers=worker_count)
                    futures: dict[concurrent.futures.Future[SubTaskResult], SubTask] = {}
                    try:
                        for st in wave:
                            ho = handoffs[st.id]
                            eff_t = float(ho.constraints["timeout_s"])
                            futures[
                                pool.submit(self._invoke_subtask, st, ho, eff_t, root_span_id)
                            ] = st

                        wave_wait = max(0.0, deadline - time.monotonic())
                        done_futs, not_done = concurrent.futures.wait(futures.keys(), timeout=wave_wait)
                        for fut in done_futs:
                            st = futures[fut]
                            res = fut.result()
                            results_by_id[st.id] = res
                            with self._lock:
                                total_tokens += res.tokens
                                total_cost += res.cost
                            guard_tripped = self._record_usage(res.tokens, res.cost)
                            if res.ok:
                                history.append(Message(role="assistant", content=res.output, name=st.id))
                            if guard_tripped:
                                stopped_reason = "budget"

                        if not_done:
                            stopped_reason = "timeout"
                            for fut in not_done:
                                fut.cancel()
                                st = futures[fut]
                                results_by_id[st.id] = SubTaskResult(
                                    task_id=st.id,
                                    ok=False,
                                    output="",
                                    handoff=handoffs[st.id],
                                    duration_s=time.monotonic() - start_t,
                                    stopped_reason="timeout",
                                    error=f"subtask {st.id} exceeded global timeout",
                                )
                    finally:
                        pool.shutdown(wait=False)

                    if stopped_reason in ("timeout", "budget"):
                        rest = [st for w in waves[wave_idx + 1 :] for st in w]
                        _skip_remaining(rest, stopped_reason)
                        break
                    if self._budget_exceeded(total_tokens, total_cost):
                        rest = [st for w in waves[wave_idx + 1 :] for st in w]
                        if rest or total_tokens > self.max_tokens or (
                            self.max_cost is not None and total_cost > self.max_cost
                        ):
                            stopped_reason = "budget"
                            _skip_remaining(rest, "budget")
                            break

            ordered_results = [results_by_id[st.id] for st in plan if st.id in results_by_id]
            if stopped_reason == "done":
                if ordered_results and all(r.stopped_reason == "timeout" for r in ordered_results):
                    stopped_reason = "timeout"
                elif any(not r.ok for r in ordered_results):
                    stopped_reason = "partial" if any(r.ok for r in ordered_results) else "error"

            final_output = self.aggregator(task, ordered_results)
            history.append(Message(role="assistant", content=final_output, name="orchestrator"))
            return OrchestratorResult(
                task=task,
                final_output=final_output,
                subtask_results=ordered_results,
                stopped_reason=stopped_reason,
                total_tokens=total_tokens,
                total_cost=total_cost,
                duration_s=time.monotonic() - start_t,
                messages=history,
            )
