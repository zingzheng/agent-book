"""渐进式技能加载模块：仅向提示词注入索引，按名称按需加载 SKILL.md 正文并严格隔离路径。

对应《驾驭 Agent》第 19 章（渐进式上下文披露与技能体系）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mini_agent.types import Message, ToolResult

_SAFE_SKILL_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")


class SkillSecurityError(ValueError):
    """技能名称非法或路径越界时抛出。"""


class SkillNotFoundError(FileNotFoundError):
    """目标技能或资源不存在时抛出。"""


@dataclass(frozen=True)
class SkillMeta:
    """技能轻量索引项（不包含 SKILL.md 正文）。"""

    name: str
    description: str
    directory: str


def _is_within(child: Path, parent: Path) -> bool:
    """判断 resolved 后的 child 是否位于 parent 目录之内。"""
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def _parse_frontmatter(raw: str) -> tuple[dict[str, str], str]:
    """极简解析 Markdown 顶部 YAML frontmatter（零第三方依赖）。"""
    lines = raw.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, raw

    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break

    if end_idx is None:
        return {}, raw

    meta: dict[str, str] = {}
    for line in lines[1:end_idx]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        cleaned = value.strip()
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ("'", '"'):
            cleaned = cleaned[1:-1]
        meta[key.strip()] = cleaned

    body = "\n".join(lines[end_idx + 1 :]).lstrip("\n")
    return meta, body


def _extract_fallback_description(body: str) -> str:
    """无 description 字段时，提取正文首行有效文本作为简要描述。"""
    for line in body.splitlines():
        cleaned = line.strip().lstrip("#").strip()
        if cleaned:
            return cleaned[:120]
    return ""


class SkillLoader:
    """渐进式技能加载器：启动仅扫描索引，调用时按名安全加载正文与附属文件。"""

    SKILL_FILENAME = "SKILL.md"

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).resolve()

    def _validate_name(self, name: str) -> str:
        """校验技能名，阻断路径分隔符与目录穿越字符。"""
        if not name or not _SAFE_SKILL_NAME_RE.match(name):
            raise SkillSecurityError(f"invalid skill name: {name!r}")
        if ".." in name or "/" in name or "\\" in name:
            raise SkillSecurityError(f"unsafe skill name: {name!r}")
        return name

    def _resolve_skill_file(self, dir_name: str) -> Path:
        """解析并校验技能 SKILL.md 路径严格位于 root 内。"""
        skill_dir = (self.root / dir_name).resolve()
        if not _is_within(skill_dir, self.root) or skill_dir == self.root:
            raise SkillSecurityError(f"skill directory escapes root: {dir_name!r}")
        skill_file = (skill_dir / self.SKILL_FILENAME).resolve()
        if not _is_within(skill_file, skill_dir):
            raise SkillSecurityError(f"skill file escapes skill directory: {dir_name!r}")
        return skill_file

    def _scan_index(self) -> dict[str, SkillMeta]:
        """扫描 root 下的一级技能目录，构建名称到元数据的映射。"""
        index: dict[str, SkillMeta] = {}
        if not self.root.is_dir():
            return index

        for entry in sorted(self.root.iterdir(), key=lambda p: p.name):
            if not _SAFE_SKILL_NAME_RE.match(entry.name):
                continue
            try:
                resolved_dir = entry.resolve()
                if not resolved_dir.is_dir() or not _is_within(resolved_dir, self.root):
                    continue
                skill_file = self._resolve_skill_file(entry.name)
            except SkillSecurityError:
                continue

            if not skill_file.is_file():
                continue

            raw = skill_file.read_text(encoding="utf-8")
            meta, body = _parse_frontmatter(raw)
            skill_name = meta.get("name", entry.name).strip() or entry.name
            if not _SAFE_SKILL_NAME_RE.match(skill_name):
                continue
            description = meta.get("description", "").strip() or _extract_fallback_description(body)
            index[skill_name] = SkillMeta(
                name=skill_name,
                description=description,
                directory=entry.name,
            )
        return index

    def list_skills(self) -> list[SkillMeta]:
        """返回所有可用技能的轻量索引列表（不含正文）。"""
        return list(self._scan_index().values())

    def render_index(self) -> str:
        """渲染可注入系统提示词的技能索引文本（仅含名称与简介）。"""
        skills = self.list_skills()
        if not skills:
            return "可用技能索引：暂无可用技能。"
        lines = ["可用技能索引（按需使用技能名称加载 SKILL.md 正文）："]
        for skill in skills:
            lines.append(f"- {skill.name}: {skill.description}")
        return "\n".join(lines)

    def index_message(self) -> Message:
        """生成仅含技能索引的 system Message。"""
        return Message(role="system", content=self.render_index(), name="skill_index")

    def load(self, name: str, *, include_frontmatter: bool = False) -> str:
        """按名称渐进加载指定技能的 SKILL.md 正文。"""
        validated = self._validate_name(name)
        index = self._scan_index()
        meta = index.get(validated)
        if meta is None:
            # 兼容直接目录存在但指向外部软链接的安全检查
            candidate_dir = self.root / validated
            if candidate_dir.exists() or candidate_dir.is_symlink():
                self._resolve_skill_file(validated)
            raise SkillNotFoundError(f"skill not found: {validated!r}")

        skill_file = self._resolve_skill_file(meta.directory)
        if not skill_file.is_file():
            raise SkillNotFoundError(f"skill file missing: {validated!r}")

        raw = skill_file.read_text(encoding="utf-8")
        if include_frontmatter:
            return raw
        _, body = _parse_frontmatter(raw)
        return body

    def load_resource(self, name: str, rel_path: str) -> str:
        """在指定技能目录内按相对路径读取附属参考文件，严格防止越界。"""
        validated = self._validate_name(name)
        if not rel_path or rel_path.startswith(("/", "\\")) or "\x00" in rel_path:
            raise SkillSecurityError(f"unsafe resource path: {rel_path!r}")

        index = self._scan_index()
        meta = index.get(validated)
        if meta is None:
            raise SkillNotFoundError(f"skill not found: {validated!r}")

        skill_dir = (self.root / meta.directory).resolve()
        if not _is_within(skill_dir, self.root):
            raise SkillSecurityError(f"skill directory escapes root: {validated!r}")

        target = (skill_dir / rel_path).resolve()
        if not _is_within(target, skill_dir):
            raise SkillSecurityError(f"resource path escapes skill directory: {rel_path!r}")
        if not target.is_file():
            raise SkillNotFoundError(f"resource not found: {rel_path!r}")
        return target.read_text(encoding="utf-8")

    def handle_tool_call(self, arguments: dict[str, Any]) -> ToolResult:
        """适配 ToolRegistry 协议的工具回调，支持按名加载技能或技能附属文件。"""
        name = arguments.get("name")
        if not isinstance(name, str) or not name.strip():
            return ToolResult(ok=False, content="", error="missing required argument: name")
        rel_path = arguments.get("resource")
        try:
            if rel_path is None:
                content = self.load(name.strip())
            elif isinstance(rel_path, str):
                content = self.load_resource(name.strip(), rel_path)
            else:
                return ToolResult(ok=False, content="", error="resource must be a string")
            return ToolResult(ok=True, content=content)
        except (SkillSecurityError, SkillNotFoundError) as exc:
            return ToolResult(ok=False, content="", error=str(exc))
