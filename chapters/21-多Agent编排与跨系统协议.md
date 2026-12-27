# 第 21 章 多 Agent 编排与跨系统协议

## 本章要解决的问题

上一章我们为单 Agent 补齐了长期记忆与检索评测，单个执行体已能跨会话保留事实并稳定调用工具。但当你试图把并行信息收集、大段证据归档、代码修改与独立合规核查全部塞进同一个执行循环时，单体的天花板很快就会显现。

来看一个典型的工程卡壳现场（合成示例）。某研发团队在内部搭建变更影响分析助手：起初只用 1 个 Agent 配 8 个代码与工单工具，运行很稳。业务扩张后，团队把文档检索、监控告警、合规规则与工单写入等 34 个工具全部塞进同一个系统提示词，要求它「先查清 5 个关联服务的影响面，再对照安全基线，最后产出变更评审单」。上线两周后问题集中爆发：工具误选率飙升；5 个服务的检索原文占满上下文窗口，前文的安全红线被挤出有效注意力区；串行跑完一次耗时 11 分钟。团队一拍脑门决定拆成多 Agent，按岗位建了需求、调研、撰写、安全审查、代码修改 5 个角色拉群自由协作。首次压测立刻失控：撰写与安全审查互相驳回 14 轮陷入死循环；上游查到的 3 条版本约束在两次转述后消失；单次请求的 token 消耗飙到单 Agent 的 18 倍，最终交出的评审单反而漏掉了核心回滚步骤。

多 Agent 编排不是把提示词拆成几个「虚拟员工」拉群聊天，本质上是分布式系统设计——核心是任务依赖图、状态一致性、并发隔离、预算流控与跨边界协议。拆得对，它用独立上下文窗口和并行执行突破单体上限；拆错了，它只是把单体错误沿着通信链路成倍放大。

读完本章，你能做到：

1. 根据任务依赖拓扑选择并实现主管-worker、流水线、动态路由与审查/辩论型编排，设计显式交接契约与共享产物边界，防住多跳信息折损。
2. 为多 Agent 系统落地 DAG 防环、全局预算账本、并发写隔离与超时取消机制，并用对照实验量化判断当前场景该拆多 Agent 还是退回单 Agent。
3. 厘清 MCP 与 A2A 在跨系统互操作中的协议分层，辨析主流开源编排框架的底层机制差异，避免被重型抽象绑架。

---

## 21.1 四种编排模式与任务依赖拓扑

设计多 Agent 时最常见的错位，是先画「公司部门图」（经理、研发、测试）再凑通信链路。正确起点恰恰相反：先画任务的**依赖拓扑**与**控制权归属**，再选匹配的编排模式。

OpenAI 在实践指南中将多 Agent 控制结构归为两类基元：**管理者模式（Manager pattern）**由中心 Agent 将其他专职 Agent 当作工具调用，控制权留在中心，适合需统一汇总或强流程管控的任务；**去中心化交接模式（Decentralized / Handoff pattern）**由当前 Agent 把会话控制权显式移交给下一个专职 Agent，适合按领域接管执行权且无需折返的场景 [S02]。在生产工程中，这两类基元进一步展开为四种高频模式：

| 编排模式 | 控制权归属 | 依赖拓扑 | 适用任务特征 | 典型失效风险 |
| --- | --- | --- | --- | --- |
| 主管-worker（Orchestrator-Worker） | 中心主管持有 | 扇出 / 汇聚（Fork-Join） | 宽广度调研、多维度并行核查、子切片低耦合 [S18] | 派发指令含糊导致重复检索；扇出过宽引爆成本 |
| 流水线（Pipeline） | 外部确定性代码持有 | 线性或分叉 DAG | 步骤固定、前后置产物 Schema 明确的批处理链路 | 上游偏差沿管道放大；单步阻塞拖垮全链 |
| 动态路由 / 交接（Router / Handoff） | 随交接动态移交 | 树状分流或有向无环跳转 | 入口请求异构、按领域分诊（如工单/故障分类）[S02] | 分类边界重叠导致反复互推（乒乓路由） |
| 审查 / 辩论（Review / Debate） | 外层循环控制器持有 | 有界反馈回路 | 生成加独立合规审计、多视角交叉核验 | 评审标准主观导致无休止驳回；缺少轮次硬上限 |

**主管-worker 模式**最适合广度探索类任务。Anthropic 在多 Agent 研究系统中采用「主控 Agent（Lead Agent）+ 并行子 Agent（Subagent）」架构：主控分析问题并拆解切片，并行派生多个子 Agent 在各自独立的上下文窗口中检索不同维度，完成后仅向主控回报压缩后的发现 [S18]。并行探索压低了墙钟延迟，隔离上下文则避免不同分支的检索噪音相互污染。但该模式成败高度依赖委派质量——如果主控只丢给子 worker 一句模糊指令，多个 worker 往往会搜同一批文档甚至各自跑偏。Anthropic 提炼出委派简报（Task Brief）的四个必填要素：明确目标（objective）、输出格式（output format）、工具与信息源指引（guidance on tools and sources）以及清晰的任务边界（clear task boundaries）[S18]。

**流水线模式**的核心原则是把确定性控制流交还给代码。步骤 A → B → C 的流转条件既然写得死，就用 Python 控制流或确定性图调度器串联，不要让 LLM 在每步重新决定「下一步找谁」。**动态路由模式**面向相反场景：请求进入时尚未确定领域归属，由轻量路由节点做一次低延迟分类，再通过显式 Handoff 把执行权交给专属提示词更短、工具集更精简的领域 Agent [S02]。

**审查与辩论模式**的工程价值在于打破单上下文的路径依赖。在同一条上下文里，已生成的草稿会牵引后续 token 的条件概率分布，使模型倾向于顺着既有疏漏自圆其说；而把「需求 + 成品 + 验收清单」送入一个看不到生成过程的独立审查上下文，往往能抓出隐藏漏洞。多角色辩论（Debate）可视为多视角并行审查的变体，适合高风险方案权衡，但成本按角色数成倍叠加。无论单审查还是多角色辩论，都必须落实两条硬约束：验收标准尽量锚定确定性工具输出（单测、Linter、Schema 校验），且由外层代码写死最大轮次（通常 2-3 轮），禁止角色自由协商。

### 在 `mini-agent` 中落地的编排骨架

在 `mini-agent` 中，第 17 章的单 Agent 循环（`mini_agent/core/loop.py`）作为可复用执行单元保持无状态，外层由薄编排模块 `mini_agent/orchestrator/patterns.py` 负责拓扑调度。下面是主管-worker 并发扇出叠加有界独立审查的核心骨架：

```python
# mini_agent/orchestrator/patterns.py
from dataclasses import dataclass
import asyncio
from typing import Callable, Awaitable

@dataclass(frozen=True)
class TaskBrief:
    """委派简报四要素：目标、输出格式、工具/源指引、任务边界"""
    worker_id: str
    objective: str
    output_schema: str
    allowed_tools: tuple[str, ...]
    boundary_note: str

async def run_orchestrator_with_review(
    plan_fn: Callable[[str], Awaitable[list[TaskBrief]]],
    worker_fn: Callable[[TaskBrief], Awaitable[dict]],
    synth_fn: Callable[[str, list[dict], str | None], Awaitable[dict]],
    review_fn: Callable[[str, dict], Awaitable[tuple[bool, str]]],
    user_query: str,
    max_concurrency: int = 4,
    max_review_rounds: int = 2,
) -> dict:
    briefs = await plan_fn(user_query)
    sem = asyncio.Semaphore(max_concurrency)

    async def bounded_worker(brief: TaskBrief) -> dict:
        async with sem:
            return await worker_fn(brief)

    worker_outputs = await asyncio.gather(*(bounded_worker(b) for b in briefs))

    feedback: str | None = None
    draft: dict = {}
    for _ in range(max_review_rounds + 1):
        draft = await synth_fn(user_query, worker_outputs, feedback)
        passed, feedback = await review_fn(user_query, draft)
        if passed:
            return {"status": "ok", "result": draft, "review_feedback": feedback}

    return {"status": "needs_human_review", "result": draft, "review_feedback": feedback}
```

这里把拓扑（规划 → 限流并行 → 有界审查）交给确定性 Python 代码锁死，LLM 只在边界清晰的槽位里执行推理；达到审查上限时返回显式的 `needs_human_review` 状态，触发人工介入出口 [S02]。

---

## 21.2 共享状态 vs 显式交接：防止上下文折损与「传话失真」

选定拓扑后，第二个核心设计是**节点间的数据传递方式**。工程上最常踩进两个极端：

- **全量历史透传**：把上游全部对话和原始工具日志整包塞给下游。经过两三跳，几万 token 的原始 HTML、堆栈与试错废话塞爆窗口，不仅费用飙升，对关键约束的遵循精度也明显下滑。
- **纯自然语言摘要传话**：上游干完活写一段散文总结交给主控，主控再转述给下游。这会触发典型的「传话游戏（Telephone Game）」失真：上游日志里明明写着「接口 v2 仅灰度可用，全量需先做表迁移」，两轮压缩后长尾约束被丢弃，变成「接口 v2 已就绪」，下游据此生成发布方案就会酿成线上故障。

稳健的解法是把「控制信息」与「大块原始载荷」拆开，采用**显式类型化交接包（Typed Handoff）+ 共享产物存储（Artifact Store）**的混合架构：

1. **显式类型化交接包（传值）**：用强类型 Schema 约束五类必填字段——任务目标、不可违背的硬约束（`hard_constraints`）、结构化结论、产物引用清单，以及强制暴露的未决风险（`open_risks`）。把 `open_risks` 设为必填字段能倒逼模型显式列出未确认前提，而不是在摘要时静默抹平；代码在交接边界执行 Schema 校验，残缺数据当场拦截。
2. **共享产物区 / 黑板（传引用）**：几千行代码补丁、完整检索文档或大表数据绝不塞回主控上下文反复抄写。Anthropic 在研究系统中采用了类似的产物直写模式：子 Agent 将大块成品直接写入外部存储或文件系统，仅把轻量引用回传给编排器与下游，绕开中心节点的抄写失真与重复计费 [S18]。

选型口诀很清晰：**小而关键的决策依据走类型化交接包，大而易失真的原始材料与成品走共享产物区。**

### 共享状态的并发写边界

一旦引入共享产物区或黑板，必须用**单写多读分区（Single-Writer, Multiple-Reader, SWMR）**防住并发覆盖：每个子 worker 仅对 `artifacts/<run_id>/<worker_id>/` 拥有写权限；写入采用「临时文件 + 原子替换」并附带 `sha256` 校验和，防止其他节点读到半截内容；汇聚阶段仅由单一主控或 Merger 节点输出最终合集。

下面是 `mini_agent/orchestrator/handoff.py` 的精简模块骨架：

```python
# mini_agent/orchestrator/handoff.py
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path

@dataclass(frozen=True)
class ArtifactRef:
    artifact_id: str
    path: str
    sha256: str
    summary: str  # 限 200 字以内索引摘要，正文按路径按需读取

@dataclass(frozen=True)
class HandoffPacket:
    run_id: str
    from_agent: str
    to_agent: str
    objective: str
    hard_constraints: tuple[str, ...]
    findings: dict
    artifacts: tuple[ArtifactRef, ...] = field(default_factory=tuple)
    open_risks: tuple[str, ...] = field(default_factory=tuple)

class PartitionedArtifactStore:
    """按 worker_id 隔离写目录，避免并发写竞争。"""
    def __init__(self, root: Path, run_id: str) -> None:
        self.base = root / run_id

    def write_json(self, worker_id: str, name: str, payload: dict, summary: str) -> ArtifactRef:
        target = self.base / worker_id / f"{name}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(raw)
        tmp.replace(target)
        return ArtifactRef(
            artifact_id=f"{worker_id}:{name}",
            path=str(target),
            sha256=digest,
            summary=summary[:200],
        )
```

这样主控上下文中只留几十 token 的索引摘要与结构化 `findings`，下游审查节点却能随时按路径校验 `sha256` 回读原始证据，直接切断传话失真。

---

## 21.3 跨系统与跨组织互操作：A2A 与 MCP 的协议分层

前两节默认所有 Agent 处于同一信任域和同一代码库，可以共享进程内存或文件系统。一旦协作跨越部门或企业边界，前提立刻失效。

设想一个跨组织企业场景（合成示例）：研发部用 Python 自建发布编排器；法务部外采了一家独立 SaaS 厂商的合规审查 Agent；财务部运行另一套审批 Agent。三方部署在不同网络域，技术栈互异且**互不透明（opaque）**——法务 Agent 绝不会向研发侧暴露内部提示词、私密规则库或底层数据库凭证，只愿以外部自治实体的身份接收委托任务。

要解决这类问题，必须把「Agent 连工具」与「Agent 连 Agent」两条协议线分层解耦：

```text
[水平协作层：A2A 协议方向 — 跨系统 / 跨组织自治 Agent 互操作]

  [ 研发发布 Agent ]  <== 能力发现 / 异步任务 / 产物交付 ==>  [ 法务合规 Agent ]
          |                                                         |
          |  [垂直集成层：MCP — 标准化接入工具、API 与数据源]           |
          v                                                         v
  [ Git / CI / K8s 工具 ]                                  [ 合规知识库 / 审计库 ]
```

### MCP 与 A2A 的互补分工

前文已经系统实践过 MCP（Model Context Protocol），它解决的是**垂直集成层**问题：让单个 Agent 用统一协议发现并调用工具、读取数据源。在 MCP 视角下，被调方大多是确定性、短生命周期的工具接口，由调用方完全掌控执行节奏。

而跨组织协作中，被调方本身是拥有独立规划循环、私有记忆和私有工具的自治 Agent。以 Google 提出的 A2A（Agent-to-Agent）协议方向为代表，业界正在探索这一**水平协作层**的标准化 [S24]【待核实】。由于 A2A 规范仍在演进，其具体协议版本与治理归属细节【待核实，具体快照以附录 C 为准】；但从跨系统自治协作的通用工程需求出发，这类水平协议通常围绕四个核心原语展开 [S24]【待核实】：

1. **能力声明清单（Agent Card）**：远端 Agent 通过结构化元数据公开自身身份、技能列表（Skills）、输入输出模态、认证方式与流式支持能力，使调用方无需硬编码对方实现即可完成发现与路由。
2. **异步任务生命周期（Task Lifecycle）**：跨组织审查可能耗时数分钟甚至数小时，不能绑死在一条同步请求里。协作被建模为带唯一 ID 的 `Task`，流转 `submitted → working → input-required / completed / failed / canceled` 状态机；其中 `input-required` 允许远端 Agent 在材料不全时反向索取补充输入。
3. **不透明边界与产物交付（Opaque Execution & Artifacts）**：调用方只消费任务状态流与最终结构化 `Artifact`，看不到对方的内部提示词、推理链或底层工具凭证，保住跨组织安全与知识产权隔离。
4. **正交互补**：远端法务 Agent 内部依然通过 MCP 连接自己的私有规则库与审计工具，对外则以 A2A 风格接口承接研发编排器的任务委托，两层各司其职 [S24]【待核实】。

### MCP 工具 vs A2A Agent 的选层边界

工程上可按三条直观准则划界：
- **封装为 MCP 工具**：行为偏确定性、耗时短、无多轮反向澄清需求（查库、静态扫描、触发流水线），且希望由主控掌握重试节奏。
- **暴露为 A2A 风格独立 Agent**：对方自带多步规划与私有工具组合、需跨安全域或跨组织隔离、长耗时异步执行、或中途可能触发 `input-required` 交互。
- **避免伪跨系统拆分**：同属一个仓库与信任域的内部模块，不要为了追逐协议名词拆成多套网络服务——网络序列化、鉴权、超时重试与分布式排障的运维税会迅速抵消收益。

`mini-agent` 通过 `mini_agent/protocols/a2a_adapter.py` 提供轻量协议适配接口，把远端自治 Agent 抽象成可取消的异步任务节点（不绑定具体小版本 wire format）：

```python
# mini_agent/protocols/a2a_adapter.py
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

class TaskState(str, Enum):
    SUBMITTED = "submitted"
    WORKING = "working"
    INPUT_REQUIRED = "input_required"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELED = "canceled"

@dataclass(frozen=True)
class AgentCard:
    agent_id: str
    name: str
    skills: tuple[str, ...]
    supports_streaming: bool
    endpoint_ref: str  # 逻辑服务标识，实际连接配置由运行时注入

@dataclass(frozen=True)
class RemoteTaskSnapshot:
    task_id: str
    state: TaskState
    artifacts: tuple[dict, ...] = ()
    prompt_for_input: str | None = None
    error: str | None = None

class RemoteAgentClient(Protocol):
    async def fetch_card(self) -> AgentCard: ...
    async def submit_task(self, skill: str, payload: dict, idempotency_key: str) -> str: ...
    async def get_task(self, task_id: str) -> RemoteTaskSnapshot: ...
    async def cancel_task(self, task_id: str) -> None: ...
```

注意 `submit_task` 中的 `idempotency_key`：跨网络调用遇上超时重试时，没有幂等键就会让远端昂贵的审查或审批任务重复触发两次。

---

## 21.4 生产三坑防御：并发竞争、循环死锁与成本雪崩

多 Agent 的演示原型一下午就能跑通，但投入线上流量后，绝大多数事故集中爆发在下面三个坑里。

### 第一坑：并发竞争与状态污染

并行扇出常引发两类竞争：**外部写竞争**（两个代码 worker 同时改同一个配置文件，或两个工单 worker 对同一订单重复发起退款）和**重复探测浪费**（委派边界模糊导致 3 个 worker 并发抓同一批文档）[S18]。

防御必须靠代码隔离而非口头提示词：
- **写操作单写者收口**：并行阶段限制为只读检索与草稿产出，对主分支、数据库或生产 API 的写操作统一收口至汇聚节点串行执行，高风险写入前置护栏与人工确认门 [S02]。
- **工作区物理隔离**：确需并行改代码时，各 worker 在独立目录副本或隔离分支里改动，汇聚阶段交由确定性合并工具和单测裁决冲突。
- **派发前切片去重**：主控生成 `TaskBrief` 列表后，代码层先检查目标范围是否重叠再放行并发。

### 第二坑：循环死锁与乒乓审查

去中心化路由和审查回路最危险的故障是永不收敛：A 路由给 B、B 又转回 A；或生成节点修第 1 个问题破坏了第 2 条约束，下轮修第 2 条又破坏第 1 条。必须在编排内核加三道硬锁：

1. **全局跳数上限与状态指纹去重**：维护 `hop_count` 与 `visited_fingerprints`（节点 ID + 输入摘要）。越过 `max_hops` 或同一状态指纹重现，编排器立刻中断路由，不再发起新的模型调用。
2. **审查收敛检查**：若连续两轮审查的未通过项数量没有严格下降，提前终止循环，不再空耗后续轮次。
3. **体面的降级出口**：被截停的任务绝不静默丢弃或伪装成功，而是打包已有证据与冲突焦点，回退保守基线或触发人工介入（Human-in-the-loop）[S02]。

### 第三坑：成本雪崩与失控扇出

多 Agent 的 token 消耗远超直觉。Anthropic 在研究系统的实测中披露：普通单 Agent 对话的 token 消耗约为常规聊天的 4 倍，而多 Agent 系统的消耗可达常规聊天的约 15 倍量级 [S18]——每个子 Agent 都要重复装载提示词、工具定义与探索上下文，再乘以扇出系数。如果再允许子 Agent 递归派生孙 Agent 并叠加每节点 3 次自动重试，一次边缘异常就能把配额瞬间打穿。

防线由三件套构成：
- **动态扇出缩放与深度封顶**：先评估任务复杂度——简单查证强制降级为 1 个 worker，中等任务 2-3 个，只有高价值广度研究才放开宽扇出 [S18]；代码层硬锁最大编排深度（通常 `max_depth = 1`）。
- **全局共享预算账本（`BudgetTracker`）**：所有并发 worker 共用同一个带锁预算对象，实时扣减总 token 与总工具调用次数；余额归零时立刻熔断在途任务。
- **全局 wall-clock 超时与取消传播**：整个 run 绑定统一截止时间，超时触发时外层主动 `cancel()` 所有挂起协程并向远端异步任务发出 `cancel_task`，杜绝父请求已返回失败、后台仍在烧钱的僵尸任务。

`mini_agent/orchestrator/guards.py` 展示了全局预算账本与跳数防环的最小实现：

```python
# mini_agent/orchestrator/guards.py
import asyncio
import time
from dataclasses import dataclass, field

class BudgetExceededError(RuntimeError):
    pass

class CycleDetectedError(RuntimeError):
    pass

@dataclass
class BudgetTracker:
    max_total_tokens: int
    max_tool_calls: int
    max_wall_seconds: float
    max_hops: int = 8
    _used_tokens: int = 0
    _used_tool_calls: int = 0
    _hops: int = 0
    _started_at: float = field(default_factory=time.monotonic)
    _visited_fingerprints: set[str] = field(default_factory=set)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def remaining_seconds(self) -> float:
        return max(0.0, self.max_wall_seconds - (time.monotonic() - self._started_at))

    async def record_usage(self, tokens: int, tool_calls: int = 0) -> None:
        async with self._lock:
            self._used_tokens += tokens
            self._used_tool_calls += tool_calls
            if self._used_tokens > self.max_total_tokens:
                raise BudgetExceededError(f"tokens {self._used_tokens}/{self.max_total_tokens}")
            if self._used_tool_calls > self.max_tool_calls:
                raise BudgetExceededError(f"tools {self._used_tool_calls}/{self.max_tool_calls}")
            if self.remaining_seconds() <= 0:
                raise TimeoutError("global wall-clock deadline exceeded")

    async def enter_hop(self, node_id: str, input_digest: str) -> None:
        async with self._lock:
            self._hops += 1
            if self._hops > self.max_hops:
                raise CycleDetectedError(f"hops {self._hops}/{self.max_hops}")
            fp = f"{node_id}:{input_digest}"
            if fp in self._visited_fingerprints:
                raise CycleDetectedError(f"repeated state at {node_id}")
            self._visited_fingerprints.add(fp)
```

配合 `asyncio.wait_for(..., timeout=tracker.remaining_seconds())` 与捕获异常后的统一取消回收，无论模型输出怎样偏离，单次请求的费用与延迟都有硬顶兜底。

---

## 21.5 编排框架底层抽象对比与「何时不用多 Agent」

落地前，工程师常要回答两个问题：主流开源编排框架底层差在哪，该不该上重框架？以及到底什么情况下拆多 Agent 反而更差？

### 主流开源编排框架的三类底层抽象

各开源框架的版本迭代迅速，具体项目快照与版本索引请以附录 C 为准。剥开表层 API 包装，主流框架底层可归为三类抽象：

| 抽象范式 | 底层模型 | 状态管理 | 控制流可控性 | 工程取舍与适用场景 |
| --- | --- | --- | --- | --- |
| 显式图状态机（Graph / State Machine） | 节点 + 条件边 + 检查点 | 全局强类型 State 显式合并与持久化 | 高（防环、断点续跑原生可控） | 初期建图样板偏重；适合长耗时、需人工暂停恢复与强审计的复杂流水线 |
| 角色对话群聊（Role-based Conversation） | 多人设共享消息总线轮流发言 | 隐式藏在群聊历史消息流中 | 低（流转靠自然语言协商，易乒乓和跑题） | 原型验证快；线上成本封顶与排障最困难，须补加确定性发言约束 |
| 轻量交接原语（Handoff / Agent-as-Tool） | 薄封装工具调用与上下文切换 [S02] | 由业务代码与外部存储直接管理 | 中高（逻辑完全透明，无黑盒魔法） | 依赖最轻，贴近 `mini-agent` 思路；跨天暂停恢复需自行补齐持久化 |

务实的演进路径是：**验证业务价值前不引入重型框架**。如果 150 行透明 Python 编排代码都还没跑稳，换重框架只会让你同时排查「模型不稳定」和「框架黑盒状态机」两层问题。先用轻量交接原语跑正业务指标，当系统真正出现「长任务跨小时挂起等人工审批、随后断点恢复」的刚需时，再引入显式图状态机的持久化层或成熟工作流引擎。

### 何时不用多 Agent（以及何时连单 Agent 都不该用）

> [!WARNING]
> **工程红线：多 Agent 是昂贵的架构放大器，不是默认起点。**
> 一线工程界对多 Agent 存在正反两派互补的实践证据：在错误的问题结构上强行拆体，最常见的结局是花掉数倍到十余倍 token，端到端通过率反而低于单 Agent。

把正反两派工程证据放在同一张坐标系里看，边界非常清晰：

- **正方实证（何时多 Agent 显著占优）**：任务天然可拆成低耦合并行切片、单上下文装不下全量探索广度，且业务价值足以覆盖高倍 token 成本（约 15 倍量级）时，Anthropic 的实测表明主管-worker 并行架构能带来相比单 Agent 的大幅效果提升 [S18]；此外，当单 Agent 的指令分支过于臃肿或工具集膨胀导致选错工具时，按职责拆分也能有效止损 [S02]。
- **反方警示（何时多 Agent 反而更差）**：在高度串行、共享隐式状态、决策彼此强依赖的任务中（例如跨多个关联文件联动重构，或紧扣前序全部推理链的深度排障），工程界偏谨慎一派的实践复盘观点 [S19]【待核实】与分布式系统一致性常识指向同一根因：把强耦合任务切给互不可见完整轨迹的子 Agent，各节点只能在残缺上下文里自行补全隐式假设，产出的局部修改彼此打架；主控弥合冲突又要消耗额外轮次，最终既烧多倍 token，端到端成功率反而不如一条上下文连续的单 Agent 轨迹。

据此提炼四条可直接用于架构评审的「何时不用」红线与替代方案：

1. **红线 1：流程完全确定、规则可用代码写死 → 连单 Agent 都不该用**
   - **替代方案**：用确定性脚本、DAG 工作流引擎或普通微服务编排，仅在单个需要非结构化提取的节点调用一次单次模型补全，免去随机性与推理延迟税。
2. **红线 2：单 Agent 尚未优化到位 → 不拆多 Agent**
   - **判定信号**：挂载工具不到 10-15 个，出错主因是提示词混乱、工具描述含糊或返回体未做裁剪。
   - **替代方案**：遵循「单 Agent 优先」原则 [S02]，先做提示词精简、工具 Schema 清洗、以及前文的上下文工程与第 20 章的长期记忆检索优化，榨干单体上限再评估拆分。
3. **红线 3：强耦合串行修改任务 → 拒绝并行多 Agent 拆分**
   - **判定信号**：步骤 B 高度依赖步骤 A 的完整中间推理与同一份易变代码状态，派发前无法划清互不交叉的边界。
   - **替代方案**：采用「单主执行体 + 确定性校验工具（编译器、单测、Linter）+ 阶段性上下文压缩」，保留完整决策主线。
4. **红线 4：对照收益覆盖不了成本与延迟增幅 → 坚决回退单 Agent**
   - **判定信号**：基准评测显示 token 涨了 5-15 倍，端到端通过率仅涨 1-2 个百分点甚至倒退。
   - **替代方案**：守住单 Agent 基线，或仅对高价值且经实测受益的特定路由流量按需启用多 Agent 分支。

---

## 动手练习：实现带预算与超时护栏的并行编排器，并与单 Agent 基线对照（预计 55 分钟）

本练习在 `mini-agent` 的 `ch21-start` 分支上进行，全程使用离线 Mock 模型后端，**零 API 费用、无需联网**。你将在第 17 章单 Agent 基线（`mini_agent/core/loop.py`）之上实现「主控拆解 → 并行子 worker 执行 → 独立校验汇总」编排器，在同一批混合任务上用数据验证「宽并行受益、强耦合反噬」的分界线。

### 实验准备（约 5 分钟）

切到起始分支并确认第 17 章基线测试通过：

```bash
git checkout ch21-start
pytest tests/test_ch17_single_agent.py -q
```

查看离线夹具 `tests/fixtures/ch21_tasks.json`，内含 6 道混合对照任务：
- **A 组（3 道宽并行任务）**：多文档对比调研、多服务依赖清单汇总、多维度日志聚合（子切片低耦合，原始材料总长超出单 Agent 窗口软阈值）。
- **B 组（3 道强耦合串行任务）**：跨 3 个关联模块的接口签名联动重构、带隐式前序依赖的配置排错。

### 核心任务（预计 50 分钟）

1. **实现交接契约与分区产物存储（15 分钟）**
   在 `mini_agent/orchestrator/handoff.py` 补全 `HandoffPacket`、`ArtifactRef` 与 `PartitionedArtifactStore`：原子写临时文件再替换并计算 `sha256`；强制校验 `hard_constraints` 与 `open_risks` 字段；禁止 worker 跨命名空间写入（越界抛 `PermissionError`）。
2. **实现全局预算账本与防环护栏（15 分钟）**
   在 `mini_agent/orchestrator/guards.py` 补全 `BudgetTracker`：协程安全累计总 token 与工具调用次数，任一超限抛 `BudgetExceededError`；`enter_hop` 实现 `max_hops` 与「节点 + 输入指纹」重复拦截（抛 `CycleDetectedError`）；提供 `remaining_seconds()` 支撑全局超时。
3. **组装三段式并行编排器（20 分钟）**
   在 `mini_agent/orchestrator/runner.py` 实现 `MultiAgentRunner`：
   - 主控校验 `TaskBrief` 四要素完整，并按难度分级（简单任务仅派 1 个 worker）；
   - 并行阶段以 `asyncio.Semaphore` 限流，各 worker 复用 `mini_agent/core/loop.py` 在独立上下文运行，原文落盘到分区产物区，仅返回 `HandoffPacket`；
   - 独立审查节点核对约束与产物哈希，最多修正 2 轮；遇超轮次、超预算或超时，必须取消全部挂起协程并返回显式降级状态（`needs_human_review` / `budget_exceeded` / `timed_out`）。

### 跑什么测试算过（验收标准）

执行单元测试与离线对照基准脚本：

```bash
pytest tests/test_ch21_orchestrator.py -v
python scripts/bench_ch21_vs_single.py --backend mock
```

满足以下全部条件算通过：

1. `tests/test_ch21_orchestrator.py` 全部用例 `PASSED`：
   - `test_swmr_isolation`：并发写各自命名空间无覆盖，越界写抛 `PermissionError`；
   - `test_handoff_preserves_constraints`：关键硬约束经交接包与产物哈希回读零丢失；
   - `test_budget_tracker_stops_fanout`：低预算触发全局熔断并取消在途 worker；
   - `test_cycle_and_review_cap`：模拟乒乓审查达上限准时退出并返回 `needs_human_review`；
   - `test_global_timeout_no_leaked_tasks`：慢 worker 超时退出后事件循环零残留协程。
2. `bench_ch21_vs_single.py` 输出对照结果符合预期：
   - **A 组（宽并行）**：多 Agent 模拟墙钟耗时明显低于第 17 章单 Agent 基线，通过率更高，但总 token 消耗显著高于单 Agent（数倍至十余倍区间）；
   - **B 组（强耦合）**：多 Agent token 消耗大涨，通过率却持平或低于单 Agent 基线——据此在实验笔记中写下 3 条路由分流结论。

### 延伸选做（约 1.5 小时）

1. **真实模型小样本校准**：将 `--backend` 切为你配置的真实模型提供方，仅在 A、B 组各挑 1 题实测（提前调低 `max_total_tokens` 防超支），对比真实延迟、token 倍数与 Mock 模拟的偏差。
2. **跨进程 A2A 风格适配**：基于 `mini_agent/protocols/a2a_adapter.py` 启动两个本地独立进程（主编排器与合规审查服务），在不暴露进程 2 内部提示词的前提下跑通能力卡片发现、异步任务提交/轮询、一次 `input_required` 补充材料往返及超时取消。

---

## 常见误区与翻车急救

### 误区 1：按公司岗位拆出「产品 + 开发 + 测试」自由群聊

- **症状**：简单任务也要经过 5 个角色十几轮冗余确认与反复推翻，token 消耗暴涨十余倍，成品却更碎片化。
- **根因**：把强耦合任务按拟人岗位切碎，用自然语言自由对话充当控制流，割裂了共享上下文并制造互相冲突的局部假设。
- **急救**：立刻停用自由群聊；收束回「单执行体 + 确定性工具校验」，或最多保留「生成 + 1 个有界审查」两节点结构并锁死审查上限为 2 轮。
- **预防**：先画任务依赖 DAG 再决定节点数；没有并行或上下文隔离收益的角色一律合并。

### 误区 2：把子 worker 原始长输出直接拼回主控上下文

- **症状**：4 个并行 worker 各自执行正常，汇总时主控却漏掉核心硬约束、产出幻觉，或直接触发上下文长度报错。
- **根因**：多份数千 token 的检索原文叠加冲垮主控有效注意力区，稀释了系统提示词里的关键规则。
- **急救**：在汇总节点前紧急插入确定性提取与截断中间件，限制回传摘要在 200 字以内，原文落盘按引用按需读取。
- **预防**：落地「交接包传结论与引用、分区产物区存大载荷」的分离架构（21.2 节），并在单测中对交接包字节上限设断言。

### 误区 3：只给单个 worker 设超时与 `max_tokens`，缺全局预算与取消传播

- **症状**：6 路并发叠加各自 3 次重试，父请求 60 秒后向客户端返回超时，但后台协程仍在持续调模型与工具，短时间内打穿配额。
- **根因**：局部配额之和远超单请求可承受上限，且父级超时未向子协程及远端异步任务传播取消信号。
- **急救**：在编排入口紧急加装全局总耗时截止时间与总 token 硬断路器，用统一取消组回收所有挂起子任务。
- **预防**：把「超预算熔断」「超时零孤儿协程」这类故障注入用例纳入 CI 必过门禁。

### 误区 4：跨系统协作选错协议层（万物皆 A2A 或硬塞同步 MCP）

- **症状**：要么同仓库内几个确定性函数被硬拆成多套网络 Agent 服务，延迟与排障成本陡增；要么耗时 10 分钟、需中途补材料的外部法务 Agent 被塞进同步 MCP 工具，导致客户端反复超时重试、重复提交审批。
- **根因**：混淆了「垂直工具调用（短、确定性、同域）」与「水平自治 Agent 协作（长、异步、跨信任边界）」。
- **急救**：同域无状态短操作收回到进程内函数或标准 MCP 工具；外部长耗时自治服务改为带 `idempotency_key` 的异步任务提交加状态轮询，并显式处理 `input_required` 状态。
- **预防**：跨系统接入评审必答一题——「该能力是确定性短工具，还是自带规划与异步状态机的自治 Agent？」先定层，再编码。

---

## 本章小结

- **先看拓扑再拆体，能单不拆**：多 Agent 不是默认升级路线。只有任务具备低耦合并行切片、上下文隔离收益显著，或单 Agent 工具与分支触顶时才拆体；强耦合串行任务坚持单 Agent 加确定性校验往往更稳 [S02][S18]。
- **确定性代码管流程，LLM 专注边界清晰的槽位**：用代码锁死主管-worker、流水线、路由和有界审查的控制流，并用包含目标、输出格式、工具/源指引与任务边界的四要素简报委派子任务 [S18]。
- **传值与传引用分离**：跨节点用强类型交接包传递结构化结论、硬约束与未决风险，用单写多读分区产物区存放大块原文与补丁，防住传话失真与上下文爆窗。
- **无护栏不上线，跨系统分层协作**：生产系统必须内置跳数防环、全局预算账本、取消传播与人工降级出口 [S02]；跨组织互操作遵循 MCP 垂直连工具、A2A 风格异步任务协议水平连自治 Agent 的正交分工 [S24]【待核实】。

系统从单个执行体走向多节点编排与跨系统协作后，微调一条路由规则、改动一段委派简报或升级底层模型，都会在不同任务切片上引发此消彼长的波动——光靠肉眼抽查几个样例，已经无法判断改动是在变好还是变差。下一章，我们将搭建可重复执行的自动化评测基础设施，用量化证据驱动整个 Agent 脚手架的持续演化。

---

## 本章来源

- `[S02]` OpenAI，《A Practical Guide to Building AI Agents》（2025）
- `[S18]` Anthropic，《How we built our multi-agent research system》（2025）
- `[S19]` Cognition AI，《Don't Build Multi-Agents》【待核实】
- `[S24]` Google，《Agent2Agent (A2A) Protocol》规范【待核实】
