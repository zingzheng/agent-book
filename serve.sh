#!/usr/bin/env bash
# 《驾驭 Agent》构建脚本：同步 chapters/ -> gitbook/ 并用 honkit 构建
# 用法: ./serve.sh build
# 临时预览: preview-server.py 托管 gitbook/_book 于 4180 端口 (IP+端口, 带密码门)
# 内容更新: 改 chapters/*.md 后跑 ./serve.sh build, 刷新页面即生效, 无需 reload nginx
set -uo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
export PATH="$HOME/.npm-global/bin:$PATH"

# 公开/预览内容禁止出现的关键词（内部/私人信息；注意 zing 需词边界，避免误伤 Reasoning）
FORBIDDEN='申申|Sure|\bzing\b'

build() {
    # 同步章节源文件到 gitbook 目录（保留 SUMMARY.md / README.md / book.json）
    cp "$ROOT"/chapters/*.md "$ROOT/gitbook/"
    # 构建前扫描
    if grep -nHE "$FORBIDDEN" "$ROOT"/chapters/*.md; then
        echo "❌ 内容检查未通过：发现内部/私人关键词"
        return 1
    fi
    rm -rf "$ROOT/gitbook/_book"
    honkit build "$ROOT/gitbook" "$ROOT/gitbook/_book" || return 1
    echo "✅ 构建完成: gitbook/_book/ ($(find "$ROOT/gitbook/_book" -name '*.html' | wc -l) 页)"
}

case "${1:-build}" in
    build) build ;;
    *) echo "用法: ./serve.sh build" ;;
esac
