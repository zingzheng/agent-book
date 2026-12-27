"""受限根目录的文件系统沙箱。

对应《驾驭 Agent》第 17 章（执行安全与最小权限）：通过 SandboxedFS
将文件读写严格限制在指定根目录内，拦截路径穿越与符号链接逃逸，
并支持只读模式。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mini_agent.tools import ToolRegistry
from mini_agent.types import ToolResult


class SandboxError(PermissionError):
    """触碰沙箱路径边界或写权限限制时抛出的异常。"""


class SandboxedFS:
    """限定根目录的文件读写沙箱。"""

    def __init__(self, root: str | Path, read_only: bool = False) -> None:
        root_path = Path(root).resolve()
        if not root_path.exists() or not root_path.is_dir():
            raise SandboxError(
                f"sandbox root must be an existing directory: {root}"
            )
        self._root: Path = root_path
        self._read_only: bool = bool(read_only)

    @property
    def root(self) -> Path:
        """沙箱根目录的规范化绝对路径。"""
        return self._root

    @property
    def read_only(self) -> bool:
        """当前是否处于只读模式。"""
        return self._read_only

    def _check_writable(self, action: str) -> None:
        if self._read_only:
            raise SandboxError(f"sandbox is read-only; cannot {action}")

    def resolve(self, rel_path: str | Path) -> Path:
        """将相对路径解析到根目录内；拦截空字节、绝对路径与任何目录逃逸。"""
        raw = str(rel_path)
        if "\x00" in raw:
            raise SandboxError("null byte is not allowed in sandbox path")

        candidate_rel = Path(rel_path)
        if candidate_rel.is_absolute():
            raise SandboxError(
                f"absolute path is not allowed in sandbox: {rel_path}"
            )

        resolved = (self._root / candidate_rel).resolve()
        try:
            resolved.relative_to(self._root)
        except ValueError as exc:
            raise SandboxError(
                f"path escapes sandbox root: {rel_path}"
            ) from exc
        return resolved

    def exists(self, rel_path: str | Path) -> bool:
        """检查沙箱内路径是否存在。"""
        return self.resolve(rel_path).exists()

    def read_text(
        self,
        rel_path: str | Path,
        encoding: str = "utf-8",
        max_bytes: int | None = None,
    ) -> str:
        """读取沙箱内文本文件内容。"""
        target = self.resolve(rel_path)
        if not target.exists():
            raise FileNotFoundError(f"file not found in sandbox: {rel_path}")
        if not target.is_file():
            raise IsADirectoryError(f"path is not a file: {rel_path}")
        if max_bytes is not None and target.stat().st_size > max_bytes:
            raise SandboxError(
                f"file exceeds max_bytes limit ({max_bytes}): {rel_path}"
            )
        return target.read_text(encoding=encoding)

    def write_text(
        self,
        rel_path: str | Path,
        content: str,
        encoding: str = "utf-8",
        create_parents: bool = True,
    ) -> int:
        """向沙箱内写入文本文件；只读模式下抛出 SandboxError。"""
        self._check_writable("write file")
        target = self.resolve(rel_path)
        if target == self._root:
            raise SandboxError("cannot overwrite sandbox root directory")
        if create_parents:
            target.parent.mkdir(parents=True, exist_ok=True)
        return target.write_text(content, encoding=encoding)

    def list_dir(self, rel_path: str | Path = ".") -> list[str]:
        """列出沙箱内指定目录的子项名称（按字典序）。"""
        target = self.resolve(rel_path)
        if not target.exists():
            raise FileNotFoundError(
                f"directory not found in sandbox: {rel_path}"
            )
        if not target.is_dir():
            raise NotADirectoryError(f"path is not a directory: {rel_path}")
        return sorted(entry.name for entry in target.iterdir())

    def mkdir(
        self,
        rel_path: str | Path,
        parents: bool = True,
        exist_ok: bool = True,
    ) -> Path:
        """在沙箱内创建目录；只读模式下抛出 SandboxError。"""
        self._check_writable("create directory")
        target = self.resolve(rel_path)
        target.mkdir(parents=parents, exist_ok=exist_ok)
        return target

    def delete(self, rel_path: str | Path) -> None:
        """删除沙箱内单个文件；只读模式或目标为根目录时抛出 SandboxError。"""
        self._check_writable("delete file")
        target = self.resolve(rel_path)
        if target == self._root:
            raise SandboxError("cannot delete sandbox root directory")
        if not target.exists() and not target.is_symlink():
            raise FileNotFoundError(f"file not found in sandbox: {rel_path}")
        if target.is_dir() and not target.is_symlink():
            raise IsADirectoryError(
                f"delete only removes files, not directories: {rel_path}"
            )
        target.unlink()


def register_fs_tools(registry: ToolRegistry, fs: SandboxedFS) -> None:
    """将 SandboxedFS 的常用只读/写入操作注册为标准工具。"""

    def _read_file(args: dict[str, Any]) -> ToolResult:
        return ToolResult(ok=True, content=fs.read_text(args["path"]))

    def _list_dir(args: dict[str, Any]) -> ToolResult:
        entries = fs.list_dir(args.get("path", "."))
        return ToolResult(ok=True, content="\n".join(entries))

    def _write_file(args: dict[str, Any]) -> ToolResult:
        written = fs.write_text(args["path"], args["content"])
        return ToolResult(
            ok=True,
            content=f"wrote {written} chars to {args['path']}",
        )

    registry.register(
        name="read_file",
        description="Read a UTF-8 text file inside the sandbox.",
        parameters_schema={
            "type": "object",
            "properties": {"path": {"type": "string", "minLength": 1}},
            "required": ["path"],
            "additionalProperties": False,
        },
        fn=_read_file,
        permission="read",
    )
    registry.register(
        name="list_dir",
        description="List entries in a directory inside the sandbox.",
        parameters_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "additionalProperties": False,
        },
        fn=_list_dir,
        permission="read",
    )
    registry.register(
        name="write_file",
        description="Write UTF-8 text to a file inside the sandbox.",
        parameters_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "minLength": 1},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
            "additionalProperties": False,
        },
        fn=_write_file,
        permission="write",
    )
