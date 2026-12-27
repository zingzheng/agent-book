"""mini_agent 第21-23章模块离线单元测试（兼容 pytest 与 unittest）。"""

from __future__ import annotations

import sys
import tempfile
import threading
import time
import types
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# 确保仓库根目录在 sys.path 中
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# 遵循契约：优先导入真实的 mini_agent.types；独立单测环境下缺失时注入契约一致的内存桩。
try:
    import mini_agent.types as _types_mod  # noqa: F401
except ModuleNotFoundError:
    import mini_agent

    _stub = types.ModuleType("mini_agent.types")

    @dataclass
    class _Message:
        role: str
        content: str
        name: str | None = None
        tool_call_id: str | None = None

    @dataclass
    class _ToolCall:
        id: str
        name: str
        arguments: dict[str, Any]

    @dataclass
    class _ModelResponse:
        text: str | None
        tool_calls: list[_ToolCall]
        usage: dict[str, Any]

    @dataclass
    class _ToolResult:
        ok: bool
        content: str
        error: str | None = None

    _stub.Message = _Message  # type: ignore[attr-defined]
    _stub.ToolCall = _ToolCall  # type: ignore[attr-defined]
    _stub.ModelResponse = _ModelResponse  # type: ignore[attr-defined]
    _stub.ToolResult = _ToolResult  # type: ignore[attr-defined]
    sys.modules["mini_agent.types"] = _stub
    setattr(mini_agent, "types", _stub)

from mini_agent.evals import (  # noqa: E402
    EvalCase,
    EvalReport,
    EvalRunner,
    ScoringRule,
    diff_reports,
    pass_at_k,
    pass_pow_k,
)
from mini_agent.guard import (  # noqa: E402
    BudgetExceededError,
    BudgetGuard,
    CircuitBreaker,
    CircuitOpenError,
    IdempotencyStore,
)
from mini_agent.orchestrator import (  # noqa: E402
    Handoff,
    Orchestrator,
    SubTask,
    default_decompose,
    make_model_decomposer,
)
from mini_agent.tracing import Tracer  # noqa: E402
from mini_agent.types import Message, ModelResponse, ToolCall, ToolResult  # noqa: E402


class _MockModel:
    """遵循契约的模型回放桩。"""

    def __init__(self, script: list[ModelResponse]) -> None:
        self._script = list(script)
        self.calls: list[tuple[list[Message], list[dict[str, Any]]]] = []

    def complete(self, messages: list[Message], tools: list[dict[str, Any]]) -> ModelResponse:
        self.calls.append((list(messages), list(tools)))
        if not self._script:
            raise RuntimeError("MockModel script exhausted")
        return self._script.pop(0)


@dataclass
class _FakeRunResult:
    """遵循契约的 Runtime.run 返回对象桩。"""

    final_text: str
    messages: list[Message] = field(default_factory=list)
    steps: int = 1
    stopped_reason: str = "done"
    usage: dict[str, Any] = field(default_factory=dict)


class _FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, delta: float) -> None:
        self.now += delta


class TestOrchestrator(unittest.TestCase):
    """第21章：主控编排、交接包、并行/串行、预算与超时测试。"""

    def test_default_decompose_and_serial_handoff(self) -> None:
        seen_handoffs: list[Handoff] = []

        def worker(handoff: Handoff) -> dict[str, Any]:
            seen_handoffs.append(handoff)
            upstream = handoff.context.get("upstream_outputs", {})
            return {
                "output": f"handled:{handoff.goal}|prev={len(upstream)}",
                "tokens": 20,
                "cost": 0.01,
                "artifacts": {f"art_{handoff.task_id}": handoff.goal},
            }

        orch = Orchestrator(worker, mode="serial", max_tokens=200)
        res = orch.run("1. 收集需求\n2. 编写设计\n3. 输出摘要", initial_context={"env": "test"})

        self.assertEqual(res.stopped_reason, "done")
        self.assertEqual(len(res.subtask_results), 3)
        self.assertEqual(res.total_tokens, 60)
        self.assertAlmostEqual(res.total_cost, 0.03)
        self.assertEqual(seen_handoffs[0].context["env"], "test")
        self.assertIn("t1", seen_handoffs[1].context["upstream_outputs"])
        self.assertEqual(seen_handoffs[2].artifacts["art_t1"], "收集需求")
        self.assertEqual(seen_handoffs[2].artifacts["art_t2"], "编写设计")
        self.assertGreaterEqual(len(seen_handoffs[2].messages), 3)

        msg = seen_handoffs[1].to_message()
        self.assertEqual(msg.role, "user")
        self.assertIn("编写设计", msg.content)
        self.assertEqual(seen_handoffs[1].to_dict()["task_id"], "t2")

    def test_parallel_execution_and_dependency_waves(self) -> None:
        barrier = threading.Barrier(2, timeout=2.0)

        def worker(handoff: Handoff) -> dict[str, Any]:
            if handoff.task_id in ("a", "b"):
                barrier.wait()
                return {
                    "output": f"done-{handoff.task_id}",
                    "artifacts": {handoff.task_id: handoff.task_id.upper()},
                    "tokens": 10,
                }
            return {
                "output": f"merged:{handoff.artifacts.get('a')}+{handoff.artifacts.get('b')}",
                "tokens": 15,
            }

        subtasks = [
            SubTask(id="a", goal="branch A"),
            SubTask(id="b", goal="branch B"),
            SubTask(id="c", goal="merge", depends_on=["a", "b"]),
        ]
        orch = Orchestrator(worker, mode="parallel", max_workers=2)
        res = orch.run("parallel workflow", subtasks=subtasks)

        self.assertEqual(res.stopped_reason, "done")
        self.assertEqual([r.task_id for r in res.subtask_results], ["a", "b", "c"])
        self.assertEqual(res.subtask_results[2].output, "merged:A+B")
        self.assertEqual(res.total_tokens, 35)

    def test_model_decomposer_and_multi_runner_routing(self) -> None:
        model = _MockModel(
            [
                ModelResponse(
                    text='[{"id": "r1", "goal": "查资料", "runner_name": "research"}, '
                    '{"id": "w1", "goal": "写结论", "runner_name": "writer", "depends_on": ["r1"]}]',
                    tool_calls=[],
                    usage={"total_tokens": 30},
                )
            ]
        )
        decomposer = make_model_decomposer(model)
        orch = Orchestrator(
            {
                "research": lambda h: _FakeRunResult(
                    final_text=f"facts({h.goal})",
                    messages=[Message(role="assistant", content="facts")],
                    steps=1,
                    stopped_reason="done",
                    usage={"input_tokens": 10, "output_tokens": 15},
                ),
                "writer": lambda h: ToolResult(
                    ok=True,
                    content=f"report({h.context['upstream_outputs']['r1']})",
                ),
            },
            decomposer=decomposer,
            mode="serial",
        )
        res = orch.run("调研并总结")
        self.assertEqual(len(model.calls), 1)
        self.assertEqual(res.stopped_reason, "done")
        self.assertEqual(res.total_tokens, 25)
        self.assertIn("report(facts(查资料))", res.final_output)

    def test_global_budget_and_budget_guard_stop(self) -> None:
        guard = BudgetGuard(max_cost=0.05)

        def expensive_worker(handoff: Handoff) -> dict[str, Any]:
            return {"output": handoff.goal, "tokens": 60, "cost": 0.04}

        orch = Orchestrator(
            expensive_worker,
            mode="serial",
            max_tokens=100,
            budget_guard=guard,
        )
        res = orch.run("step1; step2; step3")
        self.assertEqual(res.stopped_reason, "budget")
        self.assertTrue(res.subtask_results[0].ok)
        self.assertFalse(res.subtask_results[2].ok)
        self.assertEqual(res.subtask_results[2].stopped_reason, "budget")

    def test_global_timeout_serial_and_parallel(self) -> None:
        def slow_worker(handoff: Handoff) -> str:
            time.sleep(0.25)
            return handoff.goal

        orch_serial = Orchestrator(slow_worker, mode="serial", timeout_s=0.06)
        res_s = orch_serial.run("a; b")
        self.assertEqual(res_s.stopped_reason, "timeout")
        self.assertFalse(res_s.subtask_results[0].ok)

        orch_par = Orchestrator(slow_worker, mode="parallel", timeout_s=0.06, max_workers=2)
        res_p = orch_par.run("a; b")
        self.assertEqual(res_p.stopped_reason, "timeout")
        self.assertTrue(all(not r.ok for r in res_p.subtask_results))

    def test_cancel_and_tracer_parent_hierarchy(self) -> None:
        tracer = Tracer(trace_id="orch-trace")
        orch = Orchestrator(lambda h: f"ok:{h.goal}", mode="parallel", tracer=tracer)
        res = orch.run("x; y")
        self.assertEqual(res.stopped_reason, "done")

        replay = tracer.replay()
        roots = replay.children_of(None)
        self.assertEqual(len(roots), 1)
        self.assertEqual(roots[0].name, "orchestrator.run")
        children = replay.children_of(roots[0].span_id)
        self.assertEqual(len(children), 2)

        orch.cancel()
        res_cancel = orch.run("z")
        self.assertEqual(res_cancel.stopped_reason, "cancelled")
        self.assertEqual(default_decompose("单项任务")[0].goal, "单项任务")

    def test_error_isolation_cyclic_deps_and_direct_max_cost(self) -> None:
        # 子任务异常与未知 runner 被隔离记录，不导致主控崩溃
        def flaky_runner(handoff: Handoff) -> str:
            if handoff.task_id == "t2":
                raise RuntimeError("worker crashed")
            return f"ok:{handoff.task_id}"

        subtasks = [
            SubTask(id="t1", goal="good", runner_name="worker"),
            SubTask(id="t2", goal="bad", runner_name="worker"),
            SubTask(id="t3", goal="missing", runner_name="nonexistent"),
        ]
        # 配置多个 runner 以验证未知 runner_name 返回结构化错误
        orch_multi = Orchestrator(
            {"worker": flaky_runner, "other": lambda h: h.goal},
            mode="serial",
        )
        res = orch_multi.run("mixed", subtasks=subtasks)
        self.assertEqual(res.stopped_reason, "partial")
        self.assertTrue(res.subtask_results[0].ok)
        self.assertFalse(res.subtask_results[1].ok)
        self.assertIn("worker crashed", res.subtask_results[1].error or "")
        self.assertFalse(res.subtask_results[2].ok)
        self.assertIn("unknown runner", res.subtask_results[2].error or "")

        # 循环依赖应抛出 ValueError
        cyclic = [
            SubTask(id="a", goal="A", depends_on=["b"]),
            SubTask(id="b", goal="B", depends_on=["a"]),
        ]
        with self.assertRaises(ValueError):
            Orchestrator(flaky_runner, mode="parallel").run("cycle", subtasks=cyclic)

        # 不挂 BudgetGuard 时 Orchestrator 自身 max_cost 也应生效
        res_cost = Orchestrator(
            lambda h: {"output": h.goal, "cost": 0.06},
            mode="serial",
            max_cost=0.10,
        ).run("s1; s2; s3")
        self.assertEqual(res_cost.stopped_reason, "budget")
        self.assertEqual(res_cost.subtask_results[2].stopped_reason, "budget")


class TestEvals(unittest.TestCase):
    """第22章：版本化用例、确定性断言、规则评分、pass^k 与回归 diff 测试。"""

    def test_deterministic_assertions_and_run_result_normalization(self) -> None:
        case = EvalCase(
            id="calc-1",
            version="1.0",
            task="计算 6 * 7",
            must_contain=["42"],
            must_not_contain=["error"],
            regex_patterns=[r"\b42\b"],
            expected_tools=["calculator"],
            max_steps=3,
            max_tokens=500,
            assertions=[("non_empty", lambda out: len(out.text.strip()) > 0)],
        )

        def subject(task: str) -> _FakeRunResult:
            del task
            return _FakeRunResult(
                final_text="结果是 42",
                messages=[
                    Message(role="tool", name="calculator", content="42", tool_call_id="tc1"),
                    Message(role="assistant", content="结果是 42"),
                ],
                steps=2,
                stopped_reason="done",
                usage={"input_tokens": 80, "output_tokens": 20},
            )

        runner = EvalRunner(suite_version="v1")
        summary = runner.run_case(subject, case, k=2)
        self.assertEqual(summary.passed_count, 2)
        self.assertEqual(summary.pass_pow_k, 1.0)
        self.assertEqual(summary.avg_score, 1.0)

    def test_weighted_scoring_rules_and_threshold(self) -> None:
        case = EvalCase(
            id="style-1",
            version="1.1",
            task="写一段总结",
            rules=[
                ScoringRule("has_title", lambda o: 1.0 if o.text.startswith("#") else 0.0, weight=2.0),
                ScoringRule("short", lambda o: 1.0 if len(o.text) <= 20 else 0.5, weight=1.0),
            ],
            pass_threshold=0.8,
        )
        runner = EvalRunner()
        ok_summary = runner.run_case(lambda _: "# 简短总结", case, k=1)
        self.assertEqual(ok_summary.passed_count, 1)
        self.assertAlmostEqual(ok_summary.avg_score, 1.0)

        low_summary = runner.run_case(lambda _: "没有标题且非常非常非常长的一段输出文本内容", case, k=1)
        self.assertEqual(low_summary.passed_count, 0)
        self.assertAlmostEqual(low_summary.avg_score, 0.5 / 3.0)

    def test_pass_pow_k_and_pass_at_k_math(self) -> None:
        self.assertAlmostEqual(pass_pow_k(5, 4, 3), 0.4)
        self.assertAlmostEqual(pass_pow_k(3, 2, 3), 0.0)
        self.assertAlmostEqual(pass_pow_k(3, 3, 3), 1.0)
        self.assertAlmostEqual(pass_at_k(5, 3, 2), 0.9)
        self.assertAlmostEqual(pass_at_k(5, 0, 2), 0.0)

        # 模拟一个 4 次试验中只通过 3 次的波动型 Agent
        outcomes = iter(["OK", "OK", "FAIL", "OK"])
        case = EvalCase(id="flaky-1", task="ping", expected="OK")
        runner = EvalRunner()
        summary = runner.run_case(lambda _: next(outcomes), case, k=2, n=4)
        self.assertEqual(summary.passed_count, 3)
        self.assertAlmostEqual(summary.pass_rate, 0.75)
        self.assertAlmostEqual(summary.pass_pow_k, 0.5)  # C(3,2)/C(4,2) = 3/6
        self.assertAlmostEqual(summary.pass_at_k, 1.0)

    def test_versioned_cases_and_regression_diff_report(self) -> None:
        base_cases = [
            EvalCase(id="c1", version="1.0", task="t1", expected="A"),
            EvalCase(id="c2", version="1.0", task="t2", expected="B"),
            EvalCase(id="c3", version="1.0", task="t3", expected="C"),
            EvalCase(id="c4", version="1.0", task="t4", expected="D"),
        ]
        cand_cases = [
            EvalCase(id="c1", version="1.0", task="t1", expected="A"),  # regressed
            EvalCase(id="c2", version="2.0", task="t2", expected="B"),  # improved + version changed
            EvalCase(id="c3", version="1.0", task="t3", expected="C"),  # unchanged
            EvalCase(id="c5", version="1.0", task="t5", expected="E"),  # added (c4 removed)
        ]

        base_answers = {"t1": "A", "t2": "WRONG", "t3": "C", "t4": "D"}
        cand_answers = {"t1": "WRONG", "t2": "B", "t3": "C", "t5": "E"}

        base_report = EvalRunner(suite_version="v1").run(lambda t: base_answers[t], base_cases, k=2)
        # 验证 JSON 往返序列化后可用于回归对比
        reloaded_base = EvalReport.from_dict(__import__("json").loads(base_report.to_json()))
        cand_report = EvalRunner(suite_version="v2").run(lambda t: cand_answers[t], cand_cases, k=2)

        diff = diff_reports(reloaded_base, cand_report)
        self.assertTrue(diff.has_regression)
        self.assertEqual([d.case_id for d in diff.regressed], ["c1"])
        self.assertEqual([d.case_id for d in diff.improved], ["c2"])
        self.assertEqual([d.case_id for d in diff.unchanged], ["c3"])
        self.assertEqual([d.case_id for d in diff.added], ["c5"])
        self.assertEqual([d.case_id for d in diff.removed], ["c4"])
        self.assertEqual([d.case_id for d in diff.version_changed], ["c2"])

        md = diff.format_markdown()
        self.assertIn("Regression detected: **YES**", md)
        self.assertIn("`c1`", md)
        self.assertIn("c2 (1.0->2.0)", md)
        self.assertTrue(EvalRunner.diff(reloaded_base, cand_report).to_dict()["has_regression"])

    def test_subject_exception_and_toolcall_objects(self) -> None:
        case_err = EvalCase(id="e1", task="crash", expected="ok")
        summary_err = EvalRunner().run_case(
            lambda _: (_ for _ in ()).throw(RuntimeError("agent failed")),
            case_err,
            k=1,
        )
        self.assertEqual(summary_err.passed_count, 0)
        self.assertIn("agent failed", summary_err.trials[0].output.error or "")

        case_tool = EvalCase(id="e2", task="lookup", expected_tools=["search"], must_contain=["done"])
        summary_tool = EvalRunner().run_case(
            lambda _: {
                "text": "done",
                "tool_calls": [ToolCall(id="c1", name="search", arguments={"q": "x"})],
            },
            case_tool,
            k=1,
        )
        self.assertEqual(summary_tool.passed_count, 1)


class TestTracing(unittest.TestCase):
    """第22章：Tracer span 记录、JSON 导出与离线回放读取测试。"""

    def test_span_recording_export_and_replay(self) -> None:
        clock = _FakeClock(start=100.0)
        tracer = Tracer(trace_id="trace-demo", metadata={"agent": "mini"}, clock=clock)

        with tracer.span("agent.run", attributes={"task": "demo"}) as root:
            clock.advance(0.05)
            with tracer.span(
                "tool.call",
                attributes={"call": ToolCall(id="1", name="search", arguments={"q": "agent"})},
            ) as child_ok:
                child_ok.add_event("cache_miss", {"key": "q1"}, timestamp=clock())
                clock.advance(0.1)
                child_ok.set_attribute("result", ToolResult(ok=True, content="hit"))

            clock.advance(0.05)
            with self.assertRaises(ValueError):
                with tracer.span("tool.call", attributes={"name": "write"}):
                    clock.advance(0.02)
                    raise ValueError("disk full")

            root.set_attribute("last_message", Message(role="assistant", content="done"))
            clock.advance(0.03)

        # 使用当前 tests 目录内的临时目录测试文件导出与回放读取
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp_dir:
            trace_file = Path(tmp_dir) / "trace.json"
            exported = tracer.export_json(trace_file)
            self.assertIn("trace-demo", exported)

            loaded = Tracer.load_json(trace_file)
            replay = loaded.replay()

            self.assertEqual(loaded.trace_id, "trace-demo")
            self.assertEqual(len(replay.spans), 3)
            roots = replay.children_of(None)
            self.assertEqual(len(roots), 1)
            self.assertEqual(roots[0].name, "agent.run")
            self.assertAlmostEqual(roots[0].duration_ms or 0.0, 250.0, places=3)

            children = replay.children_of(roots[0].span_id)
            self.assertEqual(len(children), 2)
            self.assertEqual(children[0].attributes["call"]["name"], "search")
            self.assertEqual(len(children[0].events), 1)

            errors = replay.find_errors()
            self.assertEqual(len(errors), 1)
            self.assertIn("ValueError: disk full", errors[0].error or "")

            timeline = replay.timeline()
            self.assertEqual([t["name"] for t in timeline], ["agent.run", "tool.call", "tool.call"])
            summary = replay.summary()
            self.assertEqual(summary["span_count"], 3)
            self.assertEqual(summary["error_count"], 1)
            self.assertEqual(summary["by_name"]["tool.call"], 2)

    def test_manual_start_end_span_and_from_json(self) -> None:
        clock = _FakeClock(start=500.0)
        tracer = Tracer(trace_id="manual-trace", clock=clock)
        sp = tracer.start_span("llm.complete", attributes={"model": "mock"})
        clock.advance(0.12)
        tracer.end_span(sp, attributes={"tokens": 42})

        raw = tracer.export_json()
        reloaded = Tracer.from_json(raw)
        spans = list(reloaded.replay().iter_spans("llm.complete"))
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0].status, "ok")
        self.assertEqual(spans[0].attributes["tokens"], 42)
        self.assertAlmostEqual(spans[0].duration_ms or 0.0, 120.0, places=3)


class TestGuard(unittest.TestCase):
    """第23章：BudgetGuard、IdempotencyStore 与 CircuitBreaker 测试。"""

    def test_budget_guard_tokens_and_cost_trip(self) -> None:
        guard = BudgetGuard(
            max_cost=0.10,
            max_tokens=1000,
            price_per_1k_input=0.05,
            price_per_1k_output=0.10,
        )
        snap = guard.record(usage={"input_tokens": 400, "output_tokens": 200})
        self.assertFalse(snap.tripped)
        self.assertEqual(snap.tokens_used, 600)
        self.assertAlmostEqual(snap.cost_used, 0.04)
        self.assertEqual(guard.remaining_tokens, 400)

        with self.assertRaises(BudgetExceededError):
            guard.check(extra_tokens=500)

        with self.assertRaises(BudgetExceededError):
            guard.record(usage={"input_tokens": 200, "output_tokens": 600})

        self.assertTrue(guard.is_tripped)
        with self.assertRaises(BudgetExceededError):
            guard.check()

        guard.reset()
        self.assertFalse(guard.is_tripped)
        self.assertEqual(guard.tokens_used, 0)

    def test_idempotency_store_dedup_ttl_and_concurrency(self) -> None:
        clock = _FakeClock(start=50.0)
        store = IdempotencyStore(ttl_s=10.0, clock=clock)

        k1 = IdempotencyStore.make_key("transfer", {"amount": 100, "to": "u1"}, scope="req-1")
        k2 = IdempotencyStore.make_key("transfer", {"to": "u1", "amount": 100}, scope="req-1")
        self.assertEqual(k1, k2)

        calls = 0

        def side_effect() -> ToolResult:
            nonlocal calls
            calls += 1
            return ToolResult(ok=True, content=f"tx-{calls}")

        r1, dup1 = store.execute(k1, side_effect)
        r2, dup2 = store.execute(k1, side_effect)
        self.assertFalse(dup1)
        self.assertTrue(dup2)
        self.assertEqual(r1.content, "tx-1")
        self.assertEqual(r2.content, "tx-1")
        self.assertEqual(calls, 1)

        # 异常不应被缓存，允许后续重试成功
        with self.assertRaises(RuntimeError):
            store.execute("err-key", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
        self.assertFalse(store.contains("err-key"))

        # TTL 过期后应重新执行
        clock.advance(11.0)
        r3, dup3 = store.execute(k1, side_effect)
        self.assertFalse(dup3)
        self.assertEqual(r3.content, "tx-2")
        self.assertEqual(calls, 2)

        # 并发同 key 只执行一次
        concurrent_calls = 0
        lock = threading.Lock()
        barrier = threading.Barrier(3, timeout=2.0)

        def slow_once() -> str:
            nonlocal concurrent_calls
            time.sleep(0.03)
            with lock:
                concurrent_calls += 1
                return f"val-{concurrent_calls}"

        results: list[tuple[str, bool]] = []

        def worker() -> None:
            barrier.wait()
            res = store.execute("race-key", slow_once)
            with lock:
                results.append(res)

        threads = [threading.Thread(target=worker) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(concurrent_calls, 1)
        self.assertEqual([v for v, _ in results], ["val-1", "val-1", "val-1"])
        self.assertEqual(sum(1 for _, dup in results if dup), 2)

    def test_circuit_breaker_failure_rate_and_half_open_recovery(self) -> None:
        clock = _FakeClock(start=200.0)
        cb = CircuitBreaker(
            failure_rate_threshold=0.5,
            min_samples=4,
            window_size=4,
            recovery_timeout_s=15.0,
            half_open_max_calls=2,
            clock=clock,
        )

        # 4 次样本中 2 次失败（1次异常 + 1次 ToolResult(ok=False)）达到 50% 触发 open
        self.assertEqual(cb.call(lambda: ToolResult(ok=True, content="ok")).ok, True)
        self.assertEqual(cb.call(lambda: ToolResult(ok=True, content="ok")).ok, True)
        self.assertEqual(cb.call(lambda: ToolResult(ok=False, content="", error="timeout")).ok, False)
        self.assertEqual(cb.state, "closed")

        with self.assertRaises(RuntimeError):
            cb.call(lambda: (_ for _ in ()).throw(RuntimeError("upstream 503")))

        self.assertEqual(cb.state, "open")
        self.assertAlmostEqual(cb.failure_rate, 0.5)

        # open 态快速失败
        with self.assertRaises(CircuitOpenError):
            cb.call(lambda: "should-not-run")

        # 经过恢复冷却期进入 half_open；试探失败立刻回到 open
        clock.advance(15.0)
        self.assertEqual(cb.state, "half_open")
        cb.call(lambda: ToolResult(ok=False, content="", error="still down"))
        self.assertEqual(cb.state, "open")

        # 再次冷却进入 half_open；验证半开配额限制及连续 2 次试探成功恢复 closed
        clock.advance(15.0)
        self.assertEqual(cb.state, "half_open")
        self.assertTrue(cb.allow_request())
        self.assertTrue(cb.allow_request())
        self.assertFalse(cb.allow_request())  # 已达 half_open_max_calls=2 配额上限
        cb.record_success()
        self.assertEqual(cb.state, "half_open")
        cb.record_success()
        self.assertEqual(cb.state, "closed")
        self.assertEqual(cb.stats()["samples"], 0)

        # 滑动窗口淘汰旧失败后不触发熔断
        cb.record_failure()
        for _ in range(4):
            cb.record_success()
        self.assertEqual(cb.state, "closed")
        self.assertAlmostEqual(cb.failure_rate, 0.0)


if __name__ == "__main__":
    unittest.main()
