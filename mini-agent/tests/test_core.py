"""mini_agent 核心模块离线单元测试。

对应《驾驭 Agent》第 17-18 章：覆盖 types、model、tools、sandbox、runtime
全部接口契约、安全边界与护栏行为。零网络、零外部依赖，同时兼容
pytest 与标准库 unittest。
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from typing import Any

from mini_agent import (
    Message,
    MockModel,
    Model,
    ModelResponse,
    RunResult,
    Runtime,
    RuntimeState,
    SandboxError,
    SandboxedFS,
    ToolCall,
    ToolRegistry,
    ToolResult,
    TransientModelError,
    register_fs_tools,
)


class TestTypes(unittest.TestCase):
    """验证第 17 章核心数据结构契约。"""

    def test_dataclasses_construction_and_defaults(self) -> None:
        msg = Message(role="user", content="hello")
        self.assertEqual(msg.role, "user")
        self.assertEqual(msg.content, "hello")
        self.assertIsNone(msg.name)
        self.assertIsNone(msg.tool_call_id)

        tool_msg = Message("tool", "ok", name="echo", tool_call_id="c1")
        self.assertEqual(tool_msg.name, "echo")
        self.assertEqual(tool_msg.tool_call_id, "c1")

        call_a = ToolCall(id="1", name="echo", arguments={"text": "hi"})
        call_b = ToolCall(id="2", name="noop")
        self.assertEqual(call_a.arguments, {"text": "hi"})
        self.assertEqual(call_b.arguments, {})
        call_b.arguments["k"] = 1
        self.assertEqual(ToolCall(id="3", name="noop").arguments, {})

        resp = ModelResponse(text="done", tool_calls=[], usage={"total_tokens": 5})
        self.assertEqual(resp.text, "done")
        self.assertEqual(resp.tool_calls, [])
        self.assertEqual(resp.usage["total_tokens"], 5)

        res_ok = ToolResult(ok=True, content="42")
        self.assertTrue(res_ok.ok)
        self.assertEqual(res_ok.content, "42")
        self.assertIsNone(res_ok.error)

        res_err = ToolResult(False, "", "boom")
        self.assertFalse(res_err.ok)
        self.assertEqual(res_err.error, "boom")

        run_res = RunResult("final", [msg], 1, "done", {"total_tokens": 5})
        self.assertEqual(run_res.stopped_reason, "done")
        self.assertEqual(run_res.steps, 1)


class TestModel(unittest.TestCase):
    """验证第 17 章 Model 协议与 MockModel 回放行为。"""

    def test_mock_model_replays_records_snapshots_and_exhausts(self) -> None:
        r1 = ModelResponse(text="step1", tool_calls=[], usage={"total_tokens": 10})
        r2 = ModelResponse(text="step2", tool_calls=[], usage={"total_tokens": 20})
        model = MockModel([r1, r2])

        self.assertIsInstance(model, Model)
        self.assertEqual(model.remaining, 2)

        msgs = [Message(role="user", content="hi")]
        tools = [{"name": "echo", "description": "echo", "parameters": {}}]

        out1 = model.complete(msgs, tools)
        self.assertEqual(out1, r1)
        self.assertEqual(model.remaining, 1)

        # 修改原列表不应污染已记录的历史快照
        msgs.append(Message(role="assistant", content="step1"))
        out2 = model.complete(msgs, tools)
        self.assertEqual(out2, r2)
        self.assertEqual(model.remaining, 0)

        self.assertEqual(len(model.calls), 2)
        self.assertEqual(len(model.calls[0]["messages"]), 1)
        self.assertEqual(len(model.calls[1]["messages"]), 2)

        with self.assertRaises(RuntimeError):
            model.complete(msgs, tools)

    def test_mock_model_can_raise_scripted_exception(self) -> None:
        model = MockModel([TransientModelError("temporary overload")])
        with self.assertRaises(TransientModelError):
            model.complete([Message(role="user", content="ping")], [])


class TestToolRegistry(unittest.TestCase):
    """验证第 17 章工具注册、参数校验、权限分级与异常兜底。"""

    def setUp(self) -> None:
        self.registry = ToolRegistry()
        self.written: list[str] = []

        self.registry.register(
            name="add",
            description="Add two integers.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "a": {"type": "integer", "minimum": 0},
                    "b": {"type": "integer", "maximum": 100},
                    "mode": {"type": "string", "enum": ["sum", "verbose"]},
                },
                "required": ["a", "b"],
                "additionalProperties": False,
            },
            fn=lambda args: ToolResult(ok=True, content=str(args["a"] + args["b"])),
            permission="read",
        )
        self.registry.register(
            name="save_note",
            description="Save a note.",
            parameters_schema={
                "type": "object",
                "properties": {"text": {"type": "string", "minLength": 1}},
                "required": ["text"],
            },
            fn=self._save_note,
            permission="write",
        )

    def _save_note(self, args: dict[str, Any]) -> ToolResult:
        self.written.append(args["text"])
        return ToolResult(ok=True, content="saved")

    def test_registration_validation_and_schemas(self) -> None:
        self.assertIn("add", self.registry)
        self.assertEqual(len(self.registry), 2)
        schemas = self.registry.schemas()
        self.assertEqual([s["name"] for s in schemas], ["add", "save_note"])
        # 修改导出 schema 不应影响内部状态
        schemas[0]["parameters"]["required"].append("hacked")
        self.assertEqual(self.registry.schemas()[0]["parameters"]["required"], ["a", "b"])

        with self.assertRaises(ValueError):
            self.registry.register("bad", "desc", {}, lambda _: ToolResult(True), permission="admin")
        with self.assertRaises(ValueError):
            self.registry.register("   ", "desc", {}, lambda _: ToolResult(True))
        with self.assertRaises(TypeError):
            self.registry.register("nc", "desc", {}, "not-callable")  # type: ignore[arg-type]

    def test_read_and_write_permissions(self) -> None:
        res = self.registry.call(ToolCall("1", "add", {"a": 2, "b": 3}), allow_write=False)
        self.assertTrue(res.ok)
        self.assertEqual(res.content, "5")

        denied = self.registry.call(
            ToolCall("2", "save_note", {"text": "hello"}), allow_write=False
        )
        self.assertFalse(denied.ok)
        self.assertIn("permission_denied", denied.error or "")
        self.assertEqual(self.written, [])

        allowed = self.registry.call(
            ToolCall("3", "save_note", {"text": "hello"}), allow_write=True
        )
        self.assertTrue(allowed.ok)
        self.assertEqual(self.written, ["hello"])

    def test_unknown_tool_and_argument_validation_errors(self) -> None:
        unknown = self.registry.call(ToolCall("1", "nope", {}), allow_write=True)
        self.assertFalse(unknown.ok)
        self.assertIn("unknown_tool", unknown.error or "")

        missing = self.registry.call(ToolCall("2", "add", {"a": 1}), allow_write=False)
        self.assertFalse(missing.ok)
        self.assertIn("missing_argument", missing.error or "")

        # Python 中 bool 是 int 子类，必须拒绝将 True 当作 integer
        bool_as_int = self.registry.call(
            ToolCall("3", "add", {"a": True, "b": 2}), allow_write=False
        )
        self.assertFalse(bool_as_int.ok)
        self.assertIn("invalid_arguments", bool_as_int.error or "")

        bad_enum = self.registry.call(
            ToolCall("4", "add", {"a": 1, "b": 2, "mode": "bad"}), allow_write=False
        )
        self.assertFalse(bad_enum.ok)
        self.assertIn("invalid_arguments", bad_enum.error or "")

        out_of_range = self.registry.call(
            ToolCall("5", "add", {"a": -1, "b": 2}), allow_write=False
        )
        self.assertFalse(out_of_range.ok)

        extra_key = self.registry.call(
            ToolCall("6", "add", {"a": 1, "b": 2, "extra": 3}), allow_write=False
        )
        self.assertFalse(extra_key.ok)
        self.assertIn("unexpected", extra_key.error or "")

        non_dict = self.registry.call(
            ToolCall("7", "add", ["a", "b"]),  # type: ignore[arg-type]
            allow_write=False,
        )
        self.assertFalse(non_dict.ok)

    def test_tool_exception_and_invalid_return_are_contained(self) -> None:
        def boom(_: dict[str, Any]) -> ToolResult:
            raise ZeroDivisionError("cannot divide")

        self.registry.register("boom", "Raises error", {}, boom, permission="read")
        res = self.registry.call(ToolCall("1", "boom", {}), allow_write=False)
        self.assertFalse(res.ok)
        self.assertIn("ZeroDivisionError", res.error or "")

        self.registry.register(
            "bad_return",
            "Returns wrong type",
            {},
            lambda _: "raw string",  # type: ignore[return-value]
            permission="read",
        )
        bad_res = self.registry.call(ToolCall("2", "bad_return", {}), allow_write=False)
        self.assertFalse(bad_res.ok)
        self.assertIn("expected ToolResult", bad_res.error or "")


class TestSandboxedFS(unittest.TestCase):
    """验证第 17 章文件沙箱的目录边界、穿越拦截与只读模式。"""

    def test_confined_read_write_list_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fs = SandboxedFS(tmp)
            written = fs.write_text("notes/hello.txt", "hello sandbox")
            self.assertEqual(written, len("hello sandbox"))
            self.assertTrue(fs.exists("notes/hello.txt"))
            self.assertEqual(fs.read_text("notes/hello.txt"), "hello sandbox")
            self.assertEqual(fs.list_dir("."), ["notes"])
            self.assertEqual(fs.list_dir("notes"), ["hello.txt"])

            with self.assertRaises(SandboxError):
                fs.read_text("notes/hello.txt", max_bytes=4)

            fs.delete("notes/hello.txt")
            self.assertFalse(fs.exists("notes/hello.txt"))

    def test_path_traversal_and_symlink_escape_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as outer:
            root = Path(outer) / "workspace"
            root.mkdir()
            secret = Path(outer) / "secret.txt"
            secret.write_text("top-secret", encoding="utf-8")

            fs = SandboxedFS(root)

            for attack in ("../secret.txt", "sub/../../secret.txt", "/etc/passwd", "a\x00b"):
                with self.assertRaises(SandboxError, msg=f"failed to block {attack!r}"):
                    fs.read_text(attack)
                with self.assertRaises(SandboxError, msg=f"failed to block write {attack!r}"):
                    fs.write_text(attack, "pwn")

            # 符号链接逃逸（文件与目录）
            link_file = root / "leak.txt"
            os.symlink(secret, link_file)
            with self.assertRaises(SandboxError):
                fs.read_text("leak.txt")
            with self.assertRaises(SandboxError):
                fs.write_text("leak.txt", "overwrite")

            outside_dir = Path(outer) / "outside_dir"
            outside_dir.mkdir()
            link_dir = root / "escape_dir"
            os.symlink(outside_dir, link_dir)
            with self.assertRaises(SandboxError):
                fs.write_text("escape_dir/pwn.txt", "nope")

            # 不允许覆盖或删除根目录自身
            with self.assertRaises(SandboxError):
                fs.write_text(".", "nope")
            with self.assertRaises(SandboxError):
                fs.delete(".")

    def test_read_only_mode_and_invalid_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "doc.txt").write_text("readonly content", encoding="utf-8")
            ro_fs = SandboxedFS(tmp, read_only=True)
            self.assertTrue(ro_fs.read_only)
            self.assertEqual(ro_fs.read_text("doc.txt"), "readonly content")
            self.assertEqual(ro_fs.list_dir("."), ["doc.txt"])

            with self.assertRaises(SandboxError):
                ro_fs.write_text("new.txt", "data")
            with self.assertRaises(SandboxError):
                ro_fs.mkdir("subdir")
            with self.assertRaises(SandboxError):
                ro_fs.delete("doc.txt")

            with self.assertRaises(SandboxError):
                SandboxedFS(Path(tmp) / "does_not_exist")
            with self.assertRaises(SandboxError):
                SandboxedFS(Path(tmp) / "doc.txt")

    def test_register_fs_tools_integration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fs = SandboxedFS(tmp)
            fs.write_text("a.txt", "alpha")
            reg = ToolRegistry()
            register_fs_tools(reg, fs)

            read_ok = reg.call(ToolCall("1", "read_file", {"path": "a.txt"}), allow_write=False)
            self.assertTrue(read_ok.ok)
            self.assertEqual(read_ok.content, "alpha")

            escape = reg.call(
                ToolCall("2", "read_file", {"path": "../outside.txt"}), allow_write=False
            )
            self.assertFalse(escape.ok)
            self.assertIn("SandboxError", escape.error or "")

            write_denied = reg.call(
                ToolCall("3", "write_file", {"path": "b.txt", "content": "beta"}),
                allow_write=False,
            )
            self.assertFalse(write_denied.ok)
            self.assertIn("permission_denied", write_denied.error or "")

            write_ok = reg.call(
                ToolCall("4", "write_file", {"path": "b.txt", "content": "beta"}),
                allow_write=True,
            )
            self.assertTrue(write_ok.ok)
            self.assertEqual(fs.read_text("b.txt"), "beta")


class TestRuntime(unittest.TestCase):
    """验证第 18 章运行时状态机、护栏、重复检测、取消与错误分层恢复。"""

    def test_simple_done_and_system_prompt(self) -> None:
        model = MockModel(
            [
                ModelResponse(
                    text="All set.",
                    tool_calls=[],
                    usage={"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
                )
            ]
        )
        rt = Runtime(model, ToolRegistry())
        self.assertEqual(rt.state, RuntimeState.IDLE)

        res = rt.run("Say hi", system="Be concise.")
        self.assertEqual(res.stopped_reason, "done")
        self.assertEqual(res.final_text, "All set.")
        self.assertEqual(res.steps, 1)
        self.assertEqual(res.usage["total_tokens"], 20)
        self.assertEqual(rt.state, RuntimeState.DONE)
        self.assertEqual([m.role for m in res.messages], ["system", "user", "assistant"])

    def test_end_to_end_tool_loop_with_sandbox(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fs = SandboxedFS(tmp)
            fs.write_text("input.txt", "41")
            reg = ToolRegistry()
            register_fs_tools(reg, fs)

            model = MockModel(
                [
                    ModelResponse(
                        text=None,
                        tool_calls=[ToolCall("c1", "read_file", {"path": "input.txt"})],
                        usage={"total_tokens": 30},
                    ),
                    ModelResponse(
                        text=None,
                        tool_calls=[
                            ToolCall("c2", "write_file", {"path": "output.txt", "content": "42"})
                        ],
                        usage={"total_tokens": 40},
                    ),
                    ModelResponse(
                        text="Updated output.txt to 42.",
                        tool_calls=[],
                        usage={"total_tokens": 25},
                    ),
                ]
            )
            rt = Runtime(model, reg, max_steps=5, allow_write=True)
            res = rt.run("Increment input.txt into output.txt")

            self.assertEqual(res.stopped_reason, "done")
            self.assertEqual(res.steps, 3)
            self.assertEqual(res.usage["total_tokens"], 95)
            self.assertEqual(fs.read_text("output.txt"), "42")
            tool_msgs = [m for m in res.messages if m.role == "tool"]
            self.assertEqual(len(tool_msgs), 2)
            self.assertEqual(tool_msgs[0].tool_call_id, "c1")
            self.assertEqual(tool_msgs[0].content, "41")

    def test_max_steps_guardrail(self) -> None:
        reg = ToolRegistry()
        reg.register("ping", "Ping", {}, lambda _: ToolResult(True, "pong"))
        model = MockModel(
            [
                ModelResponse(None, [ToolCall("1", "ping", {"n": 1})], {"total_tokens": 10}),
                ModelResponse(None, [ToolCall("2", "ping", {"n": 2})], {"total_tokens": 10}),
                ModelResponse("never reached", [], {"total_tokens": 10}),
            ]
        )
        rt = Runtime(model, reg, max_steps=2)
        res = rt.run("Keep pinging")

        self.assertEqual(res.stopped_reason, "max_steps")
        self.assertEqual(res.steps, 2)
        self.assertEqual(rt.state, RuntimeState.STOPPED)
        self.assertEqual(len(model.calls), 2)

    def test_token_budget_guardrail(self) -> None:
        reg = ToolRegistry()
        reg.register("ping", "Ping", {}, lambda _: ToolResult(True, "pong"))

        # 单步超出 max_tokens（使用 input_tokens/output_tokens 累加）
        model_over = MockModel(
            [
                ModelResponse(
                    None,
                    [ToolCall("1", "ping", {})],
                    {"input_tokens": 70, "output_tokens": 50},
                )
            ]
        )
        res_over = Runtime(model_over, reg, max_tokens=100).run("task")
        self.assertEqual(res_over.stopped_reason, "budget")
        self.assertEqual(res_over.usage["total_tokens"], 120)

        # 恰好耗尽预算且仍需下一步 -> 在下次调用模型前拦截
        model_exact = MockModel(
            [
                ModelResponse(None, [ToolCall("1", "ping", {"i": 1})], {"total_tokens": 60}),
                ModelResponse(None, [ToolCall("2", "ping", {"i": 2})], {"total_tokens": 40}),
                ModelResponse("should not run", [], {"total_tokens": 10}),
            ]
        )
        res_exact = Runtime(model_exact, reg, max_tokens=100).run("task")
        self.assertEqual(res_exact.stopped_reason, "budget")
        self.assertEqual(res_exact.steps, 2)
        self.assertEqual(len(model_exact.calls), 2)

        # 最终回答恰好等于 max_tokens -> 允许正常完成
        model_fit = MockModel([ModelResponse("exact fit", [], {"total_tokens": 100})])
        res_fit = Runtime(model_fit, reg, max_tokens=100).run("task")
        self.assertEqual(res_fit.stopped_reason, "done")
        self.assertEqual(res_fit.final_text, "exact fit")

    def test_duplicate_tool_call_soft_recovery_and_hard_stop(self) -> None:
        exec_count = 0

        def lookup(args: dict[str, Any]) -> ToolResult:
            nonlocal exec_count
            exec_count += 1
            return ToolResult(ok=True, content=f"val:{args['key']}")

        reg = ToolRegistry()
        reg.register(
            "lookup",
            "Lookup key",
            {"type": "object", "properties": {"key": {"type": "string"}}, "required": ["key"]},
            lookup,
        )

        # 场景 1：第 3 次重复调用被拦截并反馈给模型，模型调整策略后成功完成
        model_recover = MockModel(
            [
                ModelResponse(None, [ToolCall("1", "lookup", {"key": "k"})], {"total_tokens": 10}),
                ModelResponse(None, [ToolCall("2", "lookup", {"key": "k"})], {"total_tokens": 10}),
                ModelResponse(None, [ToolCall("3", "lookup", {"key": "k"})], {"total_tokens": 10}),
                ModelResponse("Recovered from loop.", [], {"total_tokens": 10}),
            ]
        )
        res = Runtime(model_recover, reg, max_steps=10, max_repeat_calls=3).run("find k")
        self.assertEqual(res.stopped_reason, "done")
        self.assertEqual(res.final_text, "Recovered from loop.")
        # 第 3 次重复未实际执行工具函数
        self.assertEqual(exec_count, 2)
        tool_msgs = [m for m in res.messages if m.role == "tool"]
        self.assertIn("duplicate_tool_call", tool_msgs[2].content)

        # 场景 2：模型无视告警继续第 4 次重复 -> 强制以 error 终止
        exec_count = 0
        model_stuck = MockModel(
            [
                ModelResponse(None, [ToolCall(str(i), "lookup", {"key": "k"})], {"total_tokens": 5})
                for i in range(1, 7)
            ]
        )
        res_stuck = Runtime(model_stuck, reg, max_steps=10, max_repeat_calls=3).run("stuck")
        self.assertEqual(res_stuck.stopped_reason, "error")
        self.assertEqual(res_stuck.steps, 4)
        self.assertEqual(exec_count, 2)

    def test_write_resets_read_duplicate_but_detects_write_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fs = SandboxedFS(tmp)
            fs.write_text("a.txt", "v0")
            reg = ToolRegistry()
            register_fs_tools(reg, fs)

            # 合法的 读 -> 写 -> 读 -> 写 -> 读 不应误判为死循环
            model_ok = MockModel(
                [
                    ModelResponse(None, [ToolCall("1", "read_file", {"path": "a.txt"})], {}),
                    ModelResponse(
                        None,
                        [ToolCall("2", "write_file", {"path": "a.txt", "content": "v1"})],
                        {},
                    ),
                    ModelResponse(None, [ToolCall("3", "read_file", {"path": "a.txt"})], {}),
                    ModelResponse(
                        None,
                        [ToolCall("4", "write_file", {"path": "a.txt", "content": "v2"})],
                        {},
                    ),
                    ModelResponse(None, [ToolCall("5", "read_file", {"path": "a.txt"})], {}),
                    ModelResponse("Verified v2", [], {}),
                ]
            )
            res = Runtime(model_ok, reg, max_steps=10, allow_write=True, max_repeat_calls=3).run(
                "update twice"
            )
            self.assertEqual(res.stopped_reason, "done")
            self.assertEqual(fs.read_text("a.txt"), "v2")

            # 但连续重复完全相同的 write_file 仍会被拦截
            model_write_loop = MockModel(
                [
                    ModelResponse(
                        None,
                        [ToolCall(str(i), "write_file", {"path": "a.txt", "content": "same"})],
                        {},
                    )
                    for i in range(1, 6)
                ]
            )
            res_loop = Runtime(
                model_write_loop, reg, max_steps=10, allow_write=True, max_repeat_calls=2
            ).run("write loop")
            self.assertEqual(res_loop.stopped_reason, "error")
            self.assertEqual(res_loop.steps, 3)

    def test_cancellation_before_and_during_run(self) -> None:
        # 运行前取消
        model_pre = MockModel([ModelResponse("hi", [], {})])
        rt_pre = Runtime(model_pre, ToolRegistry())
        rt_pre.cancel()
        res_pre = rt_pre.run("task")
        self.assertEqual(res_pre.stopped_reason, "cancelled")
        self.assertEqual(res_pre.steps, 0)
        self.assertEqual(len(model_pre.calls), 0)

        # reset_cancel 后可再次正常运行
        rt_pre.reset_cancel()
        res_after_reset = rt_pre.run("task")
        self.assertEqual(res_after_reset.stopped_reason, "done")

        # 工具执行期间触发取消，应跳过后续工具与下一步
        ran_second = False
        reg = ToolRegistry()
        rt_mid: Runtime

        def cancel_tool(_: dict[str, Any]) -> ToolResult:
            rt_mid.cancel()
            return ToolResult(ok=True, content="cancelling")

        def second_tool(_: dict[str, Any]) -> ToolResult:
            nonlocal ran_second
            ran_second = True
            return ToolResult(ok=True, content="should not run")

        reg.register("stop_now", "Cancel runtime", {}, cancel_tool)
        reg.register("after", "Should not run", {}, second_tool)
        model_mid = MockModel(
            [
                ModelResponse(
                    None,
                    [ToolCall("1", "stop_now", {}), ToolCall("2", "after", {})],
                    {"total_tokens": 10},
                ),
                ModelResponse("never", [], {"total_tokens": 10}),
            ]
        )
        rt_mid = Runtime(model_mid, reg, max_steps=5)
        res_mid = rt_mid.run("run and cancel")
        self.assertEqual(res_mid.stopped_reason, "cancelled")
        self.assertEqual(res_mid.steps, 1)
        self.assertFalse(ran_second)
        self.assertEqual(len(model_mid.calls), 1)

        # 模型调用期间触发取消，应在执行工具前立即停止
        executed_after_model_cancel = False
        reg_mc = ToolRegistry()

        def never_run(_: dict[str, Any]) -> ToolResult:
            nonlocal executed_after_model_cancel
            executed_after_model_cancel = True
            return ToolResult(ok=True, content="x")

        reg_mc.register("noop", "Noop", {}, never_run)

        class CancellingModel:
            def __init__(self, target_rt: Runtime) -> None:
                self._rt = target_rt

            def complete(
                self,
                messages: list[Message],
                tools: list[dict[str, Any]],
            ) -> ModelResponse:
                self._rt.cancel()
                return ModelResponse(None, [ToolCall("1", "noop", {})], {"total_tokens": 5})

        rt_mc = Runtime(MockModel([]), reg_mc, max_steps=3)
        rt_mc.model = CancellingModel(rt_mc)
        res_mc = rt_mc.run("cancel during model")
        self.assertEqual(res_mc.stopped_reason, "cancelled")
        self.assertFalse(executed_after_model_cancel)

    def test_layered_error_recovery(self) -> None:
        reg = ToolRegistry()
        reg.register(
            "write_item",
            "Write item",
            {"type": "object", "properties": {"v": {"type": "string"}}, "required": ["v"]},
            lambda args: ToolResult(True, f"wrote {args['v']}"),
            permission="write",
        )

        # 第 1 层：工具权限错误 / 参数错误返回给模型，模型自我修正并完成
        model_l1 = MockModel(
            [
                ModelResponse(
                    None, [ToolCall("1", "write_item", {"v": "x"})], {"total_tokens": 10}
                ),
                ModelResponse(
                    "Write is disabled, returning read-only summary instead.",
                    [],
                    {"total_tokens": 15},
                ),
            ]
        )
        res_l1 = Runtime(model_l1, reg, allow_write=False).run("write x")
        self.assertEqual(res_l1.stopped_reason, "done")
        self.assertEqual(res_l1.steps, 2)
        tool_msg = next(m for m in res_l1.messages if m.role == "tool")
        self.assertIn("permission_denied", tool_msg.content)

        # 第 2 层：模型瞬态错误自动重试成功（同一 step 计数）
        model_l2_ok = MockModel(
            [
                TransientModelError("rate limit"),
                ModelResponse("Succeeded after retry.", [], {"total_tokens": 10}),
            ]
        )
        res_l2_ok = Runtime(model_l2_ok, reg, max_model_retries=1).run("retry me")
        self.assertEqual(res_l2_ok.stopped_reason, "done")
        self.assertEqual(res_l2_ok.steps, 1)
        self.assertEqual(len(model_l2_ok.calls), 2)

        # 第 2 层重试耗尽 -> 升级为第 3 层 error 停机
        model_l2_fail = MockModel(
            [
                TimeoutError("t1"),
                TimeoutError("t2"),
            ]
        )
        res_l2_fail = Runtime(model_l2_fail, reg, max_model_retries=1).run("always timeout")
        self.assertEqual(res_l2_fail.stopped_reason, "error")
        self.assertIn("TimeoutError", res_l2_fail.final_text)

        # 第 3 层：不可恢复错误（如剧本耗尽 RuntimeError）不重试，直接安全停机
        model_l3 = MockModel([])
        res_l3 = Runtime(model_l3, reg, max_model_retries=2).run("empty script")
        self.assertEqual(res_l3.stopped_reason, "error")
        self.assertEqual(len(model_l3.calls), 1)
        self.assertIn("RuntimeError", res_l3.final_text)


if __name__ == "__main__":
    unittest.main()
