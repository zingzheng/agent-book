#!/usr/bin/env bash
# 《驾驭 Agent》构建脚本：同步 chapters/ -> gitbook/ 并用 honkit 构建
# 用法: ./serve.sh build
# 内容更新: 改 chapters/*.md 后跑 ./serve.sh build
set -uo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
export PATH="$HOME/.npm-global/bin:$PATH"

build() {
    cp "$ROOT"/chapters/*.md "$ROOT/gitbook/"
    rm -rf "$ROOT/gitbook/_book"
    honkit build "$ROOT/gitbook" "$ROOT/gitbook/_book" || return 1
    echo "✅ 构建完成: gitbook/_book/ ($(find "$ROOT/gitbook/_book" -name '*.html' | wc -l) 页)"
}

case "${1:-build}" in
    build) build ;;
    *) echo "用法: ./serve.sh build" ;;
esac
