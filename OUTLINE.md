# 《与 Agent 共事》大纲终稿提案（v2）

> 起草人：小A（联合策划与主力写手）  
> 书名暂用《与 Agent 共事》（建议副标题改为：**从日常委派、系统组装到亲手构建**；备选主副书名见 [critique.md](file:///home/ubuntu/agy-jobs/20261227-agent-book-outline/critique.md) 问题 g，待 Sure / zing 最终拍板）。  
> 遵循约束：完整保留 zing 拍板的 5 项不可推翻决策；所有来源仅列「标题 + 机构 + 检索关键词」，**不含任何 URL**（URL 由 Sure 逐条核实回填）；确切日期、版本号或待确认细节一律标注 `【待核实】`。

---

## 一、相对大纲 v1 的改动总览

为解决 v1「8-8-8」形式对称带来的基础篇凑章、进阶篇缺血、高阶篇局部重叠与收尾过载问题，提案维持 **24 章总规模**，重分配为 **基础 7 章 + 进阶 9 章 + 高阶 8 章**，并新增 **附录 E（跨层跃迁前置技能速查卡）**。

| 改动类型 | 涉及位置 | 改动说明与理由 |
|---|---|---|
| **重构合并** | 基础篇第 1 章（原 Ch 1 + 原 Ch 8 费用部分） | 打破原第 1 章「分类学概念化」倾向；前置非技术用户第一周最痛的选产品、选模式、付费额度与手机/电脑配合，5 分钟先做成一件事再做任务分级。 |
| **功能补强** | 基础篇第 2 章（原 Ch 2） | 增加「对话走歪、变笨、死循环时的四步急救法」，解决非技术用户最常见弃用点。 |
| **场景扩容** | 基础篇第 3 章（原 Ch 3） | 从纯桌面文件扩容为「文档、照片、表格与语音」多模态输入及手机→电脑多设备流转。 |
| **重构合并** | 基础篇第 4 章（原 Ch 4 升级） | 解决原第 4 章偏薄且易滑向「科普幻觉」的问题，将「查证核对」与「去 AI 味、按受众体面交付、人际透明边界」合并为一章。 |
| **场景补强** | 基础篇第 5、6 章（原 Ch 5、6） | 第 5 章加入家庭/同事协作闭环；第 6 章去术语化（正文不直抛 Skill）并加入「共享模板给同事/家人」。 |
| **重构合并** | 基础篇第 7 章（合并原 Ch 7 + 原 Ch 8） | 收窄定时/监控到消费级开箱即用功能并附降级替代法，消除非技术用户劝退风险；让「放手自动跑」与「不可逆动作红线、隐私安全、毕业验收」紧贴在一起。 |
| **新增章节** | 进阶篇第 9 章《模型选型、成本控制与使用边界》 | 补齐技术背景用户核心痛点：何时用代码/工作流而非 Agent、推理/通用/快速模型匹配、订阅 vs API 账本、提示缓存省钱习惯。 |
| **扩容升级** | 进阶篇第 11、12、15、16 章 | 第 11 章补「原生 CLI/工具链集成 vs MCP 对比」；第 12 章补「项目规范文件与团队共享 Skill 治理」；第 15 章补「数据留存条款、PII 与云端/本地合规」；第 16 章改为三阶段渐进装配。 |
| **重切去重** | 高阶篇第 18、19、20、21 章 | 第 18 章补足委托身份授权（OAuth）并整合浏览器/GUI 执行环境；第 19 章补上「Skill 运行时渐进加载器」（修复高阶螺旋断档）并将 RAG 剥离至第 20 章；第 20 章正面对比文件/混合检索/图谱消除与第 13 章矛盾；第 21 章补入跨系统 A2A 协议与单/多 Agent 工程实证对比。 |
| **架构主线** | 高阶篇第 17–24 章 | 贯穿同一套可离线 Mock 运行的递进代码仓库 `mini-agent`，彻底解决实验可复现性、API 费用与第 24 章毕业作品过载问题；第 22 章补充「随模型升级拆除过时脚手架」并与 `ai-eval-docs` 硬划界；第 24 章明确纳入实时多模态流式架构、支付授权边界并显式排除具身机器人。 |
| **新增附录** | 附录 E（跨层跃迁前置技能速查卡） | 填平基础→进阶、进阶→高阶的跨层断崖，真正兑现「既可单层读，也可向上爬」的定位。 |

---

## 二、修订版螺旋式概念地图

较 v1 的关键改进：拆开「委派协作」与「验收评测」；新增「选型与成本」行；补齐「Skill」在高阶篇的运行时实现；理顺「记忆」在三层的递进关系；基础篇彻底去术语化。

| 核心主线 | 第一部分 基础（非技术）：用成习惯 | 第二部分 进阶（技术背景）：配得可靠 | 第三部分 高阶（编程）：造得出来 |
|---|---|---|---|
| **选型与成本** | 选产品与模式；免费/付费额度精明花（Ch 1） | 何时不用 Agent；模型档位匹配；订阅 vs API 账本（Ch 9） | 动态路由、缓存架构、单位任务经济学与预算熔断（Ch 19, 23） |
| **上下文** | 给齐背景与材料；太长分批喂；聊歪另开新局（Ch 2, 3） | 上下文预算管理、压缩、文件化状态与防污染（Ch 10） | 上下文组装管线、压缩算法、只追加缓存与断点续跑（Ch 19） |
| **工具与连接** | 让它联网、读图、定时提醒；动作前看清授权（Ch 1, 3, 7） | 原生 CLI/工具链 vs MCP 选型、配置与审查清单（Ch 11） | MCP 协议开发、委托授权、沙箱隔离与 GUI/浏览器执行环境（Ch 18） |
| **可复用流程（Skill）** | 把好用做法存成模板反复用、分享给同事家人（Ch 6） | Skill 触发设计、渐进披露、规范文件与团队共享治理（Ch 12） | Skill 运行时按需加载器、依赖边界与受控自演化（Ch 19, 24） |
| **记忆** | 教它偏好与格式；纠正记错；隐私红线绝不记（Ch 6） | 文件化记忆设计、冲突清理与避免过度自建（Ch 13） | 跨会话记忆架构（文件/混合检索/图谱）、巩固遗忘与评测（Ch 20） |
| **委派与协作** | 说清目标与验收标准；把产出改到能体面发给人（Ch 2, 4, 5） | 任务拆解、委派简报、子 Agent 与单/多 Agent 权衡（Ch 14） | 多 Agent 编排拓扑、A2A 协议、并发防死锁与框架底层对比（Ch 21） |
| **验收与评测** | 要出处、交叉核对、交付前按清单自查（Ch 4, 7） | 为高频任务建 15–30 例轻量回归评测集（Ch 15） | 轨迹/结果评测流水线、CI 回归、A/B 与拆除过时脚手架（Ch 22） |
| **安全与合规** | 付款/发送/删除三类动作自己点；上传前脱敏（Ch 3, 7） | 致命三要素防御、最小权限、密钥与企业数据合规（Ch 11, 15） | 纵深防御、审计追踪、幂等重试与一键熔断关停（Ch 18, 23） |

---

## 三、前言设计

- **内容模块**：
  1. 为什么「用好 Agent」是一门可练成的手艺（核心隐喻与能力边界）；
  2. 三层读者画像与「30 秒定位入口」总表；
  3. 本书与姊妹篇 `ai-eval-docs` 的明确分工（本书讲「使用与构建闭环」，姊妹篇讲「科学评测方法论」）；
  4. 本书的「冷热分离」阅读说明（正文讲稳定原则，易变的产品、价格与框架版本统一查附录 C）与写作宪法声明（所有重要主张标注来源与核实状态）。
- **依据来源**：Anthropic Engineering《Building Effective Agents》(2024-12)（关键词：Anthropic Building Effective Agents workflows vs agents）；Ethan Mollick《Co-Intelligence: Living and Working with AI》（Portfolio / Penguin，关键词：Ethan Mollick Co-Intelligence jagged frontier，【待核实确切章节引用】）。

---

## 四、第一部分 基础：用起来（非技术重度用户）

> 目标：零代码、少术语，能独立把真实工作/生活/学习任务交给 Agent 并拿到可直接交付他人的成果，养成核查、脱敏与授权底线。概念只在「幕后原理」小框中用 1–2 句话带过。

### 部首：基础篇读者自测（5 题）

请根据你过去两周的真实情况勾选（每选一项「是」得 1 分）：
1. 我平时只拿 AI 当搜索引擎或聊天工具，很少让它读完多份文件并输出可直接发给别人的成品。
2. 面对一堆 AI 产品和「深度研究/联网/思考」按钮，我不确定该用哪个、值不值得开会员。
3. 聊到一半它开始答非所问或漏掉前面说过的话时，我常常越改越乱最后放弃。
4. 我曾把 AI 生成的内容直接发出去，后来才发现它编了出处或带有明显「AI 味」。
5. 我还没把好用的问法沉淀成固定模板，也不确定哪些隐私或操作绝不能放手让它做。

- **得分 3–5 分**：请从第 1 章完整读起，基础篇就是为你写的。
- **得分 1–2 分**：你已经会基本对话，建议速览第 1、2 章，重点精读第 3、4、6、7 章并完成第 7 章毕业验收。
- **得分 0 分（且具备基础技术背景）**：可直接跳转第二部分开头自测。

---

### 第 1 章 选对帮手，5 分钟做成第一件事

- **相对 v1 改动**：重构原第 1 章，合并原第 8 章的「用量与费用管理」；补足选产品、选模式、手机/电脑配合，改「先分类再干活」为「先做成一件事再分级」。
- **目标读者**：非技术重度用户（职场人士、自由职业者、管理者、终身学习者，日常用过简单聊天但未形成稳定工作流）。
- **读完能做到什么（可验收）**：能根据自己的主力场景选定 1–2 个顺手的工具与合适模式；能判断何时该用免费版、何时值得付费以及额度省着用法；能在 5 分钟内用手机或电脑独立委派并拿到一件真实可用成果；能把一周内的重复活分进「放心交 / 交了要查 / 不要交」三栏。
- **核心问题清单**：
  1. 「回答问题」和「替你把活干完」差在哪里？怎么选产品以及普通对话、联网研究、动手模式？
  2. 免费版够用吗？付费会员值不值，额度受限或「突然变笨」时怎么应对？
  3. 手机端和电脑端各自适合干什么活，怎样顺畅配合？
  4. 第一次交活怎么在 5 分钟内拿到立即可用的结果？
  5. 哪些活放心交给它（查、写、整理、计划、盯），哪些必须复核，哪些绝不要交？
- **练习设计**：【10–15 分钟｜零代码｜任意主流免费产品】从附录 B 选 1 项日常真实小任务（或用自己手头的一封待回邮件/一段凌乱笔记），按「5 分钟起步卡」走完一次委派，再花 5 分钟把自己本周的 10 项重复工作填入三分级清单。
- **依据来源**：
  - Anthropic Engineering《Building Effective Agents》(2024-12)（检索关键词：Anthropic Building Effective Agents simple solutions first）
  - OpenAI《A Practical Guide to Building Agents》（检索关键词：OpenAI Practical Guide Building Agents use cases）
  - Ethan Mollick《Co-Intelligence: Living and Working with AI》（Portfolio / Penguin，检索关键词：Co-Intelligence jagged frontier everyday work，【待核实具体案例页码】）
- **与上下章衔接**：承接前言定位，先帮读者选好工具并打破「只会问一句」的心智；下一章紧接着解决「交了活但它没按我想要的做」的核心难题。

---

### 第 2 章 把话说到它能干活，跑偏了怎么救

- **相对 v1 改动**：保留原第 2 章核心，新增「对话走歪、变笨、死循环时的四步急救法」，补齐非技术用户最常卡死的断点。
- **目标读者**：非技术重度用户。
- **读完能做到什么（可验收）**：能用「目标 + 背景 + 材料 + 要求 + 验收标准」五要素改写含糊指令；能在结果不满意时精准指出改动范围而不推倒重来；能在长对话走歪或反复犯错时 1 分钟内果断用「摘要重启/拆步/给示例」救回任务。
- **核心问题清单**：
  1. 为什么「帮我写份总结」总得到假大空的废话？五要素委托公式怎么套用？
  2. 什么叫「给一个像样的例子胜过说十条形容词」？
  3. 第一稿不满意时，怎样定点纠偏而不是气急败坏重打一遍？
  4. 聊了十几轮它突然忘事、胡改或死循环，哪四步急救最有效？（何时必须果断另开新对话？）
  5. （幕后原理小框）它只能看到眼前对话里的信息，且越聊越杂——这就是「上下文」。
- **练习设计**：【10–15 分钟｜零代码｜任意主流产品】拿附录 B 提供的一句「烂指令」（或自己最近一次失败对话），用五要素公式改写并做两轮定点修改，再故意提一个冲突要求观察走偏并用「带着阶段总结另开新对话」完成急救。
- **依据来源**：
  - OpenAI《Prompt Engineering Guide》（OpenAI 官方文档，检索关键词：OpenAI Prompt Engineering Guide clear instructions few-shot examples，【待核实最新修订日期】）
  - Anthropic《Prompt Engineering Overview》（Anthropic 官方文档，检索关键词：Anthropic prompt engineering be clear and direct multishot prompting，【待核实最新修订日期】）
  - Anthropic Applied AI《Effective Context Engineering for AI Agents》(2025-09)（检索关键词：Effective Context Engineering context rot attention budget）
- **与上下章衔接**：承接第 1 章选定的工具与首战体验，把「说清要求」练成肌肉记忆；下一章解决当任务不只是几句话、而是夹杂文档/照片/表格/录音时怎么喂材料。

---

### 第 3 章 喂材料：文档、照片、表格与语音

- **相对 v1 改动**：大幅扩容原第 3 章，补齐非技术用户最高频的手机拍照、语音口述/会议录音及多设备协同场景。
- **目标读者**：非技术重度用户。
- **读完能做到什么（可验收）**：能按场景把文档、表格、照片/截图与语音录音交给 Agent 做总结、对比、提取和改写；能在面对几十页大文件或多份材料时用「先目录、再分批」避免漏重点；能在手机随手采集、电脑深加工导出成品；能在上传前 2 分钟完成敏感信息脱敏。
- **核心问题清单**：
  1. 手机端怎么用最省事：语音口述变条理文案、拍白板/发票/合同/说明书直接提重点？
  2. 文档和表格交给它做「总结、对比、提取、改写」四种动作，各自最容易翻在哪？
  3. 材料太长、文件太多时，为什么一口气全塞进去反而会漏掉中间关键条款？怎样分批喂？
  4. 手机收集素材、电脑精修并导出 Word/Excel/PDF 的多设备流转怎么做最顺手？
  5. 上传合同、病历、财务表前，哪些信息必须遮掉或替换？（最小脱敏清单）
  6. （幕后原理小框）它一次能看清的材料有上限，塞得越满中间越容易被忽略。
- **练习设计**：【15 分钟｜零代码｜需支持传图/文档的免费工具】用手机拍一张随手写的清单或使用附录 B 的 2 份脱敏文档，完成「先提取结构 → 再对比差异 → 导出成可直接粘贴的表格」全过程，并先执行一次脱敏自查。
- **依据来源**：
  - Liu et al.《Lost in the Middle: How Language Models Use Long Contexts》（Stanford / UC Berkeley，TACL 2024，检索关键词：Lost in the Middle language models long contexts，【待核实确切卷期】）
  - Anthropic Applied AI《Effective Context Engineering for AI Agents》(2025-09)（检索关键词：Effective Context Engineering long context attention degradation）
  - NIST《AI Risk Management Framework: Generative AI Profile》（NIST，检索关键词：NIST Generative AI Profile data privacy sensitive information，【待核实具体条款编号】）
- **与上下章衔接**：承接第 2 章的指令清晰度，扩展到真实世界的多模态杂乱材料；材料喂进去之后，下一章解决「它交出来的东西靠不靠谱、能不能体面发给别人」。

---

### 第 4 章 让它查证，并把结果改到体面交付

- **相对 v1 改动**：合并升级原第 4 章，补齐「去 AI 味、面向同事/客户/家人的改写与人际透明边界」，根治原第 4 章偏薄与滑向概念科普的风险。
- **目标读者**：非技术重度用户。
- **读完能做到什么（可验收）**：能要求 Agent 带出处和日期回答并做快速交叉核对；能一眼识别「语气很肯定但没有依据」的可疑断言；能用三步去「AI 味」法把初稿改写为符合收件人身份的体面成品；能判断职场与生活协作中何时应透明注明 AI 辅助。
- **核心问题清单**：
  1. 怎样问才能逼它先查证、给出原文出处与时间，而不是顺口编造？
  2. 政策、价格、医药、法律等高时效/高风险信息，怎样用「反问+交叉核对」把错漏抓出来？
  3. 怎样一眼识破「说得滴水不漏但其实在编」的典型信号？
  4. 为什么别人一眼就能看出你发的是「AI 写的」？怎样去掉套话、对齐自己的口吻与格式？
  5. 发给老板的汇报、发给客户的邮件、发给家人的攻略，改写侧重点和透明署名边界有何不同？
  6. （幕后原理小框）它本质上在按概率续写「听起来最像正确答案的话」，不知道时也会说得很自信（幻觉）。
- **练习设计**：【15 分钟｜零代码｜需联网搜索功能】选一个近期发生且带具体数字/政策的真实问题让它查证并列出出处，亲手核对其中 2 条关键事实抓出偏差或时效缺口，再把最终结论改写成一段 150 字以内、毫无 AI 腔的微信工作汇报。
- **依据来源**：
  - OpenAI《Prompt Engineering Guide》（OpenAI 官方文档，检索关键词：OpenAI prompt engineering reference text citations reduce hallucinations，【待核实最新修订日期】）
  - Anthropic《Prompt Engineering Overview》（Anthropic 官方文档，检索关键词：Anthropic reduce hallucinations allow Claude to say I don't know citations，【待核实最新修订日期】）
  - Ethan Mollick《Co-Intelligence: Living and Working with AI》（Portfolio / Penguin，检索关键词：Co-Intelligence human in the loop disclosure workplace norms，【待核实具体章节】）
- **与上下章衔接**：承接第 3 章输入材料后的产出质量把关，补足「对内查实 + 对外体面」两道关；下一章把前四章全部串起来，跑通工作、生活、学习三条完整日常实战。

---

### 第 5 章 日常实战：工作、生活与学习全流程

- **相对 v1 改动**：保留原第 5 章三条主线，在场景中显式融入语音/图片入口、去 AI 味交付和与同事/家人的多人协作环节。
- **目标读者**：非技术重度用户。
- **读完能做到什么（可验收）**：能独立按「交代 → 喂料 → 返工纠偏 → 查证改写 → 交付协作」五步法跑通一个完整的工作、生活或学习任务，并把产出直接落地到日常使用中。
- **核心问题清单**：
  1. **工作全流程**：怎样把一场 40 分钟会议录音/杂乱记录，整理成带责任人与截止日期的纪要，并一键拆出群公告与跟进邮件？
  2. **生活与家庭协作全流程**：怎样整合家人的碎片诉求与比价信息，做出带预算、备选与核查项的旅行/采购方案并共享决策？
  3. **学习全流程**：怎样用语音或文字让它当严师陪练（出题、追问、苏格拉底式纠错、周期复盘），而不是替你写作业？
  4. 复杂任务做到一半卡壳，怎样拆分阶段验收，避免最后全盘返工？
- **练习设计**：【15 分钟｜零代码｜任意主流产品】在工作、生活、学习三个模板中任选 1 个最贴近你本周真实需求的场景（或用附录 B 示例素材），严格按五步走完并输出一份今天就能用上的真实文档/计划。
- **依据来源**：
  - OpenAI《A Practical Guide to Building Agents》（检索关键词：OpenAI practical guide human workflow orchestration examples）
  - Anthropic Engineering《Building Effective Agents》(2024-12)（检索关键词：Anthropic Building Effective Agents evaluator-optimizer iterative refinement）
  - Ethan Mollick 关于 AI 作为导师与协作伙伴的实践文章（One Useful Thing 博客，检索关键词：Ethan Mollick AI tutor structured prompting，【待核实确切篇名与日期】）
- **与上下章衔接**：这是基础篇前四章技能的综合演练；做完一两次顺手流程后，读者马上会问「每次都从头交代太累了，怎么让它记住我的规矩」，自然引出第 6 章。

---

### 第 6 章 教它你的习惯：偏好、模板与共享

- **相对 v1 改动**：优化原第 6 章，正文彻底去术语化（以「偏好 + 常用模板」代替 Skill），新增「把模板共享给同事/家人一起用」和定期纠错清理步骤。
- **目标读者**：非技术重度用户。
- **读完能做到什么（可验收）**：能配置个人长期偏好（身份、语气、禁忌与常用格式）；能把一次好用的多步做法沉淀为可反复调用的专属模板；能把模板打包发给同事或家人直接使用；能发现并删改它记错的旧信息，严守隐私禁区。
- **核心问题清单**：
  1. 哪些习惯值得写进「长期偏好」（如写作语气、称呼、常用单位与格式），哪些只该在单次任务里说？
  2. 怎么把第 5 章跑顺的一次做法，改造成下次只需填 3 个空就能直接用的「常用模板」？
  3. 怎么把好用的模板分享给同事或家人，让他们不用懂原理也能复用？
  4. 它记错了你的信息或沿用了过时旧习惯，怎样检查、纠正与定期大扫除？
  5. 哪些信息永远不要放进记忆（密码、验证码、银行卡、证件号、未公开商业机密）？
  6. （幕后原理小框）记住偏好叫「记忆」，把固定做法打包复用在技术圈常被称为「Skill」。
- **练习设计**：【15 分钟｜零代码｜任意支持自定义指令/记忆或自定义助手的产品，附纯文本粘贴降级版】把你第 5 章跑通的流程提炼成 1 份不到 200 字的「个人模板」，用它在新对话里处理另一件同类任务验证复用效果，再检查并清理一次你的工具记忆列表。
- **依据来源**：
  - Anthropic 官方文档关于 Custom Preferences / Projects / Agent Skills 概念说明（Anthropic Docs / Engineering，检索关键词：Anthropic Projects custom instructions Agent Skills overview，【待核实最新篇名与日期】）
  - OpenAI 官方文档关于 Memory 与 Custom Instructions 使用说明（OpenAI Help Center / Docs，检索关键词：OpenAI ChatGPT memory custom instructions controls，【待核实最新修订日期】）
- **与上下章衔接**：承接第 5 章的端到端实战，把一次性成果固化为可复用资产；既然常用流程已跑顺，下一章探讨哪些事可以让它定时替你盯着办，以及不可逾越的安全与验收底线。

---

### 第 7 章 让它替你盯着办与安全底线

- **相对 v1 改动**：合并原第 7 章与原第 8 章；收窄自动化到消费级产品开箱即用功能并加降级替代方案（消除劝退风险），将「自动执行」与「授权红线、隐私安全、毕业验收」强绑定。
- **目标读者**：非技术重度用户。
- **读完能做到什么（可验收）**：能用消费级产品设置 1 条克制的定时提醒或信息汇总任务（或使用周期复查替代方案）；能守住「付款、对外发送、删除/覆盖」三类动作必须人工确认的铁律；能排查账号与连接权限隐患；能用交付总检清单独立完成基础篇毕业实战。
- **核心问题清单**：
  1. 哪些事适合让它按时盯着办（早报汇总、截止日提醒、固定主题追踪），哪些绝不该全自动？
  2. 怎样设定通知频率与触发条件，防止定时任务变成制造焦虑的垃圾消息？
  3. 为什么「付款、对外发送、删除数据」三类动作必须永远留给你自己点确认？
  4. 给工具连上邮箱、日历、网盘前，哪 4 个权限问题必须看清？账号安全怎么保底？
  5. 拿到最终成果前，怎样用「60 秒交付总检清单」（事实、完整、出处、格式、脱敏、可发送性）把最后一关？
  6. （幕后原理小框）当它不只说话、还能连工具动手干活时，核心风险来自「授权边界」与外部信息诱导。
- **练习设计**：【基础篇毕业实战｜30 分钟｜零代码｜含无定时功能降级路径】选定 1 项本周真实多步骤任务（涵盖查证 + 喂材料 + 套用第 6 章模板 + 体面改写），从交代到按总检清单自查独立完成交付，并检查自己常用 AI 账号的已授权连接与隐私设置（如产品支持，顺手设 1 条每周一早上的轻提醒）。
- **依据来源**：
  - Simon Willison《The lethal trifecta for AI agents》（Simon Willison's Weblog，检索关键词：Simon Willison lethal trifecta private data untrusted content external communication）
  - OWASP《OWASP Top 10 for Large Language Model Applications》（OWASP，检索关键词：OWASP LLM Top 10 excessive agency sensitive information disclosure，【待核实最新版本号】）
  - OpenAI《A Practical Guide to Building Agents》（检索关键词：OpenAI practical guide guardrails human intervention high-risk actions）
- **与上下章衔接**：为第一部分画上句号。读完本章并完成毕业验收，非技术重度用户已具备完整的日常使用手艺；若希望进一步理解背后机制、连接本地与团队工具链，请阅读部尾验收清单与跃迁评估。

---

### 部尾：基础篇毕业验收清单与跨层跃迁评估

- **毕业验收清单（需全部打勾）**：
  - [ ] 已选定适合自己的 1–2 个主力工具，明确付费/免费策略与手机/电脑分工；
  - [ ] 能在 2 分钟内用五要素公式交代清晰任务，并在对话走歪时迅速重启救回；
  - [ ] 能处理文档、图片、表格与语音材料，大材料会分批，上传前必脱敏；
  - [ ] 养成要出处、查关键事实、去 AI 味再发给同事/家人的习惯；
  - [ ] 至少沉淀了 2 个可反复复用的个人模板，且记忆里无敏感凭证；
  - [ ] 清楚付款、发送、删除三类红线，独立完成了第 7 章毕业多步任务并通过总检。
- **是否要进入第二部分（进阶篇）？**
  - 如果你只需日常高效使用，读到这里已经功德圆满。
  - 如果你想让 Agent 接入代码库、本地文件、外部服务，或替团队搭建可复用自动化流程：请先完成第二部分开头的自测；若你没有技术背景，请先花 15 分钟读完**附录 E.1《基础→进阶前置速查卡》**（认识 Markdown、基础终端、JSON 与环境变量），再进入第 8 章。

---

## 五、第二部分 进阶：用得可靠（有技术背景）

> 目标：理解底层机制、选对模型与工具链、管住上下文与成本、守住安全与合规、能用现成产品组装出可回归测试的个人或小团队 Agent 系统。练习以配置、Markdown、规范文档与少量脚本为主。

### 部首：进阶篇读者自测（6 题）与前置准备

勾选你当前**尚做不到或拿不准**的项：
1. Agent 跑失败时，我能读懂完整工具调用轨迹，在 5 分钟内分清是任务描述、上下文、工具还是模型本身的问题。
2. 我有一套清晰判据，知道何时该写脚本、何时用固定工作流、何时才上 Agent，并能估算 token 成本。
3. 我会结合上下文预算管理、文件化状态与检索工具处理超长任务，而不是无脑塞进一个对话窗口。
4. 我知道何时该直接用 CLI/现有工具链，何时才接入 MCP，并会按安全清单审查第三方 MCP 服务。
5. 我能编写可稳定触发的 Skill 与团队规范文件，并用小型回归评测集在换模型或改配置前做验证。
6. 我能分清企业数据保留条款、提示注入路径与最小权限边界，并把个人零散用法组装成可持续运转的系统。

- **勾选 ≥ 2 项**：第二部分正是你的主战场。
- **全部已熟练掌握且希望从零写代码造运行时/编排/评测平台**：可跳过本部分，直接做第三部分自测。
- **前置能力检查**：默认能看懂 Markdown、YAML/JSON、基本命令行操作与环境变量。从基础篇跃迁的读者请先浏览**附录 E.1**（15 分钟）。

---

### 第 8 章 Agent 工作机制与排错全图

- **相对 v1 改动**：强化原第 9 章，加入可复用的「五步排错诊断树」和跨层术语衔接，让读者一开篇就能看穿黑盒。
- **目标读者**：有技术背景的用户（研发、测试、技术 PM、数据分析师、运维/效率工程师）。
- **读完能做到什么（可验收）**：能画出 Model、Harness、Tool、Environment 四者的职责边界与一次循环的数据流；能读懂一份真实 Agent 执行轨迹（含系统提示、工具调用、工具返回与终止条件）；能用五步排错诊断树将任意一次真实失败准确归因到具体层级。
- **核心问题清单**：
  1. 一个 Agent 在后台到底如何循环运转（感知—规划—行动—观察）？什么决定它什么时候停下来？
  2. 模型（Model）、脚手架/运行时（Harness）、工具（Tool）、环境（Environment）四者各自负责什么？换了框架为什么同款模型表现天差地别？
  3. 一条完整的执行轨迹（Trace）里藏着哪些关键排错信号？
  4. 任务跑崩了，怎样用五步诊断树快速判断问题出在任务定义、上下文、工具接口、环境状态还是模型能力上限？
- **练习设计**：【25–30 分钟｜无需写业务代码｜提供标准轨迹样例与自采指引】阅读 2 份附带的真实脱敏失败轨迹（或导出自己编程/工具 Agent 的一次失败日志），用五步排错诊断树完成归因定位，并写出最小修复方案验证复跑。
- **依据来源**：
  - Anthropic Engineering《Building Effective Agents》(2024-12)（检索关键词：Anthropic Building Effective Agents augmented LLM agent loop）
  - Yao et al.《ReAct: Synergizing Reasoning and Acting in Language Models》（Princeton / Google Research，ICLR 2023，检索关键词：ReAct Reasoning and Acting language models）
  - OpenAI《A Practical Guide to Building Agents》（检索关键词：OpenAI Practical Guide Building Agents core components model tools instructions）
- **与上下章衔接**：为整个进阶篇建立统一心智模型与排错坐标系；看懂 Agent 怎么转之后，下一章马上回答最现实的工程决策——什么活根本不该上 Agent，以及怎么选模型、控账单。

---

### 第 9 章 模型选型、成本控制与使用边界

- **相对 v1 改动**：**新增章节**，填补进阶篇最痛的工程盲区（克制选型、模型档位匹配、成本账本与缓存习惯）。
- **目标读者**：有技术背景的用户。
- **读完能做到什么（可验收）**：能对一个具体业务需求准确决策该用「纯代码 / 固定工作流 / 自主 Agent」；能按任务难度、延迟和成本匹配推理模型、通用主力模型与轻量快模型；能算出自己常用工作流的单次任务成本并识别费用黑洞；能在配置和日常用法中保留提示缓存命中率。
- **核心问题清单**：
  1. 什么时候上 Agent 纯属杀鸡用牛刀？确定性代码、固定工作流与自主 Agent 的选用决策树怎么画？
  2. 推理模型（深度思考）、通用主力模型与轻量快速模型各适合哪类子任务？怎样混搭提效降本？
  3. 订阅制会员 vs API 按量计费怎么算账？为什么多轮 Agent 的 token 账单经常呈平方级暴涨？
  4. 提示缓存（Prompt Caching）是怎么省钱提速的？日常哪些配置习惯会不小心把缓存打穿？
- **练习设计**：【25–30 分钟｜表格计算 + 配置改造】挑出你手头 3 个高频自动化需求，用决策树重新定性（至少找出 1 个应降级为脚本或固定工作流的任务），并用附录 B 的成本估算卡测算一次典型长任务在「单模型硬跑」与「分级选型+保缓存」下的消耗差异。
- **依据来源**：
  - Anthropic Engineering《Building Effective Agents》(2024-12)（检索关键词：Anthropic Building Effective Agents when to use agents vs workflows）
  - OpenAI《A Practical Guide to Building Agents》（检索关键词：OpenAI Practical Guide selecting models cost latency tradeoffs）
  - Manus 团队工程博客《Context Engineering for AI Agents: Lessons from Building Manus》（Manus AI，检索关键词：Context Engineering Lessons from Building Manus KV-cache cost，【待核实确切发布日期】）
- **与上下章衔接**：承接第 8 章的运行机制，帮读者算清 ROI 和架构边界；看清 token 为什么越滚越贵之后，下一章直接切入控制质量与成本的头号杠杆——上下文工程。

---

### 第 10 章 上下文工程实战

- **相对 v1 改动**：保留原第 10 章骨架，明确剥离基础模型缓存定价（已入第 9 章）并界定「直接搜索工具 vs RAG」的工程边界。
- **目标读者**：有技术背景的用户。
- **读完能做到什么（可验收）**：能把上下文当有限注意力预算管理，识别上下文腐化（Context Rot）与污染征兆；能熟练用筛选、阶段摘要、外部状态文件（计划/进度文档）管理跨小时长任务；能判断何时直接用文件搜索/精确工具胜过接入向量 RAG。
- **核心问题清单**：
  1. 为什么窗口标称支持几十万字，塞到一半质量就断崖下跌？（上下文是注意力预算而非仓库）
  2. 信息怎么选、怎么排、何时压缩？手动整理摘要与自动压缩各自的利弊是什么？
  3. 怎样把计划、中间结论与任务状态写进外部 Markdown/结构化文件，实现干净的接力续跑？
  4. 传统 RAG 在 Agent 时代的位置在哪？为什么对代码库和文档库，主动检索工具（如 grep/目录导航）经常打败预先切片 RAG？
  5. 失败尝试和过期上下文怎样污染后续判断，怎样做隔离与清理？
- **练习设计**：【30 分钟｜Markdown + 现有编程/桌面 Agent】拿一个跨多文件的真实分析或重构任务，对比「一条长对话一撸到底」与「拆成 `plan.md` + `progress.md` 分阶段清上下文接力」两次执行的准确度、返工次数与消耗。
- **依据来源**：
  - Anthropic Applied AI《Effective Context Engineering for AI Agents》(2025-09)（检索关键词：Effective Context Engineering AI Agents context rot compaction structured note-taking）
  - Liu et al.《Lost in the Middle: How Language Models Use Long Contexts》（Stanford / UC Berkeley，TACL 2024，检索关键词：Lost in the Middle long contexts）
  - Manus 团队工程博客《Context Engineering for AI Agents: Lessons from Building Manus》（Manus AI，检索关键词：Building Manus todo.md attention manipulation context engineering，【待核实确切发布日期】）
- **与上下章衔接**：承接第 9 章的成本与注意力约束，建立干净的上下文工作法；信息输入管住了，下一章解决如何安全可靠地让 Agent 连接外部世界与现有工具链。

---

### 第 11 章 工具接入：CLI、现有工具链与 MCP

- **相对 v1 改动**：扩容原第 11 章，加入「原生 CLI / Git / IDE / Webhook vs MCP」对比选型，破除盲目堆砌 MCP 的误区。
- **目标读者**：有技术背景的用户。
- **读完能做到什么（可验收）**：能理解工具调用机制与工具描述对上下文预算的占用；能判断一个外部能力该走原生 CLI/脚本、Webhook 还是 MCP；能安全配置并验证一个 MCP 服务；能用 MCP 审查清单评估第三方服务的权限、数据去向与提示注入风险。
- **核心问题清单**：
  1. 工具调用底层传了什么？为什么挂太多工具（尤其是冗长工具描述）反而让 Agent 变笨？
  2. 原生 CLI/脚本、IDE/Git 钩子、Webhook 与 MCP 怎么选？什么时候直接用 CLI 比接 MCP 更稳更省？
  3. MCP 到底是什么（开放连接协议而非工具本身），标准配置、传输方式与权限分级怎么配？
  4. 接入任何第三方 MCP 前，审查清单哪 5 项必须核对（来源可信度、最小权限、写操作隔离、数据外传路径、日志审计）？
  5. 外部网页、邮件、Issue 和工具返回值如何成为提示注入入口？（初识致命三要素与使用层防御习惯）
- **练习设计**：【30 分钟｜配置文件 + 清单审查】挑 1 个常用外部数据源（如本地文档库/Issue/日历），先用「CLI vs MCP 决策表」做选型，再配置 1 个只读 MCP 服务并用附录 B 的《MCP 审查清单》完成一次安全审计与只读边界验证。
- **依据来源**：
  - Model Context Protocol 官方规范（Anthropic / MCP 开源社区，检索关键词：Model Context Protocol specification architecture security tools）
  - Simon Willison《The lethal trifecta for AI agents》（Simon Willison's Weblog，检索关键词：Simon Willison lethal trifecta prompt injection）
  - Anthropic Engineering《Writing effective tools for agents — with agents》（Anthropic Engineering，检索关键词：Anthropic writing effective tools for agents tool descriptions，【待核实确切发布日期】）
- **与上下章衔接**：承接第 10 章的上下文预算（工具过多会吞掉上下文），帮读者打通执行手脚；手脚配齐后，下一章解决如何把重复的组合动作沉淀为团队可共享的 Skill 资产。

---

### 第 12 章 Skill 工程与团队资产共享

- **相对 v1 改动**：扩容原第 12 章，新增「项目级规范文件（`CLAUDE.md` / `AGENTS.md`）与团队共享 Skill 仓库治理」，覆盖小团队协作痛点。
- **目标读者**：有技术背景的用户（含带 3–10 人小团队的技术负责人/PM）。
- **读完能做到什么（可验收）**：能写出触发精准、结构清晰、支持渐进披露的 Skill；能在 Skill、单次 Prompt、确定性 Workflow 和脚本代码之间做准确选型；能设计团队共享的项目规范文件与 Skill 仓库版本流程，并通过小样例验证改版不回归。
- **核心问题清单**：
  1. 为什么精心写的 Skill 经常「该触发时不触发，不该触发时乱触发」？触发描述与边界怎么写？
  2. 什么是渐进披露（Progressive Disclosure）？如何把目录、主流程与参考细则分层放，避免塞爆上下文？
  3. Skill、Prompt 模板、固定 Workflow、脚本代码四者怎么选，避免把该写死成代码的逻辑塞进自然语言？
  4. 团队协作怎么搞：仓库级规范文件（如 `CLAUDE.md` / `AGENTS.md`）、团队共享 Skill 目录、PR 评审与版本管理如何落地？
  5. 改完 Skill 怎么快速测有没有改坏旧场景？（为第 15 章轻量评测埋下伏笔）
- **练习设计**：【30–40 分钟｜Markdown 规范 + 5 条触发测试】把你团队或个人一个高频多步任务（如 PR 审查、周报汇总或数据分析）写成带渐进披露目录结构的 Skill，准备 3 条正例 + 2 条易混淆反例验证触发准确率并提交至 Git 版本记录。
- **依据来源**：
  - Anthropic Engineering 关于 Agent Skills 与渐进披露设计的工程文章及文档（Anthropic，检索关键词：Anthropic Agent Skills progressive disclosure CLAUDE.md best practices，【待核实确切篇名与发布日期】）
  - Anthropic Engineering《Building Effective Agents》(2024-12)（检索关键词：Anthropic Building Effective Agents workflows prompt chaining）
  - 业内开源项目级 Agent 规范实践（如 `AGENTS.md` 社区规范，检索关键词：AGENTS.md convention repository agent instructions，【待核实主导方与最新状态】）
- **与上下章衔接**：承接第 11 章工具能力，把「如何调用工具做一类事」沉淀为程序性复用资产；程序性套路搞定后，下一章处理更棘手的长期跨会话知识——记忆设计。

---

### 第 13 章 记忆设计与知识治理

- **相对 v1 改动**：重塑原第 13 章，明确与高阶篇第 20 章的边界——本章聚焦「人可读的文件化记忆与治理」，弱化向量库实现，强化真实拆除案例的工程警示价值。
- **目标读者**：有技术背景的用户。
- **读完能做到什么（可验收）**：能区分情景、语义、程序性三类记忆在日常 Agent 体系里的落地载体；能设计一套可人工审查、可版本追踪的文件化记忆结构；能制定写入门槛、冲突纠正与定期遗忘规则；能判断何时根本不该自建复杂记忆中间件。
- **核心问题清单**：
  1. 情景记忆（发生过什么）、语义记忆（长期事实与偏好）、程序性记忆（怎么做事）在工程上各自对应什么文件与载体？
  2. 为什么绝大多数个人与小团队场景下，人可读的 Markdown 文件化记忆比黑盒向量记忆系统更可靠？
  3. 写入策略怎么定（谁来写、记多细、何时去重），才能防止记忆越攒越脏、互相打架？
  4. 记忆过时或冲突怎么纠正与遗忘？哪些敏感信息必须与记忆库物理隔离？
  5. **深度案例复盘**：一次自托管记忆系统的拆除复盘——当初为什么搭、线上出了什么毛病、拆回文件化架构后哪些指标反而变好了？（公开版保留完整问题结构与量级变化，敏感实体全脱敏）
- **练习设计**：【25–30 分钟｜Markdown 目录设计 + 冲突演练】为你的工作区设计一套三层文件化记忆目录（核心约束、长期事实、阶段工作日志），设定写入与月度清理规则，并故意制造两条矛盾偏好测试 Agent 的读取与纠正行为。
- **依据来源**：
  - Sumers et al.《Cognitive Architectures for Language Agents (CoALA)》（Princeton University，TMLR 2024，检索关键词：CoALA episodic semantic procedural memory language agents，【待核实确切刊期】）
  - Anthropic Applied AI《Effective Context Engineering for AI Agents》(2025-09)（检索关键词：Effective Context Engineering structured note-taking external memory）
  - 本团队一手实践（T3 来源标注）：自托管记忆系统拆除工程复盘（公开版脱敏处理）
- **与上下章衔接**：承接第 12 章的程序性资产（Skill），补齐个人/团队的事实与历史记忆；单 Agent 的上下文、工具、Skill 与记忆全部就位后，下一章解决单 Agent 忙不过来时的委派与多 Agent 协作。

---

### 第 14 章 委派与多 Agent 协作

- **相对 v1 改动**：保留原第 14 章骨架，强化「何时多 Agent 反而不如单 Agent」的清醒权衡，对照业内正反两派工程实证。
- **目标读者**：有技术背景的用户。
- **读完能做到什么（可验收）**：能识别哪些任务适合拆成子 Agent 并行、哪些强耦合任务必须单线程完成；能写出高质量的委派简报（目标、边界、输入材料、验收标准）；能设置中间产物检查点并用独立裁判角色做交叉验收；能对派活失败准确归因。
- **核心问题清单**：
  1. 什么时候该拆给多个子 Agent，什么时候死守单 Agent 反而更快更准？（信息可独立性判据）
  2. 给子 Agent 派活的「委派简报」必须包含哪 5 项，才能防止子 Agent 跑偏或丢失全局意图？
  3. 主控与子 worker 怎样通过检查点与文件化中间产物交接，避免上下文互相污染？
  4. 怎样引入独立的「审查/裁判」角色抓错，以及成本、延迟、可靠性三角如何权衡？
  5. 派活失败时怎么归因：是任务拆太碎、简报漏前提、交接格式没定死，还是子任务间隐含依赖？
- **练习设计**：【30–40 分钟｜简报撰写 + 子 Agent 实战】选一个可并行拆解的调研或代码审查任务，使用附录 B 的《委派简报模板》拆成 2 个独立子任务分别派发，再用 1 个只看交付物与验收标准的独立审查会话做挑刺验收，对比直接单会话处理的质量与耗时。
- **依据来源**：
  - Anthropic Engineering《How we built our multi-agent research system》（检索关键词：Anthropic multi-agent research system orchestrator worker delegation）
  - Cognition AI《Don't Build Multi-Agents》（Cognition 工程博客，检索关键词：Cognition Don't Build Multi-Agents context sharing reliability，【待核实确切发布日期】）
  - OpenAI《A Practical Guide to Building Agents》（检索关键词：OpenAI practical guide multi-agent manager decentralized handoffs）
- **与上下章衔接**：承接前面单 Agent 的全套配置，把单兵作战升级为有章法的协同派活；并发与自主度一提高，安全敞口与回归风险瞬间放大，下一章立起安全、合规与轻量评测三道护栏。

---

### 第 15 章 安全、数据合规与轻量评测

- **相对 v1 改动**：升级原第 15 章，补齐技术用户在企业/团队落地的核心门槛——数据隐私、零保留条款、PII 脱敏与云端/本地合规取舍。
- **目标读者**：有技术背景的用户。
- **读完能做到什么（可验收）**：能基于致命三要素识别自己工作流中的越权与注入组合风险并施加最小权限隔离；能安全管理 API 密钥与不可逆动作的人类审批门；能判断不同敏感级别数据该走个人版、企业零保留 API 还是本地模型；能给自己的 1 个高频任务建出 15–30 条轻量回归集并在换模型/改 Skill 时跑通验证。
- **核心问题清单**：
  1. 致命三要素（私密数据 + 不可信外部内容 + 对外通信/写权限）同时出现会怎样？如何在配置层打断其中至少一环？
  2. 密钥管理、只读默认、文件/命令白名单与不可逆动作的人类审批门（Human-in-the-loop）怎么配才不形同虚设？
  3. **数据与合规底线**：消费级订阅与企业/API 的数据留存与训练条款有何区别？涉及源码、客户 PII 与合规数据时，云端零保留 vs 本地模型怎么选？如何避免团队陷入影子 AI 风险？
  4. 换了个新模型、改了版 Skill 怕暗中退化，怎样用 15–30 个代表性真实样本建一套最小回归评测集？（与姊妹篇 `ai-eval-docs` 衔接指引）
- **练习设计**：【30–40 分钟｜安全自检 + 轻量评测集搭建】先对你正在用的 1 条工作流画一份致命三要素与数据流向自检表并补上最小权限/脱敏规则；再针对第 12 章写的 Skill 整理 15 条测试样例（含 5 条边界/对抗用例）与通过标准，跑一次基线记录。
- **依据来源**：
  - Simon Willison《The lethal trifecta for AI agents》（Simon Willison's Weblog，检索关键词：Simon Willison lethal trifecta defense）
  - Anthropic《Claude Code sandboxing》（Anthropic Engineering，检索关键词：Anthropic Claude Code sandboxing permission boundaries filesystem network）
  - OWASP《OWASP Top 10 for Large Language Model Applications》与 Agentic 安全威胁指南（OWASP，检索关键词：OWASP GenAI security project agentic AI threats mitigations，【待核实最新版本号】）
  - NIST《AI Risk Management Framework: Generative AI Profile》（NIST，检索关键词：NIST Generative AI Profile data governance privacy compliance，【待核实条款】）
- **与上下章衔接**：把前面所有能力关进安全、合规和可验证的笼子里；至此零件与护栏全部齐备，下一章把它们组装成进阶篇毕业作品。

---

### 第 16 章 毕业作品：分阶段组装你的个人（或小团队）Agent 系统

- **相对 v1 改动**：升级原第 16 章，将一次性大而全装配改为**三阶段渐进交付**，纳入成本账本与小团队扩展，并确保脱敏案例具备完整工程信息量。
- **目标读者**：有技术背景的用户。
- **读完能做到什么（可验收）**：能用现成产品分三个可验收阶段组装出一套稳定运行的个人或小团队 Agent 系统；能画出全系统的数据流、权限边界与灾备备份方案；能建立月度成本、记忆清理与回归验收的日常治理节奏。
- **核心问题清单**：
  1. 为什么组装系统最忌「一天全装完」？三阶段渐进路径怎么走（阶段 1 核心工作台 + 规范与文件化记忆 → 阶段 2 接入精选工具与定时自动化 → 阶段 3 挂上成本账本、安全审计与回归守护）？
  2. 个人助理、编程/文档 Agent、记忆目录、外部工具与定时触发之间的数据流和单点故障怎么设计？
  3. 备份、迁移与防厂商锁定怎么做（配置、Skill、记忆全部纯文本版本化）？
  4. 系统跑起来之后，周度/月度治理习惯（清陈旧记忆、看账单、跑回归、删不用工具）怎么维持？
  5. **深度案例复盘**：一条每日自动运行的内容流水线——架构分层、人机审批点、成本结构与故障兜底（公开版全量架构脱敏呈现）。
- **练习设计**：【进阶篇毕业作品｜可拆为 3 次 × 45 分钟｜配置 + Markdown + 少量胶水脚本】基于第 8–15 章沉淀的配置、Skill、文件化记忆与轻量回归集，完成自己个人或小团队系统的至少前两个阶段装配，画出系统数据流与权限边界图，并用真实周任务连续试运行 3 天记录一次复盘。
- **依据来源**：
  - Anthropic Engineering《Building Effective Agents》(2024-12)（检索关键词：Anthropic Building Effective Agents composable patterns production）
  - OpenAI《A Practical Guide to Building Agents》（检索关键词：OpenAI Practical Guide operationalizing agents monitoring）
  - 本团队一手实践（T3 来源标注）：每日自动运行内容流水线架构与治理复盘（公开版脱敏处理）
- **与上下章衔接**：为第二部分收官，兑现「用现成产品组装出可靠的个人/小团队 Agent 系统」；当现成产品不够定制、需要彻底掌控运行时、沙箱、持久化与大规模编排时，就到了进入第三部分「自己造系统」的时刻。

---

### 部尾：进阶篇毕业验收清单与高阶篇准入评估

- **毕业验收清单（需全部打勾）**：
  - [ ] 能阅读执行轨迹并准确区分失败出在任务、上下文、工具还是模型层；
  - [ ] 能用代码/工作流/Agent 决策树做架构选型，并能估算与控制典型任务的 token 成本；
  - [ ] 已掌握文件化状态管理、上下文清理与 CLI/MCP 混合工具接入审查；
  - [ ] 至少维护 1 个经过正反例测试的 Skill 与一套清晰的文件化记忆目录；
  - [ ] 能写出合格的委派简报，懂得单/多 Agent 权衡与独立验收；
  - [ ] 为核心工作流建立了数据合规与致命三要素防护，配有 15+ 样例的轻量回归集，并完成了第 16 章系统装配试运行。
- **是否要进入第三部分（高阶篇）？**
  - 如果你的目标是用好现有生态高效产出，进阶篇已足以覆盖绝大多数职场与个人工程场景。
  - 如果你是软件工程师/AI 系统工程师，需要亲手开发、运营和评测生产级 Agent 产品：请确认具备异步 HTTP 调用、JSON Schema、基础并发与单元测试能力（可快速核对**附录 E.2**），然后开启第三部分。

---

## 六、第三部分 高阶：造系统（具备编程能力）

> 目标：从零设计、实现并运营生产级 Agent 系统，掌握框架之下的第一性原理，以评测驱动系统演化。全篇以贯穿仓库 **`mini-agent`**（Python 3.11+ 为主，极少依赖，支持零成本离线 Mock 回放模式与低成本预算熔断实测模式）的递进代码实验为主线。

### 部首：高阶篇读者自测（6 题）与实验环境契约

勾选你希望通过亲手写代码攻克的工程问题：
1. 不依赖任何 Agent 框架，我能否写出带流式输出、中断取消、错误恢复与停止护栏的最小运行时？
2. 我能否自己实现 MCP 服务端/客户端，并在代码和系统层落地委托授权、执行沙箱与浏览器/GUI 隔离？
3. 我能否实现上下文压缩、只追加缓存优化、Skill 按需加载器以及长程任务的断点续跑（Durable Execution）？
4. 我能否对比并工程化实现纯文件检索 vs 混合检索长期记忆，并用指标证明复杂方案是否真的更值？
5. 我能否设计多 Agent 编排引擎与跨系统协议交接，防止并发死锁、上下文折损和成本失控？
6. 我能否搭建轨迹/结果评测流水线、CI 回归门禁、OpenTelemetry 可观测性、熔断关停与动态路由？

- **环境契约（保障可复现与零门槛起步）**：统一配套仓库 `mini-agent` 按章设 `ch17-start`…`ch23-solution` 快照分支；内置确定性 LLM 回放器，无需 API Key 即可跑通全部单测与状态机验收；开启实测模式时默认启用硬性费用上限熔断。

---

### 第 17 章 从零实现最小 Agent 运行时

- **相对 v1 改动**：强化原第 17 章，正式确立贯穿第 17–24 章的共享代码底座 `mini-agent` 与「Model–Harness–Environment」工程契约。
- **目标读者**：具备编程能力的软件工程师、AI 应用开发者、架构师。
- **读完能做到什么（可验收）**：能不借助任何高层框架从零实现一个完整可控的 `mini-agent` 核心循环（模型适配、工具分发、显式状态机、流式输出、中断与错误恢复、步数/token 硬护栏）；能把无框架实现与主流框架做代码级拆解对比，看清框架到底封装了什么、又隐藏了什么代价。
- **核心问题清单**：
  1. Model–Harness–Environment 三层接口契约怎么划，才能保证换模型、换工具、换运行环境不牵一发动全身？
  2. 最小控制循环的核心状态机有哪些状态？如何设计硬性停止条件（最大步数、超时、重复循环检测、预算耗尽）？
  3. 流式输出（Streaming）、用户中途打断（Cancellation）与部分工具调用失败怎么优雅处理而不留脏状态？
  4. 可重试错误（限流/网络抖动）、模型格式错误（非法参数）与致命错误如何分层恢复？
  5. 对比无框架 mini harness 与主流框架版实现：框架替你省了什么，又在调试和可控性上让你付出了什么？
- **练习设计**：【核心实验 45–60 分钟｜延伸 1 小时｜`ch17-start`｜Mock 零费用 + 可选实测】补全 `mini-agent` 的事件循环、工具分发器、流式中断处理与预算护栏，跑通离线 `pytest` 套件并用真实模型完成一次多步文件分析任务，对比同一任务的框架版调用轨迹。
- **依据来源**：
  - Anthropic Engineering《Building Effective Agents》(2024-12)（检索关键词：Anthropic Building Effective Agents frameworks vs raw LLM API）
  - OpenAI《A Practical Guide to Building Agents》（检索关键词：OpenAI Practical Guide agent execution loop exit conditions）
  - Yao et al.《ReAct: Synergizing Reasoning and Acting in Language Models》（Princeton / Google Research，ICLR 2023，检索关键词：ReAct loop thought action observation）
- **与上下章衔接**：打下整个高阶篇的共享代码地基 `mini-agent`；有了最小循环引擎，下一章立即攻克连接外部世界最危险也最关键的一层——工具协议、沙箱隔离与 GUI 执行环境。

---

### 第 18 章 工具协议、执行沙箱与 GUI/浏览器环境

- **相对 v1 改动**：升级原第 18 章，补足委托身份授权（OAuth/作用域传递），并将分散在原第 18/24 章的浏览器与计算机操作（Computer Use）整合为深度工程专节。
- **目标读者**：具备编程能力的工程师。
- **读完能做到什么（可验收）**：能从零实现符合规范的 MCP 服务端与客户端并接入 `mini-agent`；能按模型友好与 Token 效率原则设计工具 Schema 与可自愈错误返回；能在代码与系统层落地委托鉴权、文件系统/网络沙箱隔离与注入防御；能说出浏览器/GUI 执行环境的核心工程难点与选型权衡。
- **核心问题清单**：
  1. 如何实现生产可用的 MCP 服务端与客户端（传输层、能力协商、超时与断连恢复）？
  2. 面向模型的工具 Schema 工程怎么写：粒度划分、命名规范、参数约束，以及如何返回「能教模型自己改对」的结构化错误信息？
  3. Agent 代表用户调外部系统时，委托身份授权（如 OAuth 作用域最小化与短期令牌传递）如何工程化落地？
  4. 沙箱隔离与防注入纵深防御怎么做：容器/OS 级沙箱限制文件与外网、工具投毒检测、不可信数据与指令通道隔离？
  5. **浏览器与计算机操作（Computer Use）的特殊工程挑战**：DOM/Accessibility Tree 与像素视觉如何配合？状态漂移、长延迟、视觉提示注入与弹窗异常怎么兜底？
- **练习设计**：【核心实验 50–60 分钟｜延伸 1.5 小时｜`ch18-start`｜Mock + 本地受限沙箱/容器】为 `mini-agent` 实现一个带只读/写权限分级的自定义 MCP 服务端与客户端接入层，套上目录与网络受限沙箱，并跑通包含工具投毒与越权路径尝试的对抗测试用例。
- **依据来源**：
  - Model Context Protocol 官方规范（Anthropic / MCP 开源社区，检索关键词：Model Context Protocol server client authorization security）
  - Anthropic《Claude Code sandboxing》（Anthropic Engineering，检索关键词：Anthropic Claude Code sandboxing OS isolation filesystem network boundaries）
  - Anthropic Engineering《Writing effective tools for agents — with agents》（Anthropic Engineering，检索关键词：Anthropic writing effective tools schema error messages token efficiency，【待核实确切发布日期】）
  - Simon Willison 关于提示注入与双 LLM 模式系列文章（Simon Willison's Weblog，检索关键词：Simon Willison prompt injection dual LLM pattern lethal trifecta）
  - Xie et al.《OSWorld: Benchmarking Multimodal Agents for Open Environments in Real Computer Environments》（HKU / Salesforce 等，检索关键词：OSWorld multimodal GUI computer use agent benchmark，【待核实完整作者与年份】）
- **与上下章衔接**：承接第 17 章的最小运行时，给 `mini-agent` 装上标准化、可隔离的手脚；手脚连上后，长对话与多工具返回会迅速撑爆上下文并带来长任务中断风险，下一章解决上下文引擎、Skill 加载与持久化状态。

---

### 第 19 章 上下文引擎、Skill 运行时与持久化状态

- **相对 v1 改动**：重塑原第 19 章，**将 RAG 完整移入第 20 章消除重复**，并**补入「Skill 渐进披露运行时加载器」填补高阶篇螺旋断档**，聚焦会话内与长程运行时的上下文与状态架构。
- **目标读者**：具备编程能力的工程师。
- **读完能做到什么（可验收）**：能构建支持 Token 预算分配、动态裁剪与摘要压缩的上下文组装管线；能设计对提示缓存（Prompt Caching）友好的只追加（Append-only）消息架构；能实现按需读取的 Skill 渐进加载器与加载边界隔离；能用检查点与持久化执行模式实现长程任务的断电续跑。
- **核心问题清单**：
  1. 上下文组装管线如何分层编排（系统指令、动态工具/Skill 摘要、状态快照、历史消息、即时观察），并在预算超限时按优先级裁剪？
  2. 摘要压缩、工具输出截断与外部化引用（把大段工具返回落盘仅留指针）各自怎么实现，避免信息不可逆丢失？
  3. 如何面向提示缓存（KV-cache / Prompt Caching）设计只追加上下文，防止动态时间戳或乱序工具列表打穿缓存？
  4. **Skill 运行时实现**：如何用代码落地渐进披露加载器（启动只注索引、命中再按需读入指令与资源、限制跨 Skill 副作用），闭合高阶螺旋？
  5. 跑几十分钟甚至跨天的长程任务中途进程崩溃怎么办？检查点（Checkpointing）、幂等步记录与持久化执行（Durable Execution）怎么实现？
- **练习设计**：【核心实验 50–60 分钟｜延伸 1.5 小时｜`ch19-start`｜Mock 零费用】在 `mini-agent` 中实现上下文预算器与工具输出落盘压缩、Skill 渐进加载器以及基于 SQLite/文件快照的检查点断点续跑，跑通「中途强制杀进程 → 重启续跑无重复副作用」的自动化测试。
- **依据来源**：
  - Anthropic Applied AI《Effective Context Engineering for AI Agents》(2025-09)（检索关键词：Effective Context Engineering compaction tool result clearing progressive disclosure）
  - Manus 团队工程博客《Context Engineering for AI Agents: Lessons from Building Manus》（Manus AI，检索关键词：Context Engineering Manus append-only KV-cache offloading files，【待核实确切发布日期】）
  - Temporal 官方文档关于 Durable Execution 架构模型（Temporal Technologies，检索关键词：Temporal durable execution workflow state checkpointing deterministic replay，【待核实具体篇名】）
  - Anthropic 关于 Agent Skills 运行时渐进披露设计的工程说明（Anthropic，检索关键词：Anthropic Agent Skills progressive disclosure runtime loading，【待核实确切篇名与日期】）
- **与上下章衔接**：承接第 18 章的工具输出洪流，管住了单次长程会话的工作记忆、Skill 加载与断点续跑；接下来解决跨越多次会话、持续积累演化的「长期记忆系统」。

---

### 第 20 章 长期记忆系统实现与检索评测

- **相对 v1 改动**：精焦原第 20 章并承接原第 19 章的 RAG 工程内容；正面回应第 13 章拆除复盘的教训，以「架构取舍 + 数据评测」替代盲目上向量库。
- **目标读者**：具备编程能力的工程师。
- **读完能做到什么（可验收）**：能在纯文件系统检索、混合检索（BM25 + 向量 + 重排）与知识图谱三种长期记忆方案之间基于数据规模与查询模式做工程取舍；能实现跨会话的记忆写入、抽取、巩固、冲突消解与时效遗忘管线；能用离线评测指标量化记忆系统的召回率、准确率与陈旧误导率。
- **核心问题清单**：
  1. 文件系统索引、混合检索（切分 + BM25 + 向量 + Rerank）与知识图谱各自在什么数据规模和查询类型下胜出？复杂度账单怎么算？
  2. 异步写入与巩固管线怎么设计：何时触发记忆抽取、如何去重合并、如何避免把一次性噪音写进长期记忆？
  3. 冲突消解与遗忘机制如何工程化（时间戳权重、置信度、覆盖策略、用户显式修正优先级与 GDPR/隐私删除链路）？
  4. 如何评测长期记忆不是「装了反而拉低任务通过率」？（检索召回/精确率与端到端任务收益双指标）
- **练习设计**：【核心实验 50–60 分钟｜延伸 1.5 小时｜`ch20-start`｜本地轻量检索 + Mock】为 `mini-agent` 装配可插拔长期记忆接口，分别实现「结构化文件检索」与「本地 BM25+向量混合检索」两套后端，在一组带冲突更新与过期信息的 20 条评测用例上跑出对照数据。
- **依据来源**：
  - Sumers et al.《Cognitive Architectures for Language Agents (CoALA)》（Princeton University，TMLR 2024，检索关键词：CoALA long-term memory retrieval update，【待核实刊期】）
  - Packer et al.《MemGPT: Towards LLMs as Operating Systems》（UC Berkeley，2023，检索关键词：MemGPT virtual context management memory hierarchy，【待核实发表会议】）
  - 业内长期记忆评测基准与检索工程实践（如 Hybrid Search + Reranking 经典工程资料与开源记忆基准，检索关键词：hybrid search BM25 vector rerank long-term agent memory benchmark，【待核实具体首选基准论文】）
- **与上下章衔接**：承接第 19 章的会话内状态与持久化，补齐跨会话的长期记忆与检索能力；至此单个 `mini-agent` 已五脏俱全，下一章进入多 Agent 编排与跨系统协作。

---

### 第 21 章 多 Agent 编排与跨系统协议

- **相对 v1 改动**：升级原第 21 章，补入跨系统/跨组织协作协议（A2A）与交接契约，并把「何时多 Agent 更差」锚定在正反两派一线工程实证上。
- **目标读者**：具备编程能力的工程师。
- **读完能做到什么（可验收）**：能根据任务依赖结构实现主管-worker、流水线、路由与审查型编排；能设计显式交接契约与共享状态边界，防止上下文折损、并发死锁与 token 爆炸；能理解 A2A 与 MCP 的互补分工；能剖析主流开源编排框架的底层机制差异，并用对照实验判断是否该坚持单 Agent。
- **核心问题清单**：
  1. 主管（Orchestrator-Worker）、流水线、动态路由与审查/辩论四种编排模式各自怎么写，适合什么任务结构？
  2. 共享状态（黑板/共享文件）与显式消息交接包（Typed Handoff）如何选，怎样避免信息在转述中层层失真？
  3. 跨系统与跨组织 Agent 互操作怎么做？A2A（Agent-to-Agent）协议与 MCP 各自解决哪一层的问题？
  4. 多 Agent 生产最致命的三坑——并发竞争、循环死锁与成本雪崩——怎样用拓扑约束、全局预算令牌和超时机制兜住？
  5. 主流开源编排框架底层抽象对比（图状态机 vs 角色对话 vs 轻量交接，具体版本索引至附录 C）；什么时候多 Agent 反而更差——对照公开工程证据怎么决策？
- **练习设计**：【核心实验 50–60 分钟｜延伸 1.5 小时｜`ch21-start`｜Mock 零费用 + 可选实测】在 `mini-agent` 上实现「主控拆解 → 并行子 worker 执行 → 独立校验汇总」编排器（含全局预算上限与超时取消），与第 17 章单 Agent 基线在同一批任务上对比耗时、token 消耗与通过率。
- **依据来源**：
  - Anthropic Engineering《How we built our multi-agent research system》（检索关键词：Anthropic multi-agent research system orchestrator worker token usage parallel）
  - Cognition AI《Don't Build Multi-Agents》（Cognition 工程博客，检索关键词：Cognition Don't Build Multi-Agents shared context failure modes，【待核实确切发布日期】）
  - Google《Agent2Agent (A2A) Protocol》规范（Google / Linux Foundation A2A 项目，检索关键词：Agent2Agent A2A protocol Agent Card task lifecycle MCP complement，【待核实最新规范版本与治理归属】）
  - OpenAI《A Practical Guide to Building Agents》（检索关键词：OpenAI Practical Guide multi-agent manager handoff patterns）
- **与上下章衔接**：承接第 20 章完备的单 Agent 能力，扩展到多体协同与跨系统协作；系统复杂度上台阶后，光靠肉眼抽查已无法判断改动是变好还是变差，下一章搭建评测基础设施。

---

### 第 22 章 评测基础设施与脚手架演化

- **相对 v1 改动**：升级原第 22 章，确立与姊妹篇 `ai-eval-docs` 的硬分工，新增「模型升级后的再基线与安全拆除过时脚手架（删代码原则）」。
- **目标读者**：具备编程能力的工程师。
- **读完能做到什么（可验收）**：能搭建覆盖结果评测与轨迹评测的自动化流水线并接入 CI 回归门禁；能分层组合确定性代码断言、LLM 评分器与人工复核；能将线上失败轨迹沉淀为回归测试集（Failure-to-Test）；能用 A/B 对照与再基线机制判断哪些历史脚手架在新模型下已应拆除。
- **核心问题清单**：
  1. 本章与姊妹篇 `ai-eval-docs` 如何分工？（方法论与统计校准见姊妹篇；本章聚焦评测系统如何嵌进代码仓库、CI 与线上闭环）
  2. 结果评测与轨迹评测（工具调用正确性、步数、安全违规）如何工程化建模与自动化采集？
  3. 确定性校验、代码断言、LLM-as-Judge 与人工抽检如何分层编排，才能既快、又稳、又不烧钱？
  4. 怎样建立「线上失败轨迹 → 脱敏清洗 → 归入版本化评测集 → CI 门禁回归」的数据飞轮？
  5. 新一代基础模型发布后，怎样跑 Harness A/B 与再基线，果断删掉已经变成负优化的复杂提示和脚手架代码？
- **练习设计**：【核心实验 45–60 分钟｜延伸 1 小时｜`ch22-start`｜Mock 零费用】为 `mini-agent` 搭建自动化评测 runner（支持版本化用例集、确定性+规则评分、轨迹指标统计与回归 Diff 报告），配置本地/CI 门禁，并模拟一次「改动提示/删减冗余步骤」的 A/B 对比实验。
- **依据来源**：
  - Jimenez et al.《SWE-bench: Can Language Models Resolve Real-World GitHub Issues?》（Princeton NLP，ICLR 2024，检索关键词：SWE-bench execution-based agent evaluation）
  - Yao et al.《τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains》（Sierra Research，2024，检索关键词：tau-bench pass^k agent reliability evaluation，【待核实发表会议】）
  - Anthropic 关于 Agent 评测工程与持续迭代的官方工程文档与博客（Anthropic，检索关键词：Anthropic evaluating AI agents trajectory evals CI regression，【待核实确切篇名与日期】）
  - 姊妹篇 `ai-eval-docs`（方法论细节交叉索引，【由 Sure 补齐确切章名映射】）
- **与上下章衔接**：承接第 21 章的架构复杂度，用客观数据锁住质量底线；跑得准之后，上线真刀真枪服务用户还需要扛住高并发、故障、攻击与账单失控，下一章进入生产工程。

---

### 第 23 章 生产可靠性、纵深安全与成本工程

- **相对 v1 改动**：升级原第 23 章，明确纳入 OpenTelemetry GenAI 可观测性规范、确定性回放调试与单位任务经济学（Unit Economics）。
- **目标读者**：具备编程能力的工程师、系统架构师与 SRE。
- **读完能做到什么（可验收）**：能为带外部副作用的 Agent 动作实现幂等键、退避重试、异步队列与优雅降级；能接入结构化轨迹追踪、离线回放调试器与核心 SLO 告警；能工程化落地密钥托管、审计日志与一键熔断关停（Kill Switch）；能设计多模型动态路由与成本观测面板，核算并优化单位任务成本。
- **核心问题清单**：
  1. Agent 调外部 API 发送邮件、扣款或改库时，如何用幂等键、事务补偿、异步任务队列与退避重试避免重复副作用？
  2. 可观测性怎么建：如何按 OpenTelemetry GenAI 语义约定采集完整 Span/轨迹日志，支持线上故障一键本地回放复现，并设计有效告警而非噪音？
  3. 生产级安全与治理工程：运行时密钥隔离、细粒度策略引擎、不可篡改审计日志与异常自动熔断/人工一键关停（Kill Switch）怎么写？
  4. 单位任务经济学（Unit Economics）怎么做：模型动态路由（简单步走小模型、关键步走强模型）、缓存命中率监控与单用户/单租户配额限流？
- **练习设计**：【核心实验 50–60 分钟｜延伸 1.5 小时｜`ch23-start`｜Mock 零费用】为 `mini-agent` 加上结构化轨迹追踪器（含本地故障回放脚本）、写操作幂等保护、按费用/异常率触发的自动熔断器，以及一套简单的双档模型路由器，跑通故障注入与熔断验收测试。
- **依据来源**：
  - Martin Kleppmann《Designing Data-Intensive Applications》（O'Reilly，检索关键词：Designing Data-Intensive Applications idempotency retries distributed state）
  - Google《Site Reliability Engineering (SRE)》（O'Reilly / Google，检索关键词：Google SRE observability SLO error budget circuit breaker）
  - OpenTelemetry《GenAI Semantic Conventions》（CNCF / OpenTelemetry，检索关键词：OpenTelemetry GenAI semantic conventions agent tracing spans，【待核实最新规范成熟度与版本】）
  - Anthropic《Claude Code sandboxing》（Anthropic Engineering，检索关键词：Anthropic sandboxing defense in depth auditability）
- **与上下章衔接**：至此，`mini-agent` 已完成从最小循环到生产级可靠、可观测、可评测系统的完整淬炼；最后一章抬头看前沿演化边界，并完成全书最终生产交付验收。

---

### 第 24 章 前沿架构、自演化与生产级交付

- **相对 v1 改动**：重构原第 24 章——将 GUI/Computer Use 迁至第 18 章卸载压力；补入实时语音/多模态流式架构与 Agent 支付授权边界；明确排除具身机器人边界；将「毕业作品」顺滑对接第 17–23 章累积成型的 `mini-agent`，聚焦终验整合与评测报告输出。
- **目标读者**：具备编程能力的工程师与技术决策者。
- **读完能做到什么（可验收）**：能理性评估自改进 Harness、Skill 自动演化与 Agent 后训练（SFT/RL）的投入产出边界与落地前提；能理解实时语音/多模态流式 Agent 与异步文本 Agent 的架构差异；能识别 Agent 自主支付/采购场景的核心授权与限额架构要求；能把第 17–23 章构建的 `mini-agent` 整合打包，交付一份带安全审查、成本账本与评测报告的生产级系统。
- **核心问题清单**：
  1. **自演化与受控治理**：自改进 Harness 与 Skill 自动生成怎么结合第 22 章评测门禁做到「自动提议、门禁把关、拒绝无监控自修改」？
  2. **数据飞轮与后训练边界**：何时说明 Prompt 与 Harness 已经触顶？如何把生产轨迹与评分器沉淀为合成数据，决定是否投入 SFT 或工具使用强化学习（RL）？
  3. **实时语音与多模态流式架构**：从异步文本循环走向实时音视频交互，架构在延迟预算、打断（Barge-in）、轮次切换与流式状态同步上有哪些本质变化？
  4. **Agent 经济与支付授权前沿**：当 Agent 需要花钱调用付费服务或执行采购，预算托管、消费限额、二次确认与可撤销委托凭证的架构原则是什么？（以及为什么具身机器人超出本书数字软件工程边界）
  5. **高阶毕业整合**：如何把 `mini-agent` 的全部模块统一验收，输出一份可向团队评审交付的《生产就绪与评测报告》？
- **练习设计**：【高阶篇毕业交付｜2–3 小时（基于第 17–23 章已建仓库收口）｜支持 Mock 全量验收 + 可选低成本实测】整合 `mini-agent` 全部模块（运行时 + 沙箱 MCP + 压缩/Skill/续跑 + 记忆 + 多 Agent 编排 + 评测门禁 + 追踪熔断），运行完整回归与对抗测试套件，生成一份含通过率、P95 延迟、单位任务成本与安全审计结果的《生产就绪报告》。
- **依据来源**：
  - DeepSeek-AI《DeepSeek-R1: Incentivizing Reasoning Capability in LLMs via Reinforcement Learning》（DeepSeek-AI，2025-01，检索关键词：DeepSeek-R1 reinforcement learning reasoning post-training，【待核实细节】）
  - 业内实时语音与多模态流式接口架构文档（OpenAI / Google 官方文档，检索关键词：Realtime voice API barge-in turn-taking streaming agent architecture，【待核实当前准确产品命名】）
  - 业内代理支付授权与商业化工具早期规范（如 Stripe Agent Toolkit 文档及支付组织代理商业草案，检索关键词：agentic commerce spend caps delegated payment authorization Stripe Agent Toolkit，【待核实最新规范状态】）
  - Anthropic Engineering《Building Effective Agents》(2024-12) 与《Effective Context Engineering for AI Agents》(2025-09)（作为演化回望锚点）
- **与上下章衔接**：为第三部分及全书正文画上句点，引导读者进入附录速查与姊妹篇 `ai-eval-docs` 深化评测科学。

---

### 部尾：高阶篇毕业验收清单（生产就绪检查表）

- [ ] **运行时可控**：核心循环具备显式状态机、流式取消、错误分类恢复与步数/预算硬护栏；
- [ ] **执行安全**：工具 Schema 经过模型友好优化，外部接入有委托鉴权与沙箱隔离，覆盖注入对抗测试；
- [ ] **状态与记忆**：具备上下文压缩、缓存友好结构、Skill 渐进加载、断点续跑，以及经对比评测验证的跨会话记忆；
- [ ] **编排理智**：多 Agent 编排有明确交接契约、防死锁与预算限额，且经基线对比证明优于单 Agent；
- [ ] **评测驱动**：具备结果+轨迹自动化评测与 CI 门禁，支持模型升级后再基线与安全删代码；
- [ ] **生产运营**：写操作幂等、轨迹可追踪与本地回放、异常自动熔断与一键关停、单位任务成本透明可核算，并已产出完整《生产就绪报告》。

---

## 七、附录设计（5 个附录）

1. **附录 A：术语表**
   - 收录全书核心术语的中英文对照、常见别称、精准定义；凡在基础篇出现过的概念额外配「一句话大白话解释」；同时注明全书统一译法（如上下文窗口、提示注入、脚手架/Harness 等）。
2. **附录 B：可复用模板与检查清单集**
   - 按三层分组，全部设计为可直接复制粘贴的实用卡片：
     - 基础层：五要素委托卡、脱敏自查表、60 秒交付总检清单、练习即用示例素材包；
     - 进阶层：代码/工作流/Agent 决策树、模型选型与成本估算卡、MCP 审查清单、Skill 规范模板、委派简报模板、数据合规与致命三要素自检表；
     - 高阶层：生产就绪评测报告模板、架构评审清单。
3. **附录 C：工具、模型与框架快照地图（冷热分离区）**
   - 集中存放全书所有高时效性内容：主流消费级产品能力矩阵、模型档位与相对成本快照、主流开源编排与运行时框架机制对比表；**顶部显式标注核实日期与建议复核周期（每季度）**，避免正文过时。
4. **附录 D：参考来源库与核实状态台账**
   - 全书引用总账：按章与全局索引，列明「编号、标题、机构/作者、一手/二手级别、检索关键词、核实状态（已核实/待核实）、核实日期、URL（由 Sure 统一核实后回填）」。
5. **附录 E：跨层跃迁前置技能速查卡（新增）**
   - **E.1 基础 → 进阶（15 分钟入门）**：看懂 Markdown、3 条最常用终端命令、认识 JSON 键值对、理解环境变量与 API Key 安全保存；
   - **E.2 进阶 → 高阶（30 分钟准备）**：异步 HTTP 与 JSON Schema 速查、环境变量与依赖锁定（`uv`）、`mini-agent` 仓库拉取与离线 Mock 模式跑通指南。
