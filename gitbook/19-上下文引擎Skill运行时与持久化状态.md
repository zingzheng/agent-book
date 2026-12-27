# 第 19 章 上下文引擎、Skill 运行时与持久化状态

## 本章要解决的问题

第 18 章完成了工具协议、执行沙箱与 GUI/浏览器环境之后，Agent 终于具备了读写代码库、执行测试与操作网页的真实行动力。然而，只要任务跨过十几轮工具调用、耗时拉长到几十分钟，短对话中不易暴露的工程瓶颈就会集中显现。

看一个典型的长程任务故障场景（合成示例）：某研发团队用自研 Agent 执行跨模块重构与回归验证，任务持续约 40 分钟、调用 30-50 次工具。投入真实仓库后，系统连续出现 4 类故障：

1. **上下文撑爆与约束退化**：测试失败吐出 18000 字符的堆栈日志，浏览器快照又塞进整棵 DOM 树。上下文体积逼近窗口上限后，模型对系统提示中「严禁修改数据库迁移脚本」的遵循率明显下降，并反复生成已经失败过的相同命令。
2. **缓存失效引发延迟陡增**：系统提示顶部拼入了精确到秒的时间戳，每轮循环还会按活跃度重排工具定义。结果请求前缀每轮变化，前缀缓存频繁失效，长上下文被反复全量预填充。
3. **Skill 全量灌入导致规则冲突**：团队给 Agent 挂载了 24 个专项 Skill（涵盖发版、SQL 审计、前端样式、文档校对等），启动时全部拼进系统提示。不仅挤占了大量窗口预算，还让无关 Skill 的输出规范互相干扰。
4. **进程中断后状态丢失或重复产生副作用**：跑到第 28 步、已经创建分支并向工单系统写入记录时，容器因内存超限重启。由于缺少检查点与幂等控制，重跑要么从第 0 步推倒重来，要么把外部写操作再执行一遍，留下重复工单与脏数据。

这 4 类问题指向同一个工程核心：长程 Agent 不能只靠一个不断 `append` 的对话循环，而必须配备可控的上下文引擎、按需加载的 Skill 运行时，以及抗崩溃的持久化状态层。

**读完本章，你能做到：**

1. 设计并实现分层编排的上下文组装管线，完成 Token 预算裁剪、工具输出落盘引用、结构化摘要压缩，以及对提示缓存友好的只追加（Append-only）消息布局。
2. 在 `mini-agent` 中实现三阶段渐进披露（Progressive Disclosure）的 Skill 运行时加载器，在控制上下文体积的同时落地路径沙箱与权限交集隔离。
3. 基于 SQLite WAL 与两阶段副作用账本实现检查点机制，通过离线自动化测试验证「中途强制杀进程 → 重启续跑且无重复副作用」。

---

## 19.1 上下文组装管线：分层编排与 Token 预算裁剪

许多原型把上下文当成「只增不减的消息数组」，每次工具返回都直接 `append`，直到接口报超限再切掉最早一半记录。这种做法在长程任务中极易失控。

上下文并非无限草稿纸，而是**有限的注意力预算（Finite Attention Budget）**[S06]。随着输入 Token 增长，即便未触及模型最大窗口上限，模型对中段细节的召回精度和对早期约束的遵循度也会逐步下滑，即**上下文腐化（Context Rot）**[S06]。因此，上下文引擎的目标不是塞满窗口，而是用尽可能少的高信噪比 Token 承载当前决策所需的全部关键状态 [S06]。

### 5 层上下文编排模型

工程实现的第一条原则，是将**持久化事件日志（Log of Record）**与**单次推理视图（Model Context Projection）**分离。事件日志完整记录所有原始消息与工具返回，用于审计和恢复；组装管线则负责在每轮推理前，按预算和缓存规则把日志投影为发往模型的消息序列。

按稳定性与优先级，推理视图建议划分为 5 个层级：

| 层级 | 内容组成 | 变化频率 | 裁剪优先级 | 工程要点 |
| :--- | :--- | :--- | :--- | :--- |
| 第 0 层：系统不变量 | 角色边界、安全硬约束、基础规范 | 会话内不变 | 永不裁剪 | 禁止嵌入时间戳或动态计数 |
| 第 1 层：能力与索引 | 工具 Schema、Skill 元数据目录 | 会话内稳定 | 永不重排 | 按固定字典序序列化，保护缓存 |
| 第 2 层：任务状态快照 | 压缩纪元摘要、进度清单、关键指针 | 越水位更新 | 极低 | 保留文件路径、错误码、里程碑 |
| 第 3 层：近期历史轨迹 | 当前纪元内的推理与工具交互轮次 | 每轮追加 | 优先减负 | 先清旧载荷，严禁拆散调用对 |
| 第 4 层：即时观察尾段 | 当前输入、最新工具返回、瞬时运行态 | 每轮刷新 | 当前步必留 | 时间、步号等易变信息只放这里 |

### Token 预算水位与裁剪不变量

上下文预算器（`ContextBudget`）建议维护 3 条边界：

- **硬上限（`usable_input_tokens`）**：窗口上限减去预留输出空间（`reserved_output_tokens`）与分词估算冗余（经验上可预留 5%-10%），任何请求不得突破。
- **软压缩水位（`soft_watermark`）**：经验上可设在有效预算的 70%-80%。触及软水位时触发工具清理或纪元摘要，避免上下文长期贴近硬上限运行，减缓上下文腐化 [S06]。
- **单条内联上限（`max_inline_chars`）**：限制单次工具返回直接内联的体积，防止一次异常输出瞬间吃光预算。

裁剪历史时必须守住 3 条硬不变量：

1. **调用对原子性**：`assistant` 发出的 `tool_calls` 与对应 `tool` 返回必须成组保留或移除，避免孤立的 `tool_result` 引发协议校验失败。
2. **静态层免疫**：第 0 层系统约束与第 1 层能力定义绝不参与窗口裁剪。
3. **最新观察保底**：单条最新输出超限时，应在入队阶段截断并外部化，而非整轮丢弃。

下面是 `mini-agent` 中上下文预算器与分层组装管线的核心片段（模块：`mini_agent/context/assembler.py`）：

```python
from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class ContextBudget:
    max_context_tokens: int
    reserved_output_tokens: int = 4096
    compaction_ratio: float = 0.78

    @property
    def usable_input_tokens(self) -> int:
        return self.max_context_tokens - self.reserved_output_tokens

    @property
    def soft_watermark(self) -> int:
        return int(self.usable_input_tokens * self.compaction_ratio)


def group_atomic_turns(messages: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """将 assistant(tool_calls) 与紧随其后的 tool 消息捆绑为原子组。"""
    groups: list[list[dict[str, Any]]] = []
    for msg in messages:
        if msg["role"] == "tool" and groups:
            groups[-1].append(msg)
        else:
            groups.append([msg])
    return groups


class ContextAssembler:
    def __init__(self, budget: ContextBudget, counter: Callable[[list[dict[str, Any]]], int]) -> None:
        self.budget = budget
        self.counter = counter

    def build_messages(
        self,
        system_prefix: str,
        skill_index: str,
        epoch_summary: str | None,
        epoch_messages: list[dict[str, Any]],
        ephemeral_tail: str | None = None,
    ) -> tuple[list[dict[str, Any]], bool]:
        base = [{"role": "system", "content": f"{system_prefix}\n\n{skill_index}".strip()}]
        if epoch_summary:
            base.append({"role": "user", "content": f"<state_snapshot>\n{epoch_summary}\n</state_snapshot>"})
        tail = [{"role": "user", "content": f"<runtime_delta>\n{ephemeral_tail}\n</runtime_delta>"}] if ephemeral_tail else []

        kept: list[list[dict[str, Any]]] = []
        remaining = self.budget.usable_input_tokens - self.counter(base + tail)
        for turn in reversed(group_atomic_turns(epoch_messages)):
            cost = self.counter(turn)
            if cost <= remaining or not kept:
                kept.append(turn)
                remaining -= cost
            else:
                break

        assembled = base + [m for t in reversed(kept) for m in t] + tail
        return assembled, self.counter(assembled) >= self.budget.soft_watermark
```

当 `not kept` 时强制保留最新一轮，再配合下一节的外部化截断控制其体量，可以避免极端大输出把当前观察完全挤出上下文。

---

## 19.2 压缩、截断与外部化引用：可逆优先的减负策略

面对庞大的工具输出与不断拉长的历史，工程上有 3 种常用减负手段，核心权衡在于**信息是否可逆**：

| 策略 | 触发时机 | 保真度 | 代价与风险 |
| :--- | :--- | :--- | :--- |
| 工具输出清理与截断 | 历史旧工具载荷清理、超长输出生成预览 | 中（丢弃中段或旧体） | 过度截断可能丢失关键错误行 |
| 外部化引用（落盘留指针） | 单次输出超过内联阈值（日志、DOM、导出表） | **高（完全可逆）** | 需配套按行检索工具，增加按需读取往返 |
| 结构化摘要压缩 | 清理与外部化后仍超过软压缩水位 | 低至中（有损蒸馏） | 自由文本摘要易抹除路径、错误码与哈希 |

设计优先级应当坚持**先可逆、后有损**：能靠落盘指针移出上下文，就不急着有损压缩；能先清理早期已消费的工具载荷，就不急着重写整段对话 [S06]。

### 1. 头尾截断与历史工具结果清理

测试日志和命令行输出通常呈「两头关键、中段冗余」分布：头部是命令参数与失败摘要，尾部是最终断言和退出码，中段则是重复堆栈。因此预览截断应保留头尾并标出省略行数，而非简单截取前 N 个字符。

对于已经过去多轮的历史工具返回，模型往往已基于该输出完成了代码修改或下一步判断。**工具结果清理（Tool Result Clearing）**是一种风险较低的减负方式 [S06]：在进入新压缩纪元时，把历史旧工具的大段原文替换为极短占位标记（保留工具名、关键参数与磁盘产物路径），即可释放可观的 Token 空间。

### 2. 外部化引用：用文件系统承接大载荷

面对超长日志、DOM 树或大段 Diff，更稳妥的做法是在工具返回入队前直接落盘外部化：

1. 将完整原始文本原子写入当前任务产物目录（如 `.mini_agent/artifacts/<run_id>/<tool_call_id>.txt`）。
2. 在上下文中仅插入一段结构化指针，包含文件路径、总字节数、总行数、头尾预览以及按行读取提示（例如引导调用 `read_file_range`）。

这种「轻量指针 + 按需读取」是即时上下文加载（Just-in-time Context Loading）的直接落地 [S06]：上下文只保留高密度索引，原文安全留在磁盘上，需要核查某行堆栈时随时精确回读，避免不可逆丢失。需要注意，这里的产物指针服务于**单次会话内的确定性检视**；跨会话的语义检索与长期知识积累属于第 20 章的范畴。

下面是 `mini-agent` 中工具输出外部化模块的核心代码（模块：`mini_agent/context/offload.py`）：

```python
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class OffloadResult:
    inline_text: str
    artifact_path: str | None


class ArtifactOffloader:
    def __init__(self, root: Path, max_inline_chars: int = 3000, preview_chars: int = 600) -> None:
        self.root = root
        self.max_inline_chars = max_inline_chars
        self.preview_chars = preview_chars

    def process_output(self, run_id: str, tool_call_id: str, raw_text: str) -> OffloadResult:
        if len(raw_text) <= self.max_inline_chars:
            return OffloadResult(inline_text=raw_text, artifact_path=None)

        raw_bytes = raw_text.encode("utf-8")
        run_dir = self.root / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(raw_bytes).hexdigest()[:12]
        final_path = run_dir / f"{tool_call_id}_{digest}.txt"

        tmp_path = final_path.with_suffix(".tmp")
        with open(tmp_path, "wb") as f:
            f.write(raw_bytes)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, final_path)

        lines = raw_text.count("\n") + 1
        pointer = (
            f"[OUTPUT OFFLOADED] path={final_path} bytes={len(raw_bytes)} lines={lines}\n"
            f"提示：使用 read_file_range(path, start_line, end_line) 按需查看。\n"
            f"--- HEAD ---\n{raw_text[:self.preview_chars]}\n"
            f"--- TAIL ---\n{raw_text[-self.preview_chars:]}"
        )
        return OffloadResult(inline_text=pointer, artifact_path=str(final_path))
```

### 3. 结构化摘要压缩与持久化笔记

当长任务运行几十轮后，累计的消息与指针文本最终仍会触达软压缩水位，此时需要执行**摘要压缩（Compaction）**[S06]。

切忌生成自由散文式总结，因为自由文本最容易丢失精确的文件路径、符号名、错误码和产物指针。工程上建议强制使用固定字段模板，并与外部**结构化笔记（Structured Note-taking）**[S06]（例如任务目录中的 `PROGRESS.md` 或状态 JSON）协同：

- **任务目标与硬约束**：原始需求及禁止修改的边界。
- **已完成里程碑**：具体修改文件、已通过的验证命令。
- **已排除方案与排错结论**：明确记录失败尝试及原因，防止压缩后重复踩坑。
- **当前阻塞点与产物指针**：保留最新失败摘要及对应磁盘产物路径。
- **尾部原文直通**：压缩时保留最近 2-4 个完整原子轮次不参与蒸馏，确保动作衔接不断档。

每次压缩前，原始历史已固化在事件日志中；压缩产出的新摘要作为新**压缩纪元（Compaction Epoch）**写入检查点，既瘦身了模型视图，又保留了完整审计线索。

---

## 19.3 面向提示缓存的只追加上下文架构

长程 Agent 的典型负载特征是「输入上下文极大、单步输出很短」，每轮推理的输入 Token 通常远高于输出 Token。在这种形态下，**前缀缓存（KV-Cache / Prompt Caching）的命中表现直接影响端到端延迟与推理开销**。

### 为什么前缀缓存极易被意外击穿

前缀缓存依赖从第 0 个 Token 开始的**严格最长公共前缀匹配**：只要连续前缀与已缓存条目逐 Token 一致，推理服务便可复用已算好的键值状态，跳过大量预填充计算；反之，**靠前位置哪怕改动 1 个字符，其后的所有缓存都会立即失效**。不同服务商的最小前缀长度、缓存存活时间（TTL）与计费规则会随版本调整，以附录 C 快照为准，但「前缀必须逐 Token 稳定」是底层机制决定的稳定规律。

工程中最常见的 4 类缓存杀手包括：

1. **在系统提示中嵌入动态时间戳或步数**：例如在顶部写入精确到秒的当前时间，导致第 0 层每轮漂移，整条提示无法复用缓存。
2. **工具 Schema 或 JSON 键非确定性排序**：由无序集合或动态注册表拼装工具定义时，键顺序或数组顺序偶发变动，直接击穿第 1 层前缀。
3. **每轮原地修改历史消息**：为了省几百个 Token 而逐轮改写旧消息或从中段删除内容，反而让后续几万 Token 的前缀缓存每轮重算。
4. **会话中途增删工具定义**：动态向请求顶部的 `tools` 数组增删工具，会直接令位于最前端的工具 Schema 缓存失效。

### 只追加布局与离散纪元切换

构建缓存友好的上下文引擎，核心是坚持**「冻结前缀 + 尾部只追加 + 离散纪元切换」** 4 条纪律：

1. **稳定前缀规范化**：会话启动时一次性锁定系统提示、工具 Schema 与 Skill 元数据索引；序列化统一启用 `sort_keys=True` 并按名称字典序排列工具。
2. **易变状态一律后置**：当前时间、剩余预算、活跃 Skill 提示等动态字段绝不写入系统提示，而是统一放在请求末尾的 `<runtime_delta>` 块中，使前面绝大部分历史前缀保持不变。
3. **入队即定型，历史不回改**：大输出的外部化截断在首次写入事件日志时一次性完成，写入当前纪元后不再逐轮微调。
4. **离散水位触发纪元切换**：未越过软压缩水位前只做尾部追加，让连续多轮请求稳定命中前序缓存；跨越软水位时再集中执行一次清理与结构化压缩，切换到新纪元基座。

下面是 `mini-agent` 用于保证前缀确定性与检测缓存漂移的辅助模块（模块：`mini_agent/context/cache_layout.py`）：

```python
import hashlib
import json
from typing import Any


def canonicalize_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按工具名确定性排序，消除无序注册引起的缓存前缀漂移。"""
    return sorted(tools, key=lambda t: t.get("name", ""))


def compute_prefix_fingerprint(
    system_prompt: str,
    tools: list[dict[str, Any]],
    stable_messages: list[dict[str, Any]],
) -> str:
    """计算稳定前缀的确定性 SHA-256 指纹，用于回归测试与线上观测。"""
    payload = {
        "system": system_prompt,
        "tools": canonicalize_tools(tools),
        "messages": stable_messages,
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
```

将 `compute_prefix_fingerprint` 接入自动化测试后，只要在未发生纪元切换的连续轮次中校验「第 `k` 轮完整历史前缀哈希等于第 `k+1` 轮对应前缀切片哈希」，就能在代码合入前立刻拦截任何污染前缀的改动。

---

## 19.4 Skill 运行时实现：渐进披露加载器与边界隔离

在前面章节中，我们已经明确 Skill 用于封装可复用的团队流程、检查清单与辅助资源。落到高阶自研运行时，工程难题随之出现：**挂载几十个 Skill 时，如何既省上下文、又不破坏前缀缓存，还能防住跨 Skill 串味与越权？**

如果在启动时将所有 `SKILL.md` 正文全量拼入系统提示，一方面会用大量无关细则挤占注意力预算、诱发上下文腐化 [S06]，另一方面会让不同 Skill 的输出格式和约束条件互相冲突。

### 三阶段渐进披露加载模型

与工具输出外部化一脉相承，Skill 运行时应采用**三阶段渐进披露（Progressive Disclosure）**架构：

1. **阶段 1：启动期元数据索引注入**
   启动时扫描 `skills/` 目录，**只读取每个 `SKILL.md` 顶部的极简 Frontmatter**（`name`、`description`、`allowed_tools`），不读取正文与附属文件。按 `name` 字典序渲染成紧凑目录放入第 1 层稳定前缀。假设每个 Skill 索引仅占 30-50 个 Token，挂载 30 个 Skill 也只消耗约 1000-1500 个 Token，且确定性排序不破坏提示缓存。
2. **阶段 2：命中期按需加载正文**
   向模型暴露固定的内置元工具 `load_skill(name)`，而不在会话中途修改系统提示或增删整组工具 Schema。当任务需要某项专长时，调用 `load_skill("code-review")`，运行时才懒加载对应正文，用定界标签包裹后**作为普通工具结果追加到上下文尾部**。这样既按需付费，又保持前序前缀缓存完好无损。
3. **阶段 3：附属资源按需读取**
   Skill 目录下的参考文档、脚本或模板不随阶段 2 一并装入，而是通过受控工具 `read_skill_resource(name, rel_path)` 按需读取。

### 加载边界与权限隔离

Skill 可能由不同成员甚至外部仓库提供，运行时绝不能默认其完全可信，必须落实 4 条隔离边界：

- **路径沙箱校验**：`read_skill_resource` 对目标路径执行 `resolve()` 并校验 `is_relative_to(skill_root)`，阻断 `../` 路径穿越与目录外符号链接读取。
- **权限交集收窄**：若 Skill 声明了 `allowed_tools`，运行时将其与当前会话白名单取**交集**。Skill 只允许收窄权限边界，绝不允许申领超出宿主沙箱许可的高危工具。
- **指令层级定界**：正文用 `<skill_instructions name="...">...</skill_instructions>` 明确包裹，并在第 0 层系统不变量中声明：任何 Skill 正文与系统安全红线冲突时，一律以系统红线为准。
- **活跃上限与显式卸载**：限制同时活跃的 Skill 数量（例如上限 2-3 个），并在子任务切换时调用 `deactivate_skill`，防止只读审计 Skill 的约束残留并干扰后续代码修复步骤。

下面是 `mini-agent` 中渐进披露 Skill 加载器的核心片段（模块：`mini_agent/skills/loader.py`，省略底层 YAML 解析细节）：

```python
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SkillMeta:
    name: str
    description: str
    root_dir: Path
    allowed_tools: frozenset[str] | None = None


class SkillRuntime:
    def __init__(self, skills_dir: Path, session_tools: set[str], max_active: int = 3) -> None:
        self.skills_dir = skills_dir.resolve()
        self.session_tools = frozenset(session_tools)
        self.max_active = max_active
        self.registry: dict[str, SkillMeta] = {}
        self.active_skills: list[str] = []

    def scan_metadata(self) -> str:
        """阶段 1：仅解析 Frontmatter，生成按名称排序的缓存友好目录。"""
        self.registry.clear()
        for skill_md in sorted(self.skills_dir.glob("*/SKILL.md")):
            meta = self._parse_frontmatter(skill_md)
            self.registry[meta.name] = meta
        rows = [f'- name: "{k}" | description: "{self.registry[k].description}"' for k in sorted(self.registry)]
        return "<available_skills>\n" + "\n".join(rows) + "\n</available_skills>"

    def load_skill(self, name: str) -> str:
        """阶段 2：按需读取正文，作为工具返回追加到消息尾部。"""
        if name not in self.registry:
            raise KeyError(f"Unknown skill: {name}")
        if name not in self.active_skills:
            if len(self.active_skills) >= self.max_active:
                raise RuntimeError(f"Active skill limit ({self.max_active}) reached.")
            self.active_skills.append(name)
        body = self._read_body(self.registry[name].root_dir / "SKILL.md")
        return f'<skill_instructions name="{name}">\n{body}\n</skill_instructions>'

    def read_skill_resource(self, name: str, rel_path: str) -> str:
        """阶段 3：受路径沙箱约束的按需资源读取。"""
        root = self.registry[name].root_dir.resolve()
        target = (root / rel_path).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            raise PermissionError(f"Path escapes skill root: {rel_path}")
        return target.read_text(encoding="utf-8")

    def effective_tools(self) -> frozenset[str]:
        """计算有效工具权限：取会话白名单与活跃 Skill 声明的交集。"""
        allowed = self.session_tools
        for name in self.active_skills:
            limit = self.registry[name].allowed_tools
            if limit is not None:
                allowed = allowed & limit
        return allowed

    def deactivate_skill(self, name: str) -> None:
        if name in self.active_skills:
            self.active_skills.remove(name)
```

实现权限收窄时有一个实用细节：当 `effective_tools()` 变窄后，**不要直接把被禁工具从发往模型的 `tools` Schema 列表中剔除**，否则会击穿第 1 层前缀缓存。推荐做法是在工具调度层拦截未授权调用并返回清晰错误，同时在末尾 `<runtime_delta>` 中告知当前活跃 Skill 与可用范围。

---

## 19.5 长程任务的检查点、幂等执行与断点续跑

管好上下文与 Skill 之后，长程任务还要面对基础设施的不稳定性：运行几十分钟甚至跨天等待审批的 Agent，随时可能遭遇宿主机重启、容器内存超限、网络超时或发布滚动驱逐。

若状态全留在内存里，崩溃不仅浪费时间和 Token，更危险的是留下半成品副作用。借鉴分布式系统的**持久化执行（Durable Execution）**与**预写日志（Write-Ahead Log，WAL）**思路，可以把易失的内存循环升级为可中断、可重放、可幂等恢复的状态机。

### 持久化介质权衡：原子文件快照 vs. SQLite WAL

| 方案 | 写入原子性保障 | 优势 | 局限与适用场景 |
| :--- | :--- | :--- | :--- |
| 原子 JSON 快照 | 写临时文件 → `fsync` → `os.replace` | 零依赖、人类可读、排查直观 | 状态变大后全量写慢；缺少细粒度索引；适合轻量单任务 CLI |
| SQLite（WAL 模式） | `PRAGMA journal_mode=WAL` + 事务 | 单文件免运维、支持步级追加与幂等键唯一约束 | 跨多机无共享盘需迁移至外部数据库或专用引擎；适合单机与服务化 Agent |

在 `mini-agent` 中，建议采用 **SQLite WAL 模式**统一保存任务检查点与副作用账本，而大段工具输出继续留在文件系统的产物目录中，数据库仅存路径指针与哈希，兼顾事务一致性与读写性能。

### 堵住双写窗口：两阶段副作用账本与确定性重放

简单的「每步做完再存盘」存在致命漏洞——**双写窗口（Dual-Write Window）**：

1. Agent 在第 12 步调用外部写工具 `create_issue`。
2. 远端系统成功创建工单并返回成功。
3. 本地进程尚未来得及把「第 12 步已完成」提交进 SQLite，就被 `SIGKILL` 强制终止。

重启后，若只看已提交检查点，系统会误判第 12 步未执行而再次调用 `create_issue`，直接制造重复工单。解决双写窗口需要组合 3 项机制：

1. **确定性幂等键**：用 `sha256(f"{run_id}:{step_index}:{tool_call_id}")` 为每次工具调用生成唯一键；只要任务 ID、步号与调用 ID 确定，重启后的键完全一致。
2. **先登记意图再执行**：调用工具前，先在事务中向 `tool_effects` 表写入 `DISPATCHING` 状态；执行完成后再更新为 `COMMITTED` 并固化返回结果（超大返回先外部化再存指针）。
3. **按状态分流恢复**：
   - 账本已是 `COMMITTED`：直接读取已固化结果返回状态机，跳过真实工具调用，实现确定性重放。
   - 账本停留在 `DISPATCHING`（命中双写窗口崩溃）：若工具只读或具备天然幂等性（如支持 `Idempotency-Key` 的外部接口），携带相同幂等键安全重试；若是非幂等外部写操作，优先调用该工具的 `reconcile(args)` 探测外部状态，无法自动核实时则挂起为 `NEEDS_RECONCILE` 交由人工确认，绝不盲目二次写入。

此外，每一步的模型输出（`assistant` 决策消息）也必须绑定 `step_index` 一并持久化。否则重启后若重新请求模型，采样的非确定性可能产生全新的 `tool_call_id` 或动作分支，导致已有副作用账本无法命中。

下面是 `mini-agent` 检查点存储与抗崩溃执行器的核心片段（模块：`mini_agent/runtime/checkpoint.py` 与 `mini_agent/runtime/runner.py`）：

```python
# mini_agent/runtime/checkpoint.py
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any


def make_idempotency_key(run_id: str, step_index: int, tool_call_id: str) -> str:
    return hashlib.sha256(f"{run_id}:{step_index}:{tool_call_id}".encode("utf-8")).hexdigest()


class SQLiteCheckpointStore:
    def __init__(self, db_path: Path) -> None:
        self.conn = sqlite3.connect(db_path)
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA synchronous=FULL;")
        with self.conn:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY, status TEXT NOT NULL,
                    next_step INTEGER NOT NULL, epoch_summary TEXT, active_skills_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tool_effects (
                    idempotency_key TEXT PRIMARY KEY, run_id TEXT NOT NULL,
                    step_index INTEGER NOT NULL, tool_name TEXT NOT NULL,
                    state TEXT NOT NULL, result_json TEXT
                );
                """
            )

    def get_effect(self, key: str) -> tuple[str, Any] | None:
        row = self.conn.execute(
            "SELECT state, result_json FROM tool_effects WHERE idempotency_key = ?", (key,)
        ).fetchone()
        return None if row is None else (row[0], json.loads(row[1]) if row[1] is not None else None)

    def mark_dispatching(self, key: str, run_id: str, step_index: int, tool_name: str) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO tool_effects VALUES (?, ?, ?, ?, 'DISPATCHING', NULL)",
                (key, run_id, step_index, tool_name),
            )

    def mark_committed(self, key: str, result: Any) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE tool_effects SET state = 'COMMITTED', result_json = ? WHERE idempotency_key = ?",
                (json.dumps(result, ensure_ascii=False), key),
            )
```

执行器通过统一的幂等网关调度每次工具调用（模块：`mini_agent/runtime/runner.py`）：

```python
from typing import Any, Callable


def execute_tool_durably(
    store: SQLiteCheckpointStore,
    run_id: str,
    step_index: int,
    tool_call: dict[str, Any],
    executor: Callable[[str, dict[str, Any], str], Any],
    is_idempotent: bool,
) -> Any:
    key = make_idempotency_key(run_id, step_index, tool_call["id"])
    existing = store.get_effect(key)

    if existing is not None:
        state, cached = existing
        if state == "COMMITTED":
            return cached
        if state == "DISPATCHING" and not is_idempotent:
            raise RuntimeError(f"Dual-write crash detected for {key}; manual reconcile required.")

    store.mark_dispatching(key, run_id, step_index, tool_call["name"])
    result = executor(tool_call["name"], tool_call["args"], key)
    store.mark_committed(key, result)
    return result
```

---

## 19.6 何时不用 Agent：把确定性长流程还给传统编排器

掌握上下文引擎、Skill 运行时与持久化检查点之后，容易出现过度设计的倾向——把原本确定可控的定时任务、发布流水线和数据同步全都塞进长程 Agent。

架构评审中遇到以下 4 类场景时，**应明确拒绝长程 Agent，改用确定性工程方案**：

| 场景特征 | 拒绝长程 Agent 的原因 | 替代方案 | 硬红线 |
| :--- | :--- | :--- | :--- |
| 分支完全可穷举的多步流水线（ETL、构建发版） | 路径本可写死，引入模型循环只会增加延迟、开销与概率波动 | CI/CD 流水线、DAG 调度器、传统持久化工作流引擎 | 禁止用动态提示替代确定性构建与发布脚本 |
| 资金清结算、扣款、权限提权等不可逆强事务 | 概率性决策叠加双写窗口风险，单次误判代价极高 | 数据库 ACID 事务、确定性状态机、人工复核审批流 | 无外部幂等键与人工闸门时，严禁授予不可逆资金写权限 |
| 亚秒级在线请求路径（高频风控、核心交易接口） | 多轮上下文组装与模型推理延迟无法满足严格 SLA | 规则引擎、专用小模型、内存缓存 | 严禁将长程推理循环嵌入核心交易同步主路径 |
| 固定 Schema 的大批量离线抽取 | 不需要多轮规划或动态 Skill 切换，持久状态机纯属冗余 | 无状态消息队列 + 单轮结构化调用 + 死信重试 | 单步无状态函数可完成时，绝不引入长程会话状态 |

核心判断很直接：**只有当下一步动作必须依据运行时观察动态决策、且分支组合难以静态穷举时，才值得承受上下文与持久化状态机的复杂度**。若长流程中仅有个别节点需要语义处理，应以传统工作流引擎做外壳，只在那个节点调用无状态模型能力。

---

## 动手练习：实现上下文压缩、Skill 渐进加载与断点续跑（预计 50-60 分钟）

本练习基于 `mini-agent` 仓库的 `ch19-start` 分支，全程使用离线 `MockLLMClient` 与 `MockSideEffectTool`，**零 API 费用、无需联网**。

### 核心实验（预计 50-60 分钟）

#### 第 1 步：检出分支并跑通基线

```bash
git checkout ch19-start
pytest tests/test_ch19_baseline.py
```

基线测试验证 Mock 模型与副作用账本桩代码正常，而上下文管线、Skill 运行时和检查点模块均为待补全接口。

#### 第 2 步：实现上下文预算、落盘外部化与缓存指纹（约 20 分钟）

1. 在 `mini_agent/context/offload.py` 补全 `ArtifactOffloader.process_output`：输出超过 3000 字符时，通过临时文件 + `fsync` + `os.replace` 原子落盘至 `.mini_agent/artifacts/<run_id>/`，返回含路径、行数与头尾预览的指针文本。
2. 在 `mini_agent/context/assembler.py` 补全 `ContextAssembler.build_messages`：成对保留 `assistant(tool_calls)` 与 `tool` 消息，触达 78% 软水位时调用 `MockCompactor` 生成新纪元快照。
3. 在 `mini_agent/context/cache_layout.py` 补全 `canonicalize_tools` 与 `compute_prefix_fingerprint`，将动态信息固定后置到 `<runtime_delta>`。

#### 第 3 步：实现三阶段 Skill 渐进加载器（约 15 分钟）

在 `mini_agent/skills/loader.py` 补全 `SkillRuntime`：

1. `scan_metadata` 仅解析 `tests/fixtures/skills/*/SKILL.md` 的 Frontmatter，不加载正文。
2. `load_skill` 按需读取目标正文并校验 `max_active` 上限。
3. `read_skill_resource` 阻断 `../secrets.txt` 等路径穿越并抛出 `PermissionError`。
4. `effective_tools` 对会话白名单与活跃 Skill 的 `allowed_tools` 取交集。

#### 第 4 步：实现 SQLite WAL 检查点与强杀续跑（约 20 分钟）

1. 在 `mini_agent/runtime/checkpoint.py` 实现 `SQLiteCheckpointStore`，开启 `WAL` 与 `synchronous=FULL`，维护 `runs` 检查点与 `tool_effects` 两阶段账本。
2. 在 `mini_agent/runtime/runner.py` 接入步级 `assistant` 消息持久化与 `execute_tool_durably`，支持按同一 `run_id` 从断点续跑。

#### 验收标准：跑什么测试算过

运行以下 3 组离线测试，全部通过即算达标：

```bash
pytest -v \
  tests/test_ch19_context.py \
  tests/test_ch19_skill_loader.py \
  tests/test_ch19_checkpoint_resume.py
```

关键断言如下：

- **`test_ch19_context.py`**：注入 20000 字符 Mock 日志后，内联文本受控且磁盘产物逐字节完整；未跨压缩水位的连续 5 轮前缀指纹完全一致；裁剪后不存在孤立 `tool` 消息。
- **`test_ch19_skill_loader.py`**：挂载 10 个测试 Skill 时，初始前缀不含任何正文关键词；`load_skill` 仅把目标正文追加到尾部；路径穿越抛出 `PermissionError`；Skill 声明无法突破会话工具白名单。
- **`test_ch19_checkpoint_resume.py`**：测试启动独立子进程执行 6 步任务，在第 3 步提交完成、第 4 步开始前发送 `SIGKILL` 强制终止，再用同一 `run_id` 重启执行器。断言最终状态为 `COMPLETED`，且 Mock 副作用工具记录每一步真实外部写入次数严格等于 `1`（零遗漏、零重复副作用）。

### 延伸选做（预计 1.5 小时）

1. **双写窗口自动核实**：在 Mock 工具中模拟「远端写入成功、本地尚未 `mark_committed` 即崩溃」，实现 `reconcile(args)` 探测函数，验证重启后能识别远端结果并安全补标 `COMMITTED`。
2. **前缀漂移定位器**：扩展 `compute_prefix_fingerprint`，在连续轮次前缀意外漂移时输出首个差异位置与层级报告，接入 CI 门禁。
3. **产物生命周期清理**：任务结束后清理残留 `.tmp` 文件，并按策略归档 `.mini_agent/artifacts/<run_id>/`。

---

## 常见误区与翻车急救

### 误区 1：提示缓存命中率暴跌，长任务耗时与费用成倍放大

- **症状**：任务超过十几轮后单步等待时间显著拉长，监控显示前缀缓存命中率持续处于低位，几乎每轮都在全量重算输入。
- **根因**：系统提示或工具 Schema 中混入了动态时间戳、递增步数或无序字典，或者每轮都在原地改写历史消息，持续击穿前缀。
- **急救**：用 `compute_prefix_fingerprint` 对比相邻两轮的请求载荷，定位最靠前的首个差异点；把所有动态字段移到末尾 `<runtime_delta>`，固定工具排序。
- **预防**：把「未压缩轮次前缀哈希稳定」写入回归测试；改用软水位离散纪元切换替代逐轮原地压缩；具体厂商缓存阈值与计费规则定期核对附录 C 快照。

### 误区 2：摘要压缩后陷入死循环，反复提交已失败的修改

- **症状**：触发一次上下文压缩后，模型重复生成之前已经验证失败的修复代码，或找不到先前定位好的报错文件路径。
- **根因**：采用自由散文式摘要，抹除了精确文件路径、行号、错误码与已排除方案；或把最近 1-2 轮原文一并压平，造成局部上下文断档。
- **急救**：从持久化事件日志调出压缩前最近 5 轮轨迹，手动补写包含「已排除方案 + 精确文件路径 + 产物指针」的结构化快照后再恢复运行。
- **预防**：坚持落盘外部化优先于有损摘要；结构化摘要模板固定要求「关键文件」「已失败尝试」「产物路径」字段，并默认保留最近 2-4 轮原文直通 [S06]。

### 误区 3：挂载多个 Skill 后规范串味，甚至越权访问无关文件

- **症状**：执行文档整理时突然套用代码提交模板，或某个外部 Skill 的说明诱导 Agent 读取工作区外的敏感配置文件。
- **根因**：启动时全量注入所有 Skill 正文造成注意力干扰与规则冲突；运行时缺少路径沙箱、活跃上限与权限交集校验。
- **急救**：立刻切回仅注入元数据索引，卸载当前会话中无关的活跃 Skill，并在调度层临时收紧为只读工具白名单排查越权路径。
- **预防**：严格执行三阶段渐进披露并限制同时活跃数量；资源读取强制校验 `is_relative_to(skill_root)`；Skill 工具权限只允许与会话策略取交集，绝不覆盖第 0 层安全红线。

### 误区 4：进程强杀续跑后重复写外部系统，或检查点文件损坏

- **症状**：容器重启续跑后外部工单出现重复记录，或恢复时抛出 `JSONDecodeError` 导致任务彻底卡死。
- **根因**：直接覆盖写状态文件，写入中途崩溃导致截断损坏；且只在工具完成后落盘，未对双写窗口与非幂等写操作做防重控制。
- **急救**：快照损坏时从事件日志重放重建一致状态；外部已发生重复写入时，按 `run_id` 检索外部记录执行去重或人工回滚，并将异常步骤置为挂起态核对。
- **预防**：文件写入统一采用临时文件 + `fsync` + 原子重命名，数据库开启 SQLite `WAL` 与 `synchronous=FULL`；每次工具调用绑定确定性 `idempotency_key` 与 `DISPATCHING` → `COMMITTED` 两阶段账本，非幂等工具崩溃恢复默认走核实或人工确认。

---

## 本章小结

把 Agent 从短对话原型推进到可稳定运行几十分钟的工程系统，关键不在于盲目追求更大窗口，而在于建立严谨的工作记忆与持久化状态治理。牢记以下 4 条核心工程判断：

1. **事件日志与推理视图分离**：原始日志负责完整审计与恢复，组装管线在有限注意力预算内投影出高信噪比上下文，并严守 `tool_call` 与 `tool_result` 成对不变量 [S06]。
2. **减负坚持可逆优先，缓存坚持尾部追加**：大输出在入队时原子落盘留指针，历史载荷先清理再结构化压缩；静态前缀确定性排序、动态信息后置，用离散纪元切换替代逐轮原地改写。
3. **Skill 运行时按需披露、最小权限隔离**：启动期只注入排序后的元数据目录，命中后通过固定工具把正文追加到尾部，资源读取受路径沙箱约束，工具权限只许收窄不许提权。
4. **假设进程随时崩溃，用幂等账本锁住副作用**：以 SQLite WAL 持久化每步决策与两阶段工具状态，封堵双写窗口；遇到路径确定或不可逆强事务红线，果断把流程交还传统编排器。

到此，我们已经管住了单次长程任务的工作记忆、Skill 运行时与断点续跑；但当本次任务结束、新会话开启后，Agent 如何跨会话积累可用经验并准确检出历史知识？下一章《长期记忆系统实现与检索评测》将系统展开实现与评测方法。

---

## 本章来源

- `[S06]` Effective context engineering for AI agents（Anthropic，2025）
