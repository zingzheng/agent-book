"""长期记忆模块：Markdown 条目存储（冲突覆写与时间戳）及纯 Python BM25 检索。

对应《驾驭 Agent》第 20 章（记忆持久化、冲突消解与本地检索）。
"""

from __future__ import annotations

import math
import os
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Sequence

from mini_agent.types import Message

_ASCII_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")


def _utc_now_iso() -> str:
    """生成带 UTC 时区的 ISO-8601 时间戳。"""
    return datetime.now(timezone.utc).isoformat()


def _parse_iso_timestamp(value: str) -> datetime:
    """解析 ISO-8601 时间戳用于先后顺序比较；空值回退到最小 UTC 时间。"""
    normalized = value.strip()
    if not normalized:
        return datetime.min.replace(tzinfo=timezone.utc)
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def tokenize(text: str) -> list[str]:
    """中英混合分词：ASCII 词按正则切分，中文生成单字与二元组（bigram）。"""
    lowered = text.lower()
    tokens: list[str] = _ASCII_TOKEN_RE.findall(lowered)
    for run in _CJK_RUN_RE.findall(lowered):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run)
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return tokens


@dataclass(frozen=True)
class MemoryEntry:
    """单条结构化记忆条目。"""

    key: str
    content: str
    tags: tuple[str, ...] = ()
    created_at: str = ""
    updated_at: str = ""


@dataclass(frozen=True)
class SearchHit:
    """记忆检索命中结果。"""

    entry: MemoryEntry
    score: float


def _resolve_conflict(
    existing: MemoryEntry | None,
    *,
    key: str,
    content: str,
    tags: Sequence[str],
    timestamp: str | None,
) -> MemoryEntry:
    """冲突消解：相同 key 以更新时间戳者为准，同时保留首次创建时间戳。"""
    now = timestamp.strip() if timestamp else _utc_now_iso()
    cleaned_tags = tuple(tag.strip() for tag in tags if tag.strip())
    cleaned_content = content.strip()

    if existing is None:
        return MemoryEntry(
            key=key,
            content=cleaned_content,
            tags=cleaned_tags,
            created_at=now,
            updated_at=now,
        )

    if _parse_iso_timestamp(now) < _parse_iso_timestamp(existing.updated_at):
        return existing

    return MemoryEntry(
        key=key,
        content=cleaned_content,
        tags=cleaned_tags if cleaned_tags else existing.tags,
        created_at=existing.created_at or now,
        updated_at=now,
    )


class FileMemory:
    """基于单个 Markdown 文件的长期记忆：支持写入、关键词检索与冲突新覆旧。"""

    HEADER = "# Agent Memory"

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path).resolve()
        self._entries: dict[str, MemoryEntry] = {}
        if self.path.is_file():
            self._load()

    def _load(self) -> None:
        """从 Markdown 文件解析全部记忆条目。"""
        text = self.path.read_text(encoding="utf-8")
        lines = text.splitlines()
        entries: dict[str, MemoryEntry] = {}

        idx = 0
        total = len(lines)
        while idx < total:
            line = lines[idx]
            if line.startswith("## ") and idx + 1 < total and lines[idx + 1].startswith("- created_at:"):
                key = line[3:].strip()
                created_at = lines[idx + 1].split(":", 1)[1].strip()
                idx += 2
                updated_at = created_at
                tags: tuple[str, ...] = ()

                while idx < total and lines[idx].startswith("- "):
                    meta_line = lines[idx]
                    if meta_line.startswith("- updated_at:"):
                        updated_at = meta_line.split(":", 1)[1].strip()
                    elif meta_line.startswith("- tags:"):
                        raw_tags = meta_line.split(":", 1)[1].strip()
                        tags = tuple(t.strip() for t in raw_tags.split(",") if t.strip())
                    idx += 1

                body_lines: list[str] = []
                while idx < total:
                    if (
                        lines[idx].startswith("## ")
                        and idx + 1 < total
                        and lines[idx + 1].startswith("- created_at:")
                    ):
                        break
                    body_lines.append(lines[idx])
                    idx += 1

                content = "\n".join(body_lines).strip()
                entry = MemoryEntry(
                    key=key,
                    content=content,
                    tags=tags,
                    created_at=created_at,
                    updated_at=updated_at,
                )
                prev = entries.get(key)
                if prev is None or _parse_iso_timestamp(entry.updated_at) >= _parse_iso_timestamp(prev.updated_at):
                    entries[key] = entry
            else:
                idx += 1

        self._entries = entries

    def _flush(self) -> None:
        """以原子替换方式将全部条目持久化为标准 Markdown。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        sections: list[str] = [self.HEADER]
        for entry in self._entries.values():
            tag_line = ", ".join(entry.tags)
            sections.append(
                "\n".join(
                    [
                        f"## {entry.key}",
                        f"- created_at: {entry.created_at}",
                        f"- updated_at: {entry.updated_at}",
                        f"- tags: {tag_line}",
                        "",
                        entry.content,
                    ]
                )
            )
        rendered = "\n\n".join(sections) + "\n"
        tmp_path = self.path.with_name(f".{self.path.name}.tmp")
        tmp_path.write_text(rendered, encoding="utf-8")
        os.replace(tmp_path, self.path)

    def write(
        self,
        key: str,
        content: str,
        *,
        tags: Sequence[str] = (),
        timestamp: str | None = None,
    ) -> MemoryEntry:
        """写入或覆写记忆条目；同 key 冲突按时间戳以新覆旧并保留 created_at。"""
        cleaned_key = key.strip()
        if not cleaned_key or "\n" in cleaned_key or "\r" in cleaned_key:
            raise ValueError("memory key must be a non-empty single-line string")
        entry = _resolve_conflict(
            self._entries.get(cleaned_key),
            key=cleaned_key,
            content=content,
            tags=tags,
            timestamp=timestamp,
        )
        self._entries[cleaned_key] = entry
        self._flush()
        return entry

    def get(self, key: str) -> MemoryEntry | None:
        """按 key 读取单条记忆。"""
        return self._entries.get(key.strip())

    def delete(self, key: str) -> bool:
        """按 key 删除记忆并同步落盘。"""
        cleaned_key = key.strip()
        if cleaned_key not in self._entries:
            return False
        del self._entries[cleaned_key]
        self._flush()
        return True

    def all_entries(self) -> list[MemoryEntry]:
        """返回当前全部记忆条目。"""
        return list(self._entries.values())

    def search(self, query: str, top_k: int = 5) -> list[SearchHit]:
        """基于关键词与词元重合度检索记忆，按相关度与更新时间排序。"""
        if top_k <= 0 or not query.strip():
            return []

        raw_terms = [t.lower() for t in query.split() if t.strip()]
        query_tokens = set(tokenize(query))
        hits: list[SearchHit] = []

        for entry in self._entries.values():
            key_lower = entry.key.lower()
            tags_lower = " ".join(entry.tags).lower()
            content_lower = entry.content.lower()

            score = 0.0
            for term in raw_terms:
                if term in key_lower:
                    score += 3.0
                if term in tags_lower:
                    score += 2.0
                if term in content_lower:
                    score += 1.5

            if query_tokens:
                doc_tokens = set(tokenize(f"{entry.key} {' '.join(entry.tags)} {entry.content}"))
                overlap = query_tokens & doc_tokens
                score += len(overlap) / len(query_tokens)

            if score > 0.0:
                hits.append(SearchHit(entry=entry, score=score))

        hits.sort(
            key=lambda h: (h.score, _parse_iso_timestamp(h.entry.updated_at)),
            reverse=True,
        )
        return hits[:top_k]

    def to_context_message(self, query: str, top_k: int = 5) -> Message | None:
        """检索相关记忆并格式化为可注入上下文的 Message。"""
        hits = self.search(query, top_k=top_k)
        if not hits:
            return None
        lines = ["[相关长期记忆]"]
        for hit in hits:
            lines.append(f"- {hit.entry.key} ({hit.entry.updated_at}): {hit.entry.content}")
        return Message(role="system", content="\n".join(lines), name="file_memory")


class BM25Memory:
    """纯 Python 实现的 Okapi BM25 记忆检索器。"""

    def __init__(
        self,
        *,
        k1: float = 1.5,
        b: float = 0.75,
        tokenizer: Callable[[str], list[str]] = tokenize,
    ) -> None:
        if k1 < 0:
            raise ValueError("k1 must be non-negative")
        if not 0.0 <= b <= 1.0:
            raise ValueError("b must be in [0, 1]")
        self.k1 = k1
        self.b = b
        self.tokenizer = tokenizer
        self._entries: dict[str, MemoryEntry] = {}
        self._doc_term_freqs: dict[str, Counter[str]] = {}
        self._doc_lengths: dict[str, int] = {}
        self._doc_freqs: Counter[str] = Counter()

    def __len__(self) -> int:
        return len(self._entries)

    def _entry_text(self, entry: MemoryEntry) -> str:
        return f"{entry.key} {' '.join(entry.tags)} {entry.content}"

    def _rebuild_index(self) -> None:
        """重建倒排词频统计（教学实现清晰直观）。"""
        self._doc_term_freqs.clear()
        self._doc_lengths.clear()
        self._doc_freqs.clear()
        for key, entry in self._entries.items():
            tokens = self.tokenizer(self._entry_text(entry))
            freqs = Counter(tokens)
            self._doc_term_freqs[key] = freqs
            self._doc_lengths[key] = len(tokens)
            for token in freqs:
                self._doc_freqs[token] += 1

    def add(
        self,
        key: str,
        content: str,
        *,
        tags: Sequence[str] = (),
        timestamp: str | None = None,
    ) -> MemoryEntry:
        """添加或更新记忆条目并刷新 BM25 索引。"""
        cleaned_key = key.strip()
        if not cleaned_key:
            raise ValueError("memory key must be non-empty")
        entry = _resolve_conflict(
            self._entries.get(cleaned_key),
            key=cleaned_key,
            content=content,
            tags=tags,
            timestamp=timestamp,
        )
        self._entries[cleaned_key] = entry
        self._rebuild_index()
        return entry

    def add_entry(self, entry: MemoryEntry) -> None:
        """直接导入已有的 MemoryEntry。"""
        self._entries[entry.key] = entry
        self._rebuild_index()

    def add_many(self, entries: Iterable[MemoryEntry]) -> None:
        """批量导入 MemoryEntry 并仅重建一次索引。"""
        for entry in entries:
            self._entries[entry.key] = entry
        self._rebuild_index()

    @classmethod
    def from_file_memory(
        cls,
        file_memory: FileMemory,
        *,
        k1: float = 1.5,
        b: float = 0.75,
        tokenizer: Callable[[str], list[str]] = tokenize,
    ) -> BM25Memory:
        """从 FileMemory 快速构建 BM25Memory 索引。"""
        instance = cls(k1=k1, b=b, tokenizer=tokenizer)
        instance.add_many(file_memory.all_entries())
        return instance

    def get(self, key: str) -> MemoryEntry | None:
        """按 key 获取记忆条目。"""
        return self._entries.get(key.strip())

    def remove(self, key: str) -> bool:
        """删除指定 key 并刷新索引。"""
        cleaned_key = key.strip()
        if cleaned_key not in self._entries:
            return False
        del self._entries[cleaned_key]
        self._rebuild_index()
        return True

    def _idf(self, term: str, total_docs: int) -> float:
        """计算非负平滑 IDF：ln((N - df + 0.5) / (df + 0.5) + 1)。"""
        df = self._doc_freqs.get(term, 0)
        return math.log((total_docs - df + 0.5) / (df + 0.5) + 1.0)

    def search(self, query: str, top_k: int = 5) -> list[SearchHit]:
        """按 Okapi BM25 相关性分数检索前 top_k 条记忆。"""
        if top_k <= 0 or not self._entries:
            return []
        query_tokens = self.tokenizer(query)
        if not query_tokens:
            return []

        total_docs = len(self._entries)
        total_len = sum(self._doc_lengths.values())
        avgdl = total_len / total_docs if total_len > 0 else 1.0

        hits: list[SearchHit] = []
        for key, entry in self._entries.items():
            freqs = self._doc_term_freqs[key]
            doc_len = self._doc_lengths[key]
            if doc_len == 0:
                continue

            score = 0.0
            for term in query_tokens:
                tf = freqs.get(term, 0)
                if tf == 0:
                    continue
                idf = self._idf(term, total_docs)
                denom = tf + self.k1 * (1.0 - self.b + self.b * (doc_len / avgdl))
                score += idf * (tf * (self.k1 + 1.0)) / denom

            if score > 0.0:
                hits.append(SearchHit(entry=entry, score=score))

        hits.sort(
            key=lambda h: (h.score, _parse_iso_timestamp(h.entry.updated_at)),
            reverse=True,
        )
        return hits[:top_k]

    def to_context_message(self, query: str, top_k: int = 5) -> Message | None:
        """检索最相关的记忆并封装为 Message。"""
        hits = self.search(query, top_k=top_k)
        if not hits:
            return None
        lines = ["[BM25 检索记忆]"]
        for hit in hits:
            lines.append(f"- {hit.entry.key} (score={hit.score:.2f}): {hit.entry.content}")
        return Message(role="system", content="\n".join(lines), name="bm25_memory")
