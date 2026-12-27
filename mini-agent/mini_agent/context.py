"""上下文工程模块：预算组装、裁剪、工具输出落盘引用与摘要压缩。

对应《驾驭 Agent》第 19 章（上下文管理与长程对话压缩）。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol, Sequence

from mini_agent.types import Message

_SAFE_NAME_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def estimate_tokens(text: str) -> int:
    """粗略估算文本 token 数：CJK 字符按 1 token，其余按每 4 字符 1 token。"""
    if not text:
        return 0
    cjk_count = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other_count = len(text) - cjk_count
    return cjk_count + (other_count + 3) // 4


def estimate_message_tokens(
    message: Message,
    token_counter: Callable[[str], int] = estimate_tokens,
) -> int:
    """估算单条消息的 token 占用（含固定结构开销）。"""
    overhead = 4
    name_tokens = token_counter(message.name) if message.name else 0
    return overhead + name_tokens + token_counter(message.content)


@dataclass(frozen=True)
class ContextBlock:
    """带优先级的上下文消息块。

    Attributes:
        messages: 该块包含的消息列表（保持原有顺序）。
        priority: 优先级，数值越大越优先保留。
        label: 块标签，便于调试和观察。
        trimmable: 预算不足时是否允许逐条裁剪；False 表示整体保留或整体丢弃。
        keep_latest: 裁剪时是否优先保留尾部最新消息；False 表示优先保留头部。
    """

    messages: list[Message]
    priority: int = 0
    label: str = ""
    trimmable: bool = True
    keep_latest: bool = True


@dataclass(frozen=True)
class OffloadRef:
    """工具输出落盘后的引用信息。"""

    ref_id: str
    path: Path
    char_count: int
    preview: str


class Summarizer(Protocol):
    """摘要器协议：将一组历史消息压缩为简洁文本。"""

    def __call__(self, messages: list[Message]) -> str: ...


def simple_summarize(messages: list[Message], max_chars: int = 600) -> str:
    """纯函数兜底摘要器：提取各条消息首句并按字符上限截断。"""
    if not messages:
        return ""
    lines: list[str] = [f"[历史摘要，共 {len(messages)} 条消息]"]
    used = len(lines[0])
    for msg in messages:
        compact_text = " ".join(msg.content.split())
        snippet = compact_text[:120] + ("..." if len(compact_text) > 120 else "")
        tag = f"{msg.role}({msg.name})" if msg.name else msg.role
        line = f"- {tag}: {snippet}"
        if used + len(line) + 1 > max_chars:
            lines.append("- ...（更早细节已省略）")
            break
        lines.append(line)
        used += len(line) + 1
    return "\n".join(lines)


def model_summarizer(
    model: Any,
    instruction: str = "请将以下对话历史压缩为简洁要点，保留关键事实、决策与待办事项。",
) -> Summarizer:
    """基于模型协议 complete(messages, tools) -> ModelResponse 的摘要适配器。"""

    def _summarize(messages: list[Message]) -> str:
        if not messages:
            return ""
        transcript = "\n".join(
            f"[{m.role}{f'/{m.name}' if m.name else ''}] {m.content}" for m in messages
        )
        prompt_messages = [
            Message(role="system", content=instruction),
            Message(role="user", content=transcript),
        ]
        response = model.complete(prompt_messages, [])
        text = (response.text or "").strip()
        return text if text else simple_summarize(messages)

    return _summarize


class ContextBudget:
    """上下文预算管理器：负责按优先级组装裁剪、工具输出落盘与摘要压缩。"""

    def __init__(
        self,
        max_tokens: int = 4096,
        *,
        offload_dir: Path | str | None = None,
        offload_threshold: int = 2000,
        preview_chars: int = 200,
        token_counter: Callable[[str], int] = estimate_tokens,
    ) -> None:
        if max_tokens < 0:
            raise ValueError("max_tokens must be non-negative")
        if offload_threshold < 0:
            raise ValueError("offload_threshold must be non-negative")
        if preview_chars < 0:
            raise ValueError("preview_chars must be non-negative")
        self.max_tokens = max_tokens
        self.offload_dir = Path(offload_dir).resolve() if offload_dir is not None else None
        self.offload_threshold = offload_threshold
        self.preview_chars = preview_chars
        self.token_counter = token_counter

    def count_tokens(self, text: str) -> int:
        """估算纯文本 token 数。"""
        return self.token_counter(text)

    def count_message(self, message: Message) -> int:
        """估算单条消息 token 数。"""
        return estimate_message_tokens(message, self.token_counter)

    def count_messages(self, messages: Sequence[Message]) -> int:
        """估算消息列表总 token 数。"""
        return sum(self.count_message(msg) for msg in messages)

    def assemble(self, blocks: Sequence[ContextBlock]) -> list[Message]:
        """按优先级分配预算并裁剪消息，输出保持块与消息的原始顺序。"""
        remaining = self.max_tokens
        selected: dict[int, list[Message]] = {}

        # 按优先级降序分配预算；同优先级按原始顺序处理。
        indexed = list(enumerate(blocks))
        indexed.sort(key=lambda pair: (-pair[1].priority, pair[0]))

        for idx, block in indexed:
            if not block.messages or remaining <= 0:
                selected[idx] = []
                continue

            block_cost = self.count_messages(block.messages)
            if block_cost <= remaining:
                selected[idx] = list(block.messages)
                remaining -= block_cost
                continue

            if not block.trimmable:
                selected[idx] = []
                continue

            kept: list[Message] = []
            if block.keep_latest:
                for msg in reversed(block.messages):
                    cost = self.count_message(msg)
                    if cost > remaining:
                        break
                    kept.append(msg)
                    remaining -= cost
                kept.reverse()
            else:
                for msg in block.messages:
                    cost = self.count_message(msg)
                    if cost <= remaining:
                        kept.append(msg)
                        remaining -= cost
            selected[idx] = kept

        assembled: list[Message] = []
        for idx in range(len(blocks)):
            assembled.extend(selected.get(idx, ()))
        return assembled

    def assemble_conversation(
        self,
        *,
        system: str = "",
        extra_blocks: Sequence[ContextBlock] = (),
        history: Sequence[Message] = (),
        keep_recent: int = 4,
    ) -> list[Message]:
        """便捷组装常见对话结构：系统提示 > 近期对话 > 扩展块 > 较早历史。"""
        if keep_recent < 0:
            raise ValueError("keep_recent must be non-negative")
        blocks: list[ContextBlock] = []
        if system:
            blocks.append(
                ContextBlock(
                    messages=[Message(role="system", content=system)],
                    priority=100,
                    label="system",
                    trimmable=False,
                )
            )
        blocks.extend(extra_blocks)

        history_list = list(history)
        if keep_recent == 0:
            older, recent = history_list, []
        else:
            older = history_list[:-keep_recent]
            recent = history_list[-keep_recent:]

        if older:
            blocks.append(
                ContextBlock(
                    messages=older,
                    priority=30,
                    label="older_history",
                    trimmable=True,
                    keep_latest=True,
                )
            )
        if recent:
            blocks.append(
                ContextBlock(
                    messages=recent,
                    priority=90,
                    label="recent_history",
                    trimmable=True,
                    keep_latest=True,
                )
            )
        return self.assemble(blocks)

    def offload_tool_output(
        self,
        content: str,
        *,
        tool_name: str = "tool",
        tool_call_id: str | None = None,
        offload_dir: Path | str | None = None,
    ) -> tuple[str, OffloadRef | None]:
        """将超长工具输出落盘，并返回轻量化引用文本与引用元数据。"""
        if len(content) <= self.offload_threshold:
            return content, None

        target_dir = Path(offload_dir).resolve() if offload_dir is not None else self.offload_dir
        if target_dir is None:
            raise ValueError("offload_dir must be configured to offload tool output")
        target_dir.mkdir(parents=True, exist_ok=True)

        safe_tool = _SAFE_NAME_RE.sub("_", tool_name).strip("._") or "tool"
        digest_input = f"{safe_tool}:{tool_call_id or ''}:{content}".encode("utf-8")
        digest = hashlib.sha256(digest_input).hexdigest()[:12]
        ref_id = f"{safe_tool}_{digest}"
        file_path = target_dir / f"{ref_id}.txt"
        file_path.write_text(content, encoding="utf-8")

        preview = content[: self.preview_chars]
        if len(content) > self.preview_chars:
            preview += "..."
        ref = OffloadRef(
            ref_id=ref_id,
            path=file_path,
            char_count=len(content),
            preview=preview,
        )
        stub = (
            f"[offloaded tool output: {tool_name}]\n"
            f"ref_id: {ref.ref_id}\n"
            f"path: {ref.path}\n"
            f"chars: {ref.char_count}\n"
            f"preview:\n{ref.preview}"
        )
        return stub, ref

    def offload_message(
        self,
        message: Message,
        *,
        offload_dir: Path | str | None = None,
    ) -> tuple[Message, OffloadRef | None]:
        """若消息为超长工具输出，则落盘并替换为引用消息。"""
        if message.role != "tool":
            return message, None
        stub, ref = self.offload_tool_output(
            message.content,
            tool_name=message.name or "tool",
            tool_call_id=message.tool_call_id,
            offload_dir=offload_dir,
        )
        if ref is None:
            return message, None
        return (
            Message(
                role=message.role,
                content=stub,
                name=message.name,
                tool_call_id=message.tool_call_id,
            ),
            ref,
        )

    def offload_messages(
        self,
        messages: Sequence[Message],
        *,
        offload_dir: Path | str | None = None,
    ) -> tuple[list[Message], list[OffloadRef]]:
        """批量对消息列表中的超长工具输出执行落盘引用。"""
        updated: list[Message] = []
        refs: list[OffloadRef] = []
        for msg in messages:
            new_msg, ref = self.offload_message(msg, offload_dir=offload_dir)
            updated.append(new_msg)
            if ref is not None:
                refs.append(ref)
        return updated, refs

    def load_offloaded(self, ref: OffloadRef | Path | str) -> str:
        """按引用读回已落盘的完整工具输出。"""
        target = ref.path if isinstance(ref, OffloadRef) else Path(ref)
        resolved = target.resolve()
        if self.offload_dir is not None:
            try:
                resolved.relative_to(self.offload_dir)
            except ValueError as exc:
                raise ValueError("offload path escapes configured offload_dir") from exc
        return resolved.read_text(encoding="utf-8")

    def compact(
        self,
        messages: Sequence[Message],
        *,
        keep_recent: int = 4,
        summarizer: Summarizer | None = None,
        summary_role: str = "system",
    ) -> list[Message]:
        """将较早对话压缩为单条摘要消息，保留前导 system 消息与近期消息。"""
        if keep_recent < 0:
            raise ValueError("keep_recent must be non-negative")
        msg_list = list(messages)
        if not msg_list:
            return []

        lead_end = 0
        while lead_end < len(msg_list) and msg_list[lead_end].role == "system":
            lead_end += 1

        leading_system = msg_list[:lead_end]
        conversation = msg_list[lead_end:]

        if keep_recent == 0:
            older, recent = conversation, []
        else:
            older = conversation[:-keep_recent]
            recent = conversation[-keep_recent:]

        if not older:
            return msg_list

        summary_fn = summarizer or simple_summarize
        summary_text = summary_fn(older).strip()
        summary_msg = Message(
            role=summary_role,
            content=f"[Conversation Summary]\n{summary_text}",
            name="context_summary",
        )
        return [*leading_system, summary_msg, *recent]

    def compact_if_needed(
        self,
        messages: Sequence[Message],
        *,
        keep_recent: int = 4,
        summarizer: Summarizer | None = None,
        summary_role: str = "system",
    ) -> list[Message]:
        """仅当消息总 token 超过 max_tokens 时触发摘要压缩。"""
        msg_list = list(messages)
        if self.count_messages(msg_list) <= self.max_tokens:
            return msg_list
        return self.compact(
            msg_list,
            keep_recent=keep_recent,
            summarizer=summarizer,
            summary_role=summary_role,
        )
