"""第 19-20 章模块（context / skills / memory / checkpoint）单元测试。

兼顾 pytest 与标准库 unittest 运行；当同仓库尚未合入 A 组的 mini_agent/types.py 时，
自动在内存中注入符合接口契约的临时类型桩，合入后自动使用真实的 mini_agent.types。
"""

from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# 将项目根目录加入模块搜索路径，兼容不同工作目录启动测试。
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def _prepare_contract_types() -> None:
    """若仓库中尚无 mini_agent.types，则按接口契约注入内存桩模块。"""
    try:
        import mini_agent.types  # noqa: F401
        return
    except ModuleNotFoundError:
        pass

    import mini_agent

    @dataclass
    class Message:
        role: str
        content: str
        name: str | None = None
        tool_call_id: str | None = None

    @dataclass
    class ToolCall:
        id: str
        name: str
        arguments: dict[str, Any]

    @dataclass
    class ModelResponse:
        text: str | None
        tool_calls: list[ToolCall] = field(default_factory=list)
        usage: dict[str, Any] = field(default_factory=dict)

    @dataclass
    class ToolResult:
        ok: bool
        content: str
        error: str | None = None

    stub = types.ModuleType("mini_agent.types")
    stub.Message = Message  # type: ignore[attr-defined]
    stub.ToolCall = ToolCall  # type: ignore[attr-defined]
    stub.ModelResponse = ModelResponse  # type: ignore[attr-defined]
    stub.ToolResult = ToolResult  # type: ignore[attr-defined]
    sys.modules["mini_agent.types"] = stub
    setattr(mini_agent, "types", stub)


_prepare_contract_types()

from mini_agent.checkpoint import CheckpointState, CheckpointStore  # noqa: E402
from mini_agent.context import (  # noqa: E402
    ContextBlock,
    ContextBudget,
    model_summarizer,
    simple_summarize,
)
from mini_agent.memory import BM25Memory, FileMemory, MemoryEntry  # noqa: E402
from mini_agent.skills import (  # noqa: E402
    SkillLoader,
    SkillNotFoundError,
    SkillSecurityError,
)
from mini_agent.types import Message, ModelResponse, ToolCall, ToolResult  # noqa: E402


class _MockModel:
    """按接口契约实现的离线 MockModel：按序回放响应并记录 calls。"""

    def __init__(self, script: list[ModelResponse]) -> None:
        self._script = list(script)
        self._cursor = 0
        self.calls: list[dict[str, Any]] = []

    def complete(self, messages: list[Message], tools: list[dict[str, Any]]) -> ModelResponse:
        self.calls.append({"messages": list(messages), "tools": list(tools)})
        if self._cursor >= len(self._script):
            raise RuntimeError("MockModel script exhausted")
        response = self._script[self._cursor]
        self._cursor += 1
        return response


class TestContextBudget(unittest.TestCase):
    """测试第 19 章上下文预算、裁剪、落盘引用与摘要压缩。"""

    def test_priority_assemble_and_order_preservation(self) -> None:
        # 使用简单词数计数让预算计算完全透明（每条消息消耗 4 + 词数）
        budget = ContextBudget(max_tokens=26, token_counter=lambda s: len(s.split()))
        sys_msg = Message(role="system", content="rules")  # 4 + 1 = 5
        old_1 = Message(role="user", content="old turn one")  # 4 + 3 = 7
        old_2 = Message(role="assistant", content="old turn two")  # 4 + 3 = 7
        recent = Message(role="user", content="current task now")  # 4 + 3 = 7
        extra = Message(role="system", content="huge optional note " * 10)  # 超出预算

        blocks = [
            ContextBlock(messages=[sys_msg], priority=100, label="system", trimmable=False),
            ContextBlock(messages=[extra], priority=40, label="optional", trimmable=False),
            ContextBlock(messages=[old_1, old_2], priority=50, label="history", trimmable=True),
            ContextBlock(messages=[recent], priority=90, label="recent", trimmable=True),
        ]

        assembled = budget.assemble(blocks)
        # 预算 26：先保留 system(5) + recent(7) = 12，剩 14，history 两条刚好 7+7=14，optional 被丢弃
        self.assertEqual([m.content for m in assembled], [
            "rules",
            "old turn one",
            "old turn two",
            "current task now",
        ])
        self.assertLessEqual(budget.count_messages(assembled), budget.max_tokens)

    def test_trimming_keeps_contiguous_latest_and_head_when_configured(self) -> None:
        budget = ContextBudget(max_tokens=16, token_counter=lambda s: len(s.split()))
        # keep_latest=True：从尾部保留连续最新消息
        history = [
            Message(role="user", content="m1"),  # 5
            Message(role="assistant", content="m2"),  # 5
            Message(role="user", content="m3"),  # 5
        ]
        result = budget.assemble([ContextBlock(messages=history, priority=10, keep_latest=True)])
        self.assertEqual([m.content for m in result], ["m1", "m2", "m3"])

        tight_budget = ContextBudget(max_tokens=11, token_counter=lambda s: len(s.split()))
        tight = tight_budget.assemble([ContextBlock(messages=history, priority=10, keep_latest=True)])
        self.assertEqual([m.content for m in tight], ["m2", "m3"])

        # keep_latest=False：优先保留排名靠前的条目
        ranked = tight_budget.assemble([ContextBlock(messages=history, priority=10, keep_latest=False)])
        self.assertEqual([m.content for m in ranked], ["m1", "m2"])

    def test_assemble_conversation_helper(self) -> None:
        budget = ContextBudget(max_tokens=20, token_counter=lambda s: len(s.split()))
        history = [
            Message(role="user", content="old one"),
            Message(role="assistant", content="old two"),
            Message(role="user", content="latest question"),
            Message(role="assistant", content="latest answer"),
        ]
        assembled = budget.assemble_conversation(
            system="be concise",
            history=history,
            keep_recent=2,
        )
        # system(6) + latest question(6) + latest answer(6) = 18 <= 20，older 被裁剪
        self.assertEqual(
            [m.content for m in assembled],
            ["be concise", "latest question", "latest answer"],
        )

    def test_offload_tool_output_and_reload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            offload_dir = Path(tmp) / "offloads"
            budget = ContextBudget(
                max_tokens=1000,
                offload_dir=offload_dir,
                offload_threshold=40,
                preview_chars=15,
            )
            short_msg = Message(role="tool", content="short ok", name="grep", tool_call_id="c1")
            big_text = "LINE_DATA_" + ("x" * 120)
            big_msg = Message(role="tool", content=big_text, name="read_log", tool_call_id="c2")
            user_msg = Message(role="user", content="y" * 120)

            updated, refs = budget.offload_messages([short_msg, big_msg, user_msg])
            self.assertEqual(len(refs), 1)
            self.assertEqual(updated[0].content, "short ok")
            self.assertEqual(updated[2].content, "y" * 120)  # 非 tool 消息不落盘
            self.assertIn("[offloaded tool output: read_log]", updated[1].content)
            self.assertIn(str(refs[0].path), updated[1].content)
            self.assertEqual(updated[1].tool_call_id, "c2")
            self.assertTrue(refs[0].path.is_file())
            self.assertEqual(budget.load_offloaded(refs[0]), big_text)

            # 越界读取应被拦截
            outside = Path(tmp) / "outside.txt"
            outside.write_text("secret", encoding="utf-8")
            with self.assertRaises(ValueError):
                budget.load_offloaded(outside)

    def test_compact_with_pure_function_and_mock_model(self) -> None:
        budget = ContextBudget(max_tokens=20, token_counter=lambda s: len(s.split()))
        messages = [
            Message(role="system", content="system prompt"),
            Message(role="user", content="step one detail about alpha"),
            Message(role="assistant", content="acknowledged alpha plan"),
            Message(role="user", content="step two detail about beta"),
            Message(role="assistant", content="final recent reply"),
        ]

        # 默认纯函数摘要器
        compacted = budget.compact(messages, keep_recent=2)
        self.assertEqual(compacted[0].role, "system")
        self.assertEqual(compacted[0].content, "system prompt")
        self.assertEqual(compacted[1].name, "context_summary")
        self.assertIn("历史摘要", compacted[1].content)
        self.assertEqual([m.content for m in compacted[2:]], [
            "step two detail about beta",
            "final recent reply",
        ])

        # 基于 MockModel 的摘要器
        mock = _MockModel([ModelResponse(text="关键结论：已完成 alpha 规划。", tool_calls=[], usage={"total": 12})])
        model_compacted = budget.compact_if_needed(
            messages,
            keep_recent=2,
            summarizer=model_summarizer(mock),
        )
        self.assertEqual(len(mock.calls), 1)
        self.assertIn("已完成 alpha 规划", model_compacted[1].content)

        # 未超预算时 compact_if_needed 不触发压缩
        large_budget = ContextBudget(max_tokens=500)
        unchanged = large_budget.compact_if_needed(messages, keep_recent=2, summarizer=simple_summarize)
        self.assertEqual(unchanged, messages)


class TestSkillLoader(unittest.TestCase):
    """测试第 19 章渐进式技能加载与路径隔离。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.skills_dir = self.root / "skills"
        self.skills_dir.mkdir()

        # 合法技能 1（带 frontmatter + 附属文件）
        review_dir = self.skills_dir / "code-review"
        review_dir.mkdir()
        (review_dir / "SKILL.md").write_text(
            "---\n"
            "name: code-review\n"
            "description: 审查代码风格与边界条件\n"
            "---\n"
            "# 代码审查指南\n"
            "SECRET_BODY_MARKER_REVIEW: 逐行检查类型标注与异常处理。\n",
            encoding="utf-8",
        )
        (review_dir / "checklist.md").write_text("- 检查空输入\n- 检查边界\n", encoding="utf-8")

        # 合法技能 2（无 frontmatter，走首行回退描述）
        sql_dir = self.skills_dir / "sql-helper"
        sql_dir.mkdir()
        (sql_dir / "SKILL.md").write_text(
            "# SQL 调优手册\n"
            "SECRET_BODY_MARKER_SQL: 优先为高频过滤列建立索引。\n",
            encoding="utf-8",
        )

        # 外部敏感文件（用于路径穿越与软链接逃逸测试）
        self.secret_file = self.root / "outside_secret.txt"
        self.secret_file.write_text("TOP_SECRET_DATA", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_index_only_and_progressive_load(self) -> None:
        loader = SkillLoader(self.skills_dir)
        skills = loader.list_skills()
        self.assertEqual([s.name for s in skills], ["code-review", "sql-helper"])

        index_text = loader.render_index()
        self.assertIn("code-review", index_text)
        self.assertIn("审查代码风格与边界条件", index_text)
        self.assertIn("sql-helper", index_text)
        self.assertIn("SQL 调优手册", index_text)
        # 索引绝对不能泄露 SKILL.md 正文
        self.assertNotIn("SECRET_BODY_MARKER_REVIEW", index_text)
        self.assertNotIn("SECRET_BODY_MARKER_SQL", index_text)

        index_msg = loader.index_message()
        self.assertEqual(index_msg.role, "system")
        self.assertEqual(index_msg.name, "skill_index")

        # 按名渐进加载正文
        review_body = loader.load("code-review")
        self.assertIn("SECRET_BODY_MARKER_REVIEW", review_body)
        self.assertNotIn("description:", review_body)

        raw_review = loader.load("code-review", include_frontmatter=True)
        self.assertIn("description:", raw_review)

        # 加载技能目录内的附属资源
        checklist = loader.load_resource("code-review", "checklist.md")
        self.assertIn("检查空输入", checklist)

        # 不存在的技能抛 SkillNotFoundError
        with self.assertRaises(SkillNotFoundError):
            loader.load("non-existent")

    def test_path_isolation_and_symlink_escape_blocked(self) -> None:
        loader = SkillLoader(self.skills_dir)

        # 非法技能名与目录穿越
        for bad_name in ("../outside_secret.txt", "..", "/etc/passwd", "a/b", "a\\b", ""):
            with self.assertRaises(SkillSecurityError):
                loader.load(bad_name)

        # 跨技能目录访问附属文件被拦截
        with self.assertRaises(SkillSecurityError):
            loader.load_resource("code-review", "../sql-helper/SKILL.md")
        with self.assertRaises(SkillSecurityError):
            loader.load_resource("code-review", str(self.secret_file))

        # 软链接目录指向 skills_dir 外部：索引自动忽略，直接加载抛 SkillSecurityError
        outside_dir = self.root / "external_skill"
        outside_dir.mkdir()
        (outside_dir / "SKILL.md").write_text("# Escaped Skill\nboom", encoding="utf-8")
        os.symlink(outside_dir, self.skills_dir / "escape-dir")

        # 软链接 SKILL.md 指向外部文件
        evil_skill = self.skills_dir / "escape-file"
        evil_skill.mkdir()
        os.symlink(self.secret_file, evil_skill / "SKILL.md")

        # 合法技能内含指向外部的附属文件软链接
        os.symlink(self.secret_file, self.skills_dir / "code-review" / "leak.txt")

        listed_names = [s.name for s in loader.list_skills()]
        self.assertNotIn("escape-dir", listed_names)
        self.assertNotIn("escape-file", listed_names)

        with self.assertRaises(SkillSecurityError):
            loader.load("escape-dir")
        with self.assertRaises(SkillSecurityError):
            loader.load("escape-file")
        with self.assertRaises(SkillSecurityError):
            loader.load_resource("code-review", "leak.txt")

    def test_tool_call_adapter(self) -> None:
        loader = SkillLoader(self.skills_dir)
        ok_res = loader.handle_tool_call({"name": "code-review"})
        self.assertTrue(ok_res.ok)
        self.assertIn("SECRET_BODY_MARKER_REVIEW", ok_res.content)

        bad_res = loader.handle_tool_call({"name": "../hack"})
        self.assertFalse(bad_res.ok)
        self.assertIsNotNone(bad_res.error)


class TestFileMemoryAndBM25(unittest.TestCase):
    """测试第 20 章 Markdown 记忆文件（冲突覆写与时间戳）和纯 Python BM25 检索。"""

    def test_file_memory_write_reload_and_conflict_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mem_path = Path(tmp) / "memory.md"
            mem = FileMemory(mem_path)

            t1 = "2026-12-01T10:00:00+00:00"
            t2 = "2026-12-02T12:30:00+00:00"
            t_old = "2026-11-20T08:00:00+00:00"

            first = mem.write("pref.theme", "浅色主题", tags=["ui"], timestamp=t1)
            self.assertEqual(first.created_at, t1)
            self.assertEqual(first.updated_at, t1)

            # 同 key 新时间戳写入：以新覆盖旧，并保留 created_at 与新 updated_at
            updated = mem.write("pref.theme", "深色主题与高对比度", tags=["ui", "a11y"], timestamp=t2)
            self.assertEqual(updated.content, "深色主题与高对比度")
            self.assertEqual(updated.created_at, t1)
            self.assertEqual(updated.updated_at, t2)

            # 同 key 旧时间戳延迟到达：不覆盖较新条目
            stale = mem.write("pref.theme", "过期主题", timestamp=t_old)
            self.assertEqual(stale.content, "深色主题与高对比度")
            self.assertEqual(stale.updated_at, t2)

            # 校验 Markdown 文件内容无重复 section
            raw_md = mem_path.read_text(encoding="utf-8")
            self.assertEqual(raw_md.count("## pref.theme"), 1)
            self.assertIn(f"- created_at: {t1}", raw_md)
            self.assertIn(f"- updated_at: {t2}", raw_md)

            # 写入多行内容并重新从磁盘加载验证无损还原
            mem.write(
                "deploy.notes",
                "第一行：先运行单元测试\n第二行：执行灰度发布",
                tags=["ops"],
                timestamp=t2,
            )
            reloaded = FileMemory(mem_path)
            self.assertEqual(len(reloaded.all_entries()), 2)
            self.assertEqual(reloaded.get("pref.theme").content, "深色主题与高对比度")  # type: ignore[union-attr]
            self.assertEqual(reloaded.get("pref.theme").created_at, t1)  # type: ignore[union-attr]
            self.assertIn("灰度发布", reloaded.get("deploy.notes").content)  # type: ignore[union-attr]

            # 关键词检索与上下文消息生成
            hits = reloaded.search("深色 主题")
            self.assertGreaterEqual(len(hits), 1)
            self.assertEqual(hits[0].entry.key, "pref.theme")

            ctx_msg = reloaded.to_context_message("灰度发布")
            self.assertIsNotNone(ctx_msg)
            self.assertEqual(ctx_msg.role, "system")  # type: ignore[union-attr]
            self.assertIn("deploy.notes", ctx_msg.content)  # type: ignore[union-attr]

            # 删除条目
            self.assertTrue(reloaded.delete("pref.theme"))
            self.assertFalse(reloaded.delete("pref.theme"))
            self.assertIsNone(FileMemory(mem_path).get("pref.theme"))

    def test_bm25_memory_ranking_english_and_chinese(self) -> None:
        bm25 = BM25Memory()
        self.assertEqual(bm25.search("python"), [])

        bm25.add("doc.sqlite", "SQLite WAL mode improves concurrent read latency for local storage")
        bm25.add("doc.cache", "In-memory LRU cache speeds up repeated prompt assembly")
        bm25.add("doc.cn.deploy", "生产环境部署流程：构建镜像、检查探针、灰度切流量")
        bm25.add("doc.cn.style", "前端界面偏好深色主题，字体选用等宽风格")
        # 显式导入无时间戳 MemoryEntry 验证健壮性
        bm25.add_entry(MemoryEntry(key="doc.plain", content="general notes without specific terms"))

        en_hits = bm25.search("sqlite wal latency", top_k=3)
        self.assertTrue(en_hits)
        self.assertEqual(en_hits[0].entry.key, "doc.sqlite")
        self.assertGreater(en_hits[0].score, 0.0)

        cn_hits = bm25.search("深色主题 等宽", top_k=3)
        self.assertTrue(cn_hits)
        self.assertEqual(cn_hits[0].entry.key, "doc.cn.style")

        # 更新与删除
        bm25.add("doc.cache", "BM25 inverted index supports pure python retrieval")
        updated_hits = bm25.search("inverted index bm25", top_k=2)
        self.assertEqual(updated_hits[0].entry.key, "doc.cache")

        self.assertTrue(bm25.remove("doc.cache"))
        self.assertNotIn("doc.cache", [h.entry.key for h in bm25.search("inverted index bm25")])

    def test_bm25_from_file_memory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fm = FileMemory(Path(tmp) / "mem.md")
            fm.write("k1", "checkpoint json recovery idempotent step", tags=["durable"])
            fm.write("k2", "markdown conflict resolution timestamp", tags=["memory"])

            bm25 = BM25Memory.from_file_memory(fm)
            self.assertEqual(len(bm25), 2)
            hits = bm25.search("idempotent checkpoint")
            self.assertEqual(hits[0].entry.key, "k1")


class TestCheckpointStore(unittest.TestCase):
    """测试第 20 章 JSON 断点保存/恢复与幂等步记录。"""

    def test_save_load_and_list_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = CheckpointStore(tmp)
            self.assertIsNone(store.load("run-001"))
            self.assertFalse(store.exists("run-001"))

            state = CheckpointState(
                run_id="run-001",
                task="生成周报摘要",
                step=1,
                status="running",
                messages=[
                    Message(role="user", content="请汇总本周变更"),
                    Message(role="tool", content="共 5 条提交", name="git_log", tool_call_id="tc-1"),
                ],
                usage={"prompt_tokens": 120, "completion_tokens": 45},
                metadata={"branch": "main"},
            )
            saved_path = store.save(state)
            self.assertTrue(saved_path.is_file())
            self.assertTrue(store.exists("run-001"))
            self.assertEqual(store.list_runs(), ["run-001"])

            # 使用全新 store 实例从 JSON 恢复完整状态
            restored = CheckpointStore(tmp).load("run-001")
            self.assertIsNotNone(restored)
            assert restored is not None
            self.assertEqual(restored.run_id, "run-001")
            self.assertEqual(restored.task, "生成周报摘要")
            self.assertEqual(restored.step, 1)
            self.assertEqual(restored.status, "running")
            self.assertEqual(len(restored.messages), 2)
            self.assertIsInstance(restored.messages[1], Message)
            self.assertEqual(restored.messages[1].tool_call_id, "tc-1")
            self.assertEqual(restored.usage, {"prompt_tokens": 120, "completion_tokens": 45})
            self.assertEqual(restored.metadata, {"branch": "main"})
            self.assertTrue(restored.updated_at)

            self.assertTrue(store.delete("run-001"))
            self.assertFalse(store.exists("run-001"))

    def test_idempotent_record_step_and_crash_replay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = CheckpointStore(tmp)
            store.save(CheckpointState(run_id="job-42", task="同步工单"))

            call = ToolCall(id="call-1", name="fetch_ticket", arguments={"ticket_id": 108})
            res = ToolResult(ok=True, content="ticket#108 resolved")

            rec1, created1 = store.record_step(
                "job-42",
                "step-fetch-108",
                action="fetch_ticket",
                output={"ticket_id": 108, "state": "ok"},
                tool_calls=[call],
                tool_results=[res],
            )
            self.assertTrue(created1)
            self.assertEqual(rec1.step_index, 1)

            # 重复提交同一 step_id：幂等返回原记录，不覆写输出也不递增 step
            rec2, created2 = store.record_step(
                "job-42",
                "step-fetch-108",
                action="fetch_ticket",
                output={"ticket_id": 108, "state": "duplicate-should-be-ignored"},
            )
            self.assertFalse(created2)
            self.assertEqual(rec2, rec1)
            self.assertEqual(rec2.output, {"ticket_id": 108, "state": "ok"})

            # 重启后加载验证 ToolCall / ToolResult 完整反序列化且步数仍为 1
            reloaded = CheckpointStore(tmp).load("job-42")
            assert reloaded is not None
            self.assertEqual(reloaded.step, 1)
            stored_step = reloaded.steps["step-fetch-108"]
            self.assertIsInstance(stored_step.tool_calls[0], ToolCall)
            self.assertIsInstance(stored_step.tool_results[0], ToolResult)
            self.assertEqual(stored_step.tool_calls[0].arguments, {"ticket_id": 108})
            self.assertTrue(stored_step.tool_results[0].ok)

            # run_step_once 模拟崩溃重放：外部副作用函数仅执行一次
            side_effects: list[str] = []

            def send_notice() -> dict[str, str]:
                side_effects.append("sent")
                return {"receipt": "rcpt-9"}

            r_first, ran_first = store.run_step_once("job-42", "step-notify", send_notice, action="notify")
            r_replay, ran_replay = CheckpointStore(tmp).run_step_once(
                "job-42", "step-notify", send_notice, action="notify"
            )
            self.assertTrue(ran_first)
            self.assertFalse(ran_replay)
            self.assertEqual(side_effects, ["sent"])
            self.assertEqual(r_replay.output, {"receipt": "rcpt-9"})
            self.assertEqual(r_first.step_index, 2)

            # 对不存在的 run_id 调用 run_step_once，不得先执行副作用函数
            with self.assertRaises(KeyError):
                store.run_step_once("missing-run", "s1", send_notice)
            self.assertEqual(side_effects, ["sent"])

    def test_invalid_run_id_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = CheckpointStore(tmp)
            for bad_id in ("../escape", "dir/run", "", ".."):
                with self.assertRaises(ValueError):
                    store.load(bad_id)


class TestEndToEndContextMemoryFlow(unittest.TestCase):
    """端到端串联测试：技能索引 + 长期记忆检索 + 上下文落盘组装 + 断点幂等续跑。"""

    def test_full_offline_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # 1. 技能目录
            skill_dir = base / "skills" / "release-check"
            skill_dir.mkdir(parents=True)
            (skill_dir / "SKILL.md").write_text(
                "---\nname: release-check\ndescription: 发布前检查清单\n---\n详细步骤：确认单测全绿。\n",
                encoding="utf-8",
            )
            loader = SkillLoader(base / "skills")

            # 2. 长期记忆 + BM25
            fmem = FileMemory(base / "memory.md")
            fmem.write("release.window", "每周四晚 20:00 进行发布", tags=["ops"])
            bm25 = BM25Memory.from_file_memory(fmem)
            mem_msg = bm25.to_context_message("发布窗口")
            assert mem_msg is not None

            # 3. 工具输出落盘 + 预算组装
            budget = ContextBudget(max_tokens=500, offload_dir=base / "offload", offload_threshold=50)
            raw_tool = Message(role="tool", content="LOG:" + ("ok\n" * 40), name="ci_log", tool_call_id="t1")
            offloaded_tool, ref = budget.offload_message(raw_tool)
            assert ref is not None

            assembled = budget.assemble_conversation(
                system="你是发布助手",
                extra_blocks=[
                    ContextBlock(messages=[loader.index_message()], priority=80, label="skills"),
                    ContextBlock(messages=[mem_msg], priority=70, label="memory"),
                ],
                history=[
                    Message(role="user", content="准备今晚发布"),
                    offloaded_tool,
                ],
                keep_recent=2,
            )
            self.assertEqual(assembled[0].content, "你是发布助手")
            self.assertIn("release-check", assembled[1].content)
            self.assertIn("release.window", assembled[2].content)
            self.assertIn("[offloaded tool output: ci_log]", assembled[-1].content)

            # 4. 断点保存与幂等续跑
            store = CheckpointStore(base / "checkpoints")
            store.save(CheckpointState(run_id="rel-1", task="准备今晚发布", messages=assembled))
            step_rec, created = store.record_step("rel-1", "load-skill", output=loader.load("release-check"))
            self.assertTrue(created)
            self.assertIn("确认单测全绿", step_rec.output)
            self.assertTrue(store.has_step("rel-1", "load-skill"))


if __name__ == "__main__":
    unittest.main()
