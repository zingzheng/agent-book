# 驾驭 Agent：从用起来、用得稳到造出来

一本关于如何使用 Agent 的书，分三层：

- **基础篇（用）**：面向非技术重度用户，选对帮手、把话说到它能干活、喂材料、查证交付、日常实战、教它习惯、安全底线。
- **进阶篇（配）**：面向有技术背景的用户，工作机制、模型选型与成本、上下文工程、工具与 MCP、Skill 工程、记忆设计、多 Agent 协作、安全与评测，毕业作品是组装自己的个人 Agent 系统。
- **高阶篇（造）**：面向具备编程能力的用户，从零实现最小 Agent 运行时，配套递进实验仓库 [`mini-agent/`](mini-agent/)（零第三方依赖、离线 Mock 可复现）。

在线阅读：https://zingzheng.github.io/agent-book/

## 仓库结构

- `chapters/`：全书源稿（前言 + 24 章 + 附录 A–E）
- `gitbook/`：GitBook 配置（`SUMMARY.md` / `README.md` / `book.json`），章节副本由构建时同步
- `mini-agent/`：高阶篇配套代码
- `research/sources.md`：来源台账

## 本地构建

```bash
npm install -g honkit
./serve.sh build   # 同步章节并构建到 gitbook/_book/
```

push 到 `main` 后由 GitHub Actions 自动构建并发布到 GitHub Pages。
