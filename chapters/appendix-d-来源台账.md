# 附录 D 参考来源库与核实状态台账

核实日期：2026-12-27。正文以 [S##] 编号引用；本表回填标题、机构、一手/二手、年份与 URL。37 条 URL 全部已核实（2026-12-27）。

| 编号 | 标题 | 机构/作者 | 类型 | 年份 | URL | 支撑主张范围 |
|---|---|---|---|---|---|---|
| S01 | Building effective agents | Anthropic | 一手 | 2024 | https://www.anthropic.com/engineering/building-effective-agents | 支撑 workflow 与 agent 区分、简单可组合模式优先、何时不用 agent 的主张 |
| S02 | A Practical Guide to Building AI Agents | OpenAI | 一手 | 2025 | https://openai.com/business/guides-and-resources/a-practical-guide-to-building-ai-agents/ | 支撑 agent 三要素、选型判据、护栏与人工介入触发的主张 |
| S03 | Co-Intelligence: Living and Working with AI | Ethan Mollick（Portfolio/Penguin 出版） | 一手 | 2024 | https://www.penguinrandomhouse.com/books/741805/co-intelligence-by-ethan-mollick/ | 支撑把 AI 当作协作者/共同智能而非单纯工具来使用与管理的主张 |
| S04 | Prompt engineering | OpenAI API 文档 | 一手 | 持续更新 | https://platform.openai.com/docs/guides/gpt-best-practices | 支撑写清指令、给参考文本、拆任务、给示例的主张 |
| S05 | Prompting best practices（Claude Platform 文档） | Anthropic | 一手 | 持续更新 | https://docs.anthropic.com/en/docs/build-with-claude/prompt-engineering/ | 支撑清晰直接、给示例、结构化分隔、长文档置前等提示主张 |
| S06 | Effective context engineering for AI agents | Anthropic | 一手 | 2025 | https://www.anthropic.com/research/effective-context-engineering-for-ai-agents | 支撑上下文是有限注意力预算、context rot、压缩与结构化笔记的主张 |
| S07 | Lost in the Middle: How Language Models Use Long Contexts | Nelson F. Liu 等（Stanford University 等） | 一手 | 2024（TACL；arXiv 2023） | https://aclanthology.org/2024.tacl-1.9.pdf | 支撑长上下文中信息位置影响利用效果、关键信息不应埋在中段的主张 |
| S08 | Artificial Intelligence Risk Management Framework: Generative Artificial Intelligence Profile (NIST AI 600-1) | NIST | 一手 | 2024 | https://doi.org/10.6028/NIST.AI.600-1 | 支撑生成式 AI 风险分类与治理/测量/管理动作的主张 |
| S09 | The lethal trifecta for AI agents | Simon Willison | 一手 | 2025 | https://simonwillison.net/2025/jun/16/the-lethal-trifecta/ | 支撑私密数据+不可信内容+对外通道三者齐全必须砍一腿的主张 |
| S10 | OWASP GenAI LLM Top 10 2026 | OWASP GenAI Security Project | 一手 | 2026 | https://genai.owasp.org/resource/owasp-genai-llm-top-10-2026/ | 支撑提示注入、敏感信息披露、过度代理等风险清单主张 |
| S11 | ReAct: Synergizing Reasoning and Acting in Language Models | Shunyu Yao 等（Princeton University / Google Research） | 一手 | 2023（arXiv 2022，ICLR 2023） | https://arxiv.org/abs/2210.03629 | 支撑 Agent 以推理—行动—观察交替循环调用外部工具、减少幻觉的主张 |
| S12 | Context Engineering for AI Agents: Lessons from Building Manus | Yichao 'Peak' Ji（Manus） | 一手 | 2025 | https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus | 支撑 KV 缓存友好、只追加上下文、文件系统作外部上下文、保留失败轨迹的主张 |
| S13 | Model Context Protocol Specification（2026-07-28 修订版） | MCP 项目（Linux Foundation Agentic AI Foundation 治理） | 一手 | 2026-07-28 | https://modelcontextprotocol.io/specification/2026-07-28 | 支撑 MCP 客户端-服务端、JSON-RPC、工具/资源/提示原语与传输的主张 |
| S14 | Writing effective tools for AI agents—using AI agents | Anthropic | 一手 | 2025 | https://www.anthropic.com/engineering/writing-tools-for-agents | 支撑工具合并、命名空间、返回高信号上下文、Token 效率与描述即提示的主张 |
| S15 | Equipping agents for the real world with Agent Skills | Anthropic | 一手 | 2025-10-16 | https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills | 支撑 Skill 文件夹、SKILL.md、渐进披露三层加载的主张 |
| S16 | AGENTS.md（开放格式） | Agentic AI Foundation（Linux Foundation） | 一手 | 2025 | https://agents.md/ | 支撑项目级 Agent 指令文件为纯 Markdown、无必填字段的主张 |
| S17 | Cognitive Architectures for Language Agents | Theodore R. Sumers、Shunyu Yao 等（Princeton University） | 一手 | 2023 | https://arxiv.org/abs/2309.02427v2 | 支撑以记忆、行动空间与决策循环（CoALA）组织语言 Agent 架构的主张 |
| S18 | How we built our multi-agent research system | Anthropic | 一手 | 2025 | https://www.anthropic.com/engineering/multi-agent-research-system | 支撑编排者-worker、委派简报四要素、多 agent token 成本量级的主张 |
| S19 | Don't Build Multi-Agents | Walden Yan（Cognition） | 一手 | 2025-06-12 | https://cognition.ai/blog/dont-build-multi-agents | 支撑共享完整上下文、行动携带隐含决策、单线程默认的主张 |
| S20 | Beyond permission prompts: making Claude Code more secure and autonomous | Anthropic | 一手 | 2025 | https://claude.com/resources/articles/beyond-permission-prompts-making-claude-code-more-secure-and-autonomous | 支撑文件系统+网络双隔离沙箱减少权限提示的主张 |
| S21 | OSWorld: Benchmarking Multimodal Agents for Open-Ended Tasks in Real Computer Environments | Tianbao Xie 等（The University of Hong Kong 等） | 一手 | 2024 | https://arxiv.org/abs/2404.07972v1 | 支撑用真实计算机环境与执行式评测衡量 computer-use Agent 能力的主张 |
| S22 | Understanding Temporal / Durable Execution | Temporal | 一手 | 持续更新 | https://docs.temporal.io/evaluate/understanding-temporal | 支撑持久化执行、事件历史重放、活动重试的主张 |
| S23 | MemGPT: Towards LLMs as Operating Systems | Charles Packer 等（University of California, Berkeley） | 一手 | 2023 | https://arxiv.org/html/2310.08560 | 支撑借操作系统虚拟内存分层管理有限上下文与外部记忆的主张 |
| S24 | Agent2Agent (A2A) Protocol Specification（最新发布 1.0.0） | A2A 项目 | 一手 | 持续更新 | https://a2a-protocol.org/dev/specification/ | 支撑 Agent Card、任务/消息/工件、跨系统互操作的主张 |
| S25 | SWE-bench: Can Language Models Resolve Real-World GitHub Issues? | Carlos E. Jimenez 等（Princeton University 等） | 一手 | 2024（ICLR 2024；arXiv 2023） | https://arxiv.org/abs/2310.06770v2 | 支撑以真实 GitHub issue 与测试通过与否评测编码 Agent 的主张 |
| S26 | τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains | Shunyu Yao、Noah Shinn、Pedram Razavi、Karthik Narasimhan（Sierra） | 一手 | 2024 | https://arxiv.org/abs/2406.12045 | 支撑同时评测工具调用、用户交互、规则遵循与多次运行一致性（pass^k）的主张 |
| S27 | Designing Data-Intensive Applications | Martin Kleppmann（O'Reilly Media） | 一手 | 2017（第一版） | https://www.oreilly.com/library/view/designing-data-intensive-applications/9781491903063/copyright-page01.html | 支撑数据系统可靠性、可扩展性与可维护性设计原则的主张 |
| S28 | Site Reliability Engineering: How Google Runs Production Systems | Beyer、Jones、Petoff、Murphy 编（Google；O'Reilly） | 一手 | 2016 | https://sre.google/resources/ | 支撑以 SRE 方法（错误预算、监控、事后复盘等）保障生产系统可靠性的主张 |
| S29 | OpenTelemetry GenAI Semantic Conventions | OpenTelemetry | 一手 | Development 状态（2026 核实） | https://github.com/open-telemetry/semantic-conventions-genai | 支撑 gen_ai.* span/属性命名与可观测约定的主张 |
| S30 | DeepSeek-R1: Incentivizing Reasoning Capability in LLMs via Reinforcement Learning | DeepSeek-AI | 一手 | 2025 | https://arxiv.org/html/2501.12948 | 支撑纯强化学习可激励模型推理能力、可验证奖励塑造行为的主张 |
| S31 | Diátaxis | Daniele Procida | 一手 | 持续更新 | https://diataxis.fr/ | 支撑教程/操作指南/参考/解释四类文档分工的主张 |
| S33 | Memory in ChatGPT | OpenAI Help Center | 一手 | 持续更新 | https://help.openai.com/en/articles/8590148-memory-in-chatgpt | 支撑记忆与自定义指令区别、可查看/删除记忆的主张 |
| S34 | Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods | Cormack、Clarke、Büttcher | 一手 | 2009（SIGIR 2009） | https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf | 支撑混合检索中用 RRF 按名次融合多路排序结果的主张 |
| S35 | Audio and voice / Realtime API | OpenAI | 一手 | 持续更新 | https://developers.openai.com/docs/guides/audio?api-mode=chat | 支撑实时语音 Agent 的会话、工具与打断模型主张 |
| S36 | Agentic commerce | Stripe | 一手 | 持续更新 | https://docs.stripe.com/agentic-commerce | 支撑 Agent 支付、目录发现与受控钱包的主张 |
| S37 | Demystifying evals for AI agents | Anthropic | 一手 | 2026-01-09 | https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents | 支撑任务/试验/评分器/轨迹/结果的评测结构主张 |
| S38 | The Dual LLM pattern for building AI assistants that can resist prompt injection | Simon Willison | 一手 | 2023 | https://simonwillison.net/2023/Apr/25/dual-llm-pattern/ | 支撑特权/隔离双模型与符号变量隔离不可信内容的主张 |
