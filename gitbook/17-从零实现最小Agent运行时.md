# 第 17 章 从零实现最小 Agent 运行时

## 本章要解决的问题

在第 16 章中，你已经分阶段组装起一套能跑通真实任务的个人或小团队 Agent 系统。但当你把 Agent 推进生产链路或核心研发工具时，靠黑盒框架堆叠出来的系统往往很快会撞上透明度与可控性的天花板。

看一个典型的生产翻车现场（合成示例）：某研发团队用一款主流 Agent 框架上线了代码排查助手，演示阶段运转顺畅，上线两周却接连出现 3 类故障。其一，开发者在流式输出进行到一半时点击「停止」，该会话后续发出的每一条新消息都被模型 API 报 `400 Bad Request` 拒绝，整条对话作废；其二，夜间日志巡检遇到工具权限报错，模型反复用相同参数重试，框架默认的宽松步数让它空转几十轮，白白烧光配额；其三，团队想查清到底发了什么提示词和上下文才导致模型跑偏，顺着报错堆栈翻了十多层封装类与回调中间件，依然没看到那份真正发往网络的 JSON 报文。

根源高度一致：**不掌控运行时，运行时就会在最脆弱的边界失控**。从本章起，我们进入高阶篇，亲手搭建贯穿第 17-24 章的共享代码底座 `mini-agent`——不依赖高层 Agent 框架，仅用标准异步原语与清晰的工程契约，实现一个状态透明、可中断、可恢复的最小 Agent 运行时。

**读完本章，你能做到：**

1. 划清 `Model–Harness–Environment` 三层接口契约，脱离高层框架从零实现包含显式状态机、工具分发器与 4 道硬性护栏的 `mini-agent` 核心循环。
2. 正确处理流式输出（Streaming）、用户中途打断（Cancellation）与部分工具调用失败，守住会话轨迹的一致性不变量，并按 3 层策略隔离异常恢复逻辑。
3. 对无框架运行时与主流框架做代码级拆解对比，看清框架的收益与调试代价，并能划定「何时不该用 Agent 运行时」的工程红线。

---

## 17.1 划清三层契约：Model–Harness–Environment

从机制上看，自主调用工具的 Agent 并不神秘。ReAct 范式将其核心工作模式概括为「推理—行动—观察」（Thought–Action–Observation）交替循环：模型基于当前上下文生成工具调用，外部环境执行并返回观察结果，模型结合新观察继续推理，从而将参数知识与真实外部状态对齐、减少无依据编造 [S11]。OpenAI 的实践指南也将 Agent 拆解为模型、工具以及约束行为的指令与编排循环三个基础要素 [S02]。

但在工程实现里，如果把厂商 HTTP 请求、循环调度、工具执行和历史裁剪全写进一个大函数，系统会立刻沦为强耦合泥球：换一家模型要动控制循环，给文件工具加沙箱会破坏消息拼接，写单元测试还要连着真实 API 付费。

为了让第 17-24 章的代码演进保持清晰正交，`mini-agent` 确立了 **Model–Harness–Environment** 三层工程契约，层间只通过不可变数据结构与接口协议交互：

```text
+-------------------------------------------------------------------+
|                     Harness (运行时调度层)                         |
|  runtime.py / state.py / guardrails.py / recovery.py              |
|  职责：状态机步进、轨迹管理、护栏熔断、取消收尾、工具分发、错误分流 |
+-------------------+---------------------------+-------------------+
                    | ModelRequest / ModelEvent | ToolCall / ToolResult
                    v                           v
+-------------------------------+   +-------------------------------+
|    Model (模型适配层)          |   |   Environment (执行环境层)     |
|    model.py                   |   |   env.py / tools.py           |
|    职责：协议转换、流式帧归一、 |   |   职责：工具注册表、Schema 导  |
|    用量提取、传输层退避重试     |   |   出、副作用隔离、输出截断     |
+-------------------------------+   +-------------------------------+
```

各层职责与禁止越界的红线非常明确：

- **Model（模型适配层，`mini_agent/model.py`）**：把标准消息列表与工具声明翻译为厂商请求体，再将原始流式分片归一化为统一事件流（`TextDelta`、`ToolCallDelta`、`UsageEvent`、`MessageDone`）。**红线**：不保存多轮会话状态，不执行工具，不做业务分支决策。
- **Harness（运行时调度层，`mini_agent/runtime.py`、`state.py`、`guardrails.py`、`recovery.py`）**：确定性控制内核，驱动显式状态机，把流式事件装配进会话轨迹（Trajectory），分发工具、检查硬护栏、处理取消收尾与错误分流。**红线**：不耦合厂商私有 API 细节，不硬编码具体业务工具。
- **Environment（执行环境层，`mini_agent/env.py`、`tools.py`）**：Agent 接触外部世界的唯一边界，负责导出工具 JSON Schema、在隔离边界内执行 `ToolCall` 并返回经过长度截断的 `ToolResult`。**红线**：不直接篡改会话历史，不越权跳转 Harness 控制流。

在代码上，`mini-agent` 用轻量级 `Protocol` 钉死三层接口（具体厂商协议细节以附录 C 快照为准）：

```python
# mini_agent/types.py, mini_agent/model.py & mini_agent/env.py
from dataclasses import dataclass
from typing import Any, AsyncIterator, Literal, Protocol

@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    arguments_raw: str  # 保留原始 JSON 文本，延后至分发阶段统一校验

@dataclass(frozen=True)
class ToolResult:
    call_id: str
    name: str
    content: str
    is_error: bool = False
    status: Literal["ok", "error", "cancelled"] = "ok"

class ModelAdapter(Protocol):
    def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        cancel_event: Any,
    ) -> AsyncIterator[dict[str, Any]]: ...

class Environment(Protocol):
    def tool_specs(self) -> list[dict[str, Any]]: ...
    def is_read_only(self, tool_name: str) -> bool: ...
    async def execute(
        self, call: ToolCall, parsed_args: dict[str, Any], cancel_event: Any
    ) -> ToolResult: ...
```

这套契约的核心价值在于**正交替换**。本章的离线实验只需给 `ModelAdapter` 注入脚本化 `MockModelAdapter`，就能在零网络、零费用下用 `pytest` 覆盖所有异常路径；到了第 18 章，将 `Environment` 换为跨进程工具协议与沙箱执行器，Harness 主循环一行不改；第 19-24 章的上下文压缩、记忆注入、评测采集与可观测埋点，也只需挂载到 Harness 的状态迁移钩子上即可。

---

## 17.2 显式状态机与硬性停止护栏

教程里常见的最小 Agent 往往是一个十几行的 `while True:`，有 `tool_calls` 就执行，没有就 `break`。它适合演示 ReAct 直觉 [S11]，但直接上线会暴露 3 个隐患：终态语义混乱（正常结束、超限强停、用户打断和等待审批混在一起）；缺乏统一落盘点，崩溃后难以续跑；模型一旦陷入重复试错，循环会无止境消耗时间与配额。

Anthropic 与 OpenAI 的一线工程指南都指出，自主循环必须配齐清晰的退出条件与硬护栏 [S01][S02]。在 `mini-agent` 中，我们用**显式有限状态机**加上 **4 道硬性停止护栏**替代裸循环。

### 核心状态与轨迹不变量

`mini_agent/state.py` 定义了 4 个运行态与 5 个互斥终态：

```text
INIT -> CALLING_MODEL <------------------------------+
          |                                          |
          +--> [无 tool_calls] --> COMPLETED         |
          |                                          |
          +--> [有 tool_calls] --> DISPATCHING_TOOLS |
                                     |               |
                                     v               |
                               VERIFYING_GUARDRAILS -+ (通过检查，继续下轮)
                                     |
                                     +--> STOPPED_BY_GUARDRAIL (超步数/超时/预算/死循环)
                                     +--> NEEDS_HUMAN          (高危审批/连续自愈失败)
                                     +--> ABORTED_BY_USER      (任意阶段收到取消信号)
                                     +--> FAILED               (致命错误熔断)
```

把 5 个终态显式拆开，调用方才能精确响应：`COMPLETED` 直接交付产出；`STOPPED_BY_GUARDRAIL` 展示阶段性结果并回报触碰了哪条上限；`NEEDS_HUMAN` 则是标准的人工介入出口，暂停执行等待外部审批或接管 [S02]。

状态机全程必须死守一条核心**轨迹不变量（Trajectory Invariant）**：

> 轨迹中每条携带 `tool_calls` 的 `assistant` 消息，在再次进入 `CALLING_MODEL` 或追加新 `user` 消息之前，必须紧跟覆盖其全部 `call_id` 的 `tool` 结果消息，既不少一条，也不多一条。

### 4 道硬性停止护栏

仅设 `max_steps` 远远不够。`mini_agent/guardrails.py` 把停机闸门拆为 4 道独立检查：

1. **最大步数（`max_steps`）**：约束进入 `CALLING_MODEL` 的轮次上限。工程实践中，常规读写任务通常将经验默认值设在 10-20 步，复杂跨文件排查设在 25-40 步；建议同时设「单轮最大工具调用数」上限（如经验值 8-12 个），防止单次响应生成失控批量调用。
2. **双重超时（`step_timeout_s` 与 `run_timeout_s`）**：单步超时拦住流式卡死或挂起的子进程；整次运行超时兜底整条链路的端到端 SLA，两者独立触发。
3. **重复循环检测（Doom Loop Detection）**：不能只看「是否连续调用同一工具」，因为修改代码后再次运行测试命令，工具名与参数相同但输出已变化，属于有效推进。更稳健的做法是对 `(tool_name, canonical_json(args), result_head)` 计算指纹：当滑动窗口（如最近 6 次调用）内出现完全相同的「调用签名 + 相同结果摘要（尤其是相同报错）」达到阈值（经验默认值 3 次），说明环境毫无进展。此时可先注入一次纠偏提示要求换策略，再次命中则直接切入 `STOPPED_BY_GUARDRAIL`。
4. **Token 与费用预算护栏（`max_total_tokens` / `max_cost`）**：多轮历史每轮都会重送模型，累计输入 token 近似随轮次平方增长；若某次工具吐出大段日志，步数很少也会击穿预算。因此在 `CALLING_MODEL` 前先做门槛检查，每轮响应后累加 `UsageEvent` 中的真实用量，并结合外部配置的费率表核销预算（具体计费档位以附录 C 快照为准，不写死单价）。

下面给出 `mini_agent/guardrails.py` 的核心护栏逻辑与 `mini_agent/runtime.py` 的状态机主循环骨架：

```python
# mini_agent/guardrails.py
import hashlib, json, time
from collections import deque
from dataclasses import dataclass, field

@dataclass
class GuardrailConfig:
    max_steps: int = 20               # 经验默认值，按任务复杂度配置
    step_timeout_s: float = 60.0
    run_timeout_s: float = 300.0
    max_total_tokens: int = 120_000
    doom_window: int = 6
    doom_repeat_limit: int = 3

@dataclass
class GuardrailTracker:
    config: GuardrailConfig
    started_at: float = field(default_factory=time.monotonic)
    steps: int = 0
    total_tokens: int = 0
    recent_fingerprints: deque[str] = field(default_factory=deque)

    def check_before_step(self) -> str | None:
        if self.steps >= self.config.max_steps:
            return f"max_steps_exceeded:{self.config.max_steps}"
        if time.monotonic() - self.started_at >= self.config.run_timeout_s:
            return f"run_timeout_exceeded:{self.config.run_timeout_s}s"
        if self.total_tokens >= self.config.max_total_tokens:
            return f"token_budget_exceeded:{self.config.max_total_tokens}"
        return None

    def record_tool_outcome(self, name: str, args: dict, result_text: str) -> str | None:
        canonical = json.dumps(args, sort_keys=True, ensure_ascii=False)
        fp = hashlib.sha256(f"{name}|{canonical}|{result_text[:512]}".encode()).hexdigest()[:16]
        self.recent_fingerprints.append(fp)
        if len(self.recent_fingerprints) > self.config.doom_window:
            self.recent_fingerprints.popleft()
        if self.recent_fingerprints.count(fp) >= self.config.doom_repeat_limit:
            return f"doom_loop_detected:{name}"
        return None
```

```python
# mini_agent/runtime.py (显式状态机步进骨架)
while ctx.state not in TERMINAL_STATES:
    if cancel_event.is_set():
        ctx.state = AgentState.ABORTED_BY_USER
        break
    if ctx.state == AgentState.INIT:
        ctx.state = AgentState.CALLING_MODEL
    elif ctx.state == AgentState.CALLING_MODEL:
        if reason := self.guardrails.check_before_step():
            ctx.stop(AgentState.STOPPED_BY_GUARDRAIL, reason)
            break
        self.guardrails.steps += 1
        try:
            turn = await self._call_model_stream(ctx, cancel_event)
        except FatalAgentError as exc:
            ctx.stop(AgentState.FAILED, str(exc))
            break
        if turn.aborted:
            ctx.state = AgentState.ABORTED_BY_USER
        elif not turn.tool_calls:
            ctx.state = AgentState.COMPLETED
        else:
            ctx.pending_calls = turn.tool_calls
            ctx.state = AgentState.DISPATCHING_TOOLS
    elif ctx.state == AgentState.DISPATCHING_TOOLS:
        results = await self._dispatch_tools(ctx.pending_calls, cancel_event)
        ctx.commit_tool_results(results)
        ctx.state = AgentState.ABORTED_BY_USER if cancel_event.is_set() else AgentState.VERIFYING_GUARDRAILS
    elif ctx.state == AgentState.VERIFYING_GUARDRAILS:
        next_state, reason = self._verify_post_tool(ctx)
        if next_state in TERMINAL_STATES:
            ctx.stop(next_state, reason)  # 区分 STOPPED_BY_GUARDRAIL 与 NEEDS_HUMAN
        else:
            ctx.state = AgentState.CALLING_MODEL
```

所有停机条件全部由确定性代码兜底，不依赖在提示词里用自然语言约束模型「失败 3 次就停下来」——提示词只是软约束，护栏代码才是硬边界 [S02]。

---

## 17.3 流式输出、用户打断与部分失败的状态一致性

把离线原型改造成面向真实用户的交互式运行时，最容易踩出「脏状态」的地方，是流式输出、随时打断和一轮多工具的部分失败。开篇提到「点停止按钮后会话报 400 永久报废」，根因就在这里。

### 流式聚合与原子提交点（Commit Point）

开启 Streaming 后，Model 层吐出的是一串碎片：`TextDelta` 与切碎的 `ToolCallDelta` JSON 片段（例如 `{"pa`、`th": "src/`、`app.py"}`）。

工程铁律只有一条：**流式文本实时渲染给前端，但历史轨迹只在提交点原子落盘**。Harness 在 `CALLING_MODEL` 阶段用临时 `TurnBuffer` 拼装文本与各 `call_id` 的参数碎片，绝不把半成品写入 `ctx.messages`；只有收到完整帧 `MessageDone` 后，才将整条 `assistant` 消息原子提交进轨迹。

### 2 个阶段的协作式取消（Cooperative Cancellation）

用户触发 `Ctrl+C` 或停止按钮后，一个贯穿全链路的 `cancel_event`（`asyncio.Event`）向当前活跃协程广播取消信号。取消落在不同阶段，收尾动作截然不同：

1. **取消发生在 `CALLING_MODEL`（模型流仍在传输）**：立刻断开底层流。若 `TurnBuffer` 中已有文本呈现给用户，将其附加中断标记（如 `\n[已由用户中断]`）提交为一条**不含 `tool_calls`** 的普通 `assistant` 消息；尚未收齐的半截 `tool_calls` **全部丢弃**。轨迹末尾保持干净，后续对话不受影响。
2. **取消发生在 `DISPATCHING_TOOLS`（工具已启动）**：此时携带 `tool_calls`（假设 3 个）的 `assistant` 消息已经落盘，绝不能直接 `return` 跳出，也不能粗暴删除该条 `assistant` 消息（因为第 1 个工具可能已产生文件写入副作用，删记录会掩盖事实）。正确做法是将 `cancel_event` 通知所有工具任务并给予短时清理宽限（如 1-2 秒），随后逐个盘点全部 `call_id`：已完成的保留真实 `ToolResult`，被中止或未启动的由 Harness 合成补齐 `ToolResult(is_error=True, status="cancelled", content="Execution cancelled by user.")`，全部落盘后再转入 `ABORTED_BY_USER`。

这样无论用户在任何毫秒打断，轨迹配对不变量都完好无损；下一轮推理时，上下文中已明确记录哪些工具执行完成、哪些已被取消，模型可据此避免重复调用。

### 并发隔离与读写分层调度

现代工具调用模型常在同一轮返回多个工具请求。分发器需兼顾两个约束：

- **部分失败隔离**：切忌直接把工具任务丢给裸 `asyncio.gather(*tasks)`，否则第 2 个工具的未捕获异常会吞掉第 1、3 个已成功的输出并破坏 `call_id` 配对。每个工具必须在独立包装协程内捕获参数解析错、超时与执行异常，折算为 `ToolResult(is_error=True, ...)`，按原序回传模型。
- **读写分层调度**：一轮请求同时包含改文件和跑测试时，全量并发会引发文件竞态。借助 `Environment.is_read_only(name)`，仅当整批调用均为只读工具时并发执行（受信号量限流）；只要混入写操作或带副作用工具，便严格按声明顺序串行执行。

下面是 `mini_agent/runtime.py` 中工具分发与取消/部分失败收尾的核心片段：

```python
# mini_agent/runtime.py (工具分发与部分失败隔离片段)
import asyncio, json
from mini_agent.types import ToolCall, ToolResult

async def _dispatch_tools(self, calls: list[ToolCall], cancel_event: asyncio.Event) -> list[ToolResult]:
    results: dict[str, ToolResult] = {}

    async def run_one(call: ToolCall) -> None:
        if cancel_event.is_set():
            results[call.call_id] = ToolResult(
                call.call_id, call.name, "Cancelled before start.", is_error=True, status="cancelled"
            )
            return
        try:
            parsed = json.loads(call.arguments_raw)
            if not isinstance(parsed, dict):
                raise ValueError("Tool arguments must be a JSON object.")
        except Exception as exc:
            results[call.call_id] = ToolResult(
                call.call_id, call.name, f"Invalid tool arguments: {exc}", is_error=True, status="error"
            )
            return
        try:
            async with self._tool_sem:
                results[call.call_id] = await asyncio.wait_for(
                    self.env.execute(call, parsed, cancel_event),
                    timeout=self.guardrails.config.step_timeout_s,
                )
        except asyncio.CancelledError:
            results[call.call_id] = ToolResult(
                call.call_id, call.name, "Cancelled during execution.", is_error=True, status="cancelled"
            )
        except asyncio.TimeoutError:
            results[call.call_id] = ToolResult(
                call.call_id, call.name, "Tool execution timed out.", is_error=True, status="error"
            )
        except Exception as exc:
            results[call.call_id] = ToolResult(
                call.call_id, call.name, f"Tool runtime error: {exc}", is_error=True, status="error"
            )

    if all(self.env.is_read_only(c.name) for c in calls):
        await asyncio.gather(*(run_one(c) for c in calls))
    else:
        for call in calls:
            await run_one(call)

    return [results[c.call_id] for c in calls]  # 保证顺序与数量严格配对
```

出口处 `[results[c.call_id] for c in calls]` 焊死了配对防线：不论超时、单点报错还是中途取消，每个 `call_id` 必有一条对应结果。

---

## 17.4 分层错误恢复：把 3 类失败关进不同的笼子

生产环境中，Agent 会同时遭遇网络限流、模型传错参数、鉴权失效等性质截然不同的故障。最危险的反模式是用一个宽泛的 `try/except` 一锅端：要么对 401 密钥错误或 Schema 校验失败傻傻重试 5 次，要么把 `HTTP 429` 写进对话历史，让模型在混乱的上下文中生成莫名其妙的动作。

在 `mini_agent/recovery.py` 中，所有异常按恢复责任方严格划入 3 层：

| 错误层级 | 典型诱因 | 处理归属 | 恢复动作 | 写入轨迹？ | 升级与止损策略 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **第 1 层：瞬态可重试错误** | HTTP 429 限流、5xx 抖动、连接重置、SSE 流断连 | Model 层 / 传输重试器 | 指数退避 + 随机全抖动（Jitter），优先遵守 `Retry-After` 头 | **否**（绝不污染上下文） | 超过重试上限（如经验值 3-5 次）升级为第 3 层致命错误，保留检查点 |
| **第 2 层：语义与格式可自愈错误** | JSON 语法错、缺必填字段、参数类型错、未知工具名、文件不存在、命令退出码非零 | Harness 观察反馈回路 | 构造可操作的结构化错误 `ToolResult`，指明错因与约束，喂回模型下一轮修正 [S11] | **是**（标准 `tool` 观察消息） | 维护独立「连续格式错误计数」（经验上限 3 次），超限后停止盲试并转入 `NEEDS_HUMAN` 或 `FAILED` [S02] |
| **第 3 层：致命与策略边界错误** | 401/403 鉴权失败、余额耗尽、压缩后仍超上下文窗口、越权策略拒绝、触达硬护栏 | Harness 熔断器 | **立即快速失败（Fail-Fast），禁止自动重试**，落盘审计轨迹并释放资源 | 仅记录终态中止原因，不再发起推理 | 返回明确错误码；若属权限审批边界，转入 `NEEDS_HUMAN` [S02] |

落地时要盯紧 3 个关键细节：

- **退避必须加抖动且可取消**：并发任务同时遇 429 时，固定间隔重试会形成同步重试风暴，必须用随机全抖动（`random.uniform(0, cap)`）打散请求；同时退避等待要监听 `cancel_event`，避免用户点停止后白等十几秒。
- **格式错误反馈要给足定位信息**：不要只回一句 `"ValidationError"`，而应明确告知错因与契约，例如 `"Invalid arguments for read_file: missing required field 'file_path' (string)."`。观察信息越精准，下一轮推理修正参数的成功率越高 [S11]。
- **给格式错误单独设闸**：普通业务报错（如单测未通过、改后再测）属于正常循环推进，由步数与死循环护栏管束；但模型连续 3 次连工具 Schema 都拼不对，多半是工具定义过于晦涩或模型能力不匹配，此时应果断熔断或转人工排查 [S02]。

下面是 `mini_agent/recovery.py` 的核心异常定义与可取消抖动重试器：

```python
# mini_agent/recovery.py
import asyncio, random
from typing import Awaitable, Callable, TypeVar

T = TypeVar("T")

class RetryableError(Exception):
    def __init__(self, message: str, retry_after_s: float | None = None):
        super().__init__(message)
        self.retry_after_s = retry_after_s

class ModelRecoverableError(Exception):
    """参数校验失败、未知工具名等交由模型下一轮修正的错误"""

class FatalAgentError(Exception):
    """鉴权失败、策略越界、上下文硬溢出等立即熔断的错误"""

async def run_with_backoff(
    fn: Callable[[], Awaitable[T]],
    cancel_event: asyncio.Event,
    max_attempts: int = 4,     # 经验默认值，按服务 SLA 调整
    base_delay_s: float = 0.8,
    max_delay_s: float = 16.0,
) -> T:
    for attempt in range(1, max_attempts + 1):
        try:
            return await fn()
        except RetryableError as exc:
            if attempt == max_attempts:
                raise FatalAgentError(f"Retries exhausted: {exc}") from exc
            cap = min(max_delay_s, base_delay_s * (2 ** (attempt - 1)))
            delay = exc.retry_after_s if exc.retry_after_s is not None else random.uniform(0, cap)
            try:
                await asyncio.wait_for(cancel_event.wait(), timeout=delay)
                raise asyncio.CancelledError("Cancelled during retry backoff")
            except asyncio.TimeoutError:
                continue
```

---

## 17.5 无框架最小运行时 vs 主流框架：代码级拆解与选型权衡

写完前 4 节你会发现，一个状态透明、可取消、有硬护栏和分层恢复的最小 Agent 运行时，核心控制逻辑不过两三百行代码。那么主流 Agent 框架到底省下了什么，又在调试与控制力上收了哪些「隐形税」？

Anthropic 在《Building effective agents》中明确提醒：框架能加快早期启动，但往往会引入额外抽象层，遮蔽底层提示词和模型响应，使调试变难，还容易诱使开发者在原本简单的方案上叠加不必要复杂度；建议先直接基于底层 LLM API 构建核心模式，理解其真实行为后再考虑是否引入框架 [S01]。

我们拿同一任务做一次代码级拆解（合成示例）：**检索指定目录近 24 小时日志中的报错堆栈，交叉核对配置项，输出带行号证据的根因摘要**。

在无框架 `mini-agent` 中，一次运行的执行链路只有 2-3 层调用深度：

```text
AgentHarness.run()
  -> GuardrailTracker.check_before_step()
  -> run_with_backoff(ModelAdapter.stream(messages, tool_specs))
  -> TurnBuffer 原子提交 assistant 消息
  -> _dispatch_tools() -> Environment.execute() -> 返回 ToolResult 列表
  -> GuardrailTracker.record_tool_outcome()
```

排查第 3 轮发给模型的完整内容，只需在 `ModelAdapter.stream()` 入口写一行 JSONL 日志，看到的就是字节级真实报文。

而在主流高层框架（链式执行器或声明式图框架）中，同一任务的内部调用栈通常会拉长到 10 层以上：

```text
AgentExecutor / CompiledGraph.ainvoke()
  -> CallbackManager (多层 on_chain_start / on_agent_action 回调)
  -> PromptTemplate 渲染器 (常隐式拼接内置指令或 scratchpad 占位符)
  -> OutputParser / ToolNode (反序列化为框架内部 Action 对象)
  -> StateReducer / Checkpointer (按框架规则合并共享状态字典)
  -> RunnableRetry / Fallback Wrapper -> Provider Wrapper -> 底层 HTTP SDK
```

把两条路线放到 6 个关键维度对比，权衡非常清晰：

| 对比维度 | 无框架最小运行时（`mini-agent` 路线） | 主流 Agent 框架（链式 / 图编排路线） |
| :--- | :--- | :--- |
| **控制流与调试透明度** | 调用栈浅（2-3 层），单步断点即可看清每次状态迁移与原始请求体 | 调用栈深，排障常需翻看框架源码或借助配套追踪平台还原真实报文 [S01] |
| **提示词与上下文掌控力** | 完全由业务代码显式构造，无隐藏提示词注入，便于精细裁剪与缓存优化 | 部分高层组件内置默认指令或隐式记忆拼接，版本升级可能静默改变行为 |
| **流式打断与异常定制** | 可精确实现 2 阶段取消补齐、部分失败隔离与读写并发锁 | 受限于框架暴露的生命周期钩子，非标准取消语义往往需要绕路或打补丁 |
| **起步效率与生态连接** | 需自建几百行基础设施（适配器、重试、校验、落盘） | 开箱即用，几行声明串联多厂商接口与现成工具连接器，原型验证快 [S01] |
| **复杂图编排与持久化** | 多分支汇聚、跨会话断点续跑需按需逐步补齐 | 成熟图框架常内置 Checkpointer、断点恢复与可视化状态图原语 |
| **长期演进成本** | 零第三方抽象耦合，模型原生能力升级只需改薄薄的 `model.py` | 框架演进快，易承担版本迁移与接口重构成本（具体生态以附录 C 快照为准） |

由此可以得出务实的选型原则：如果 Agent 是核心产品能力，对上下文控制、流式交互、延迟成本与故障恢复要求高，自研薄运行时是最划算的长期投资；如果是快速概念验证（PoC）或看重现成连接器与持久化图原语，可以引入框架，但只借用外围编排能力，绝不把提示词模板与原始报文观测权交成黑盒 [S01]。

### 何时不用 Agent：先问「要不要循环」，再问「用不用框架」

> **工程红线**：在动手选框架或写 `mini-agent` 之前，先回答一个更前置的问题——**这个任务真的需要自主循环的 Agent 吗？** Anthropic 与 OpenAI 的指南都强调，只有步骤难以预先写死、依赖动态中间反馈做开放式决策或处理非结构化分支时，才值得引入 Agent [S01][S02]。遇到以下 4 条红线场景，**不要使用 Agent 运行时**，请直接采用确定性替代方案：
>
> 1. **执行路径可预先穷举、步骤固定**（如「拉取日志 → 抽取字段 → 生成日报 → 推送通知」）：改用确定性代码或固定 DAG 工作流（Workflow）[S01]，仅在非结构化抽取节点调用单次带结构化输出的模型。延迟更低、成本可控，零死循环风险。
> 2. **强确定性合规、财务核算或零容忍审计路径**（如清结算、权限判权、合同金额计算）：改用规则引擎、确定性代码与数据库事务；模型最多退居外围生成草稿，写入动作必须经确定性校验或人工确认 [S02]。
> 3. **毫秒级低延迟或高并发吞吐在线主链路**（如网关路由、实时风控打分）：改用传统服务、专用小模型或离线预计算；多轮 LLM 推理往返的秒级耗时无法满足此类 SLA。
> 4. **工具含不可逆高危副作用且缺乏沙箱与审批闸门**（如删生产表、改线上配置、对外群发或资金划转）：在补齐第 18 章隔离沙箱与人工审批前，禁止交由自主循环执行 [S02]。

---

## 动手练习：从零补全 `mini-agent` 核心运行时（预计核心实验 45-60 分钟，延伸 1 小时）

本练习基于配套仓库 `ch17-start` 分支/目录，采用「全离线 Mock 验透机制 + 可选真机实测对照」两段式设计。核心实验完全离线，**零 API 费用**。

### 起始目录结构（`ch17-start`）

仓库已提供核心数据结构、脚本化 `MockModelAdapter`、模拟工具环境 `MockEnv` 与 `pytest` 夹具，你需要补全 3 个模块中的 `TODO`：

```text
ch17-start/
├── mini_agent/
│   ├── types.py / model.py / env.py / state.py   # 已提供：协议、数据结构与 Mock 实现
│   ├── guardrails.py   # TODO 1：补全 4 道硬护栏与死循环指纹窗口
│   ├── recovery.py     # TODO 2：补全 3 层异常分流与可取消抖动退避重试
│   └── runtime.py      # TODO 3 & 4：补全状态机、流式聚合、2 阶段取消与部分失败分发
└── tests/
    ├── test_guardrails.py
    ├── test_recovery.py
    └── test_runtime.py
```

### 核心实验任务（45-60 分钟｜全离线 Mock｜零费用）

1. **补全硬护栏（`mini_agent/guardrails.py`）**：实现 `check_before_step()`（拦截超步数、整次超时、Token 预算超限）与 `record_tool_outcome()`（对规范化参数与结果摘要计算指纹，拦住滑动窗口内无进展的重复调用，且不误杀「参数相同但输出已变化」的正常重试）。
2. **补全分层恢复（`mini_agent/recovery.py`）**：实现 `run_with_backoff()`，对 `RetryableError` 做带全抖动的指数退避并优先遵守 `retry_after_s`，退避期间响应 `cancel_event` 立即中止；遇到 `FatalAgentError` 立即上抛，0 次重试。
3. **补全流式聚合与取消收尾（`mini_agent/runtime.py`）**：用 `TurnBuffer` 拼接流式 `TextDelta` 与 `ToolCallDelta`，仅在 `MessageDone` 时原子提交含 `tool_calls` 的 `assistant` 消息；流中段取消时丢弃半截工具调用，仅保留已输出文本及中断标记。
4. **补全工具分发与部分失败隔离（`mini_agent/runtime.py`）**：实现 `_dispatch_tools()`，纯只读批并发、含写操作按序串行；捕获非法 JSON、Schema 校验失败、单步超时与取消信号，按原顺序返回一一配对的 `ToolResult`；接入连续格式错误计数器，超限后切入 `NEEDS_HUMAN` 或 `FAILED`。

### 验收标准（跑什么测试算过）

在 `ch17-start` 根目录运行：

```bash
pytest tests/test_guardrails.py tests/test_recovery.py tests/test_runtime.py -v
```

以下 6 组核心用例全部 `PASSED` 且无未关闭协程警告即算过关：

1. `test_normal_multi_step_loop`：多轮推理—工具调用—汇总正常收敛至 `COMPLETED`，累计 `Usage` 准确。
2. `test_partial_tool_failure_isolation`：同轮 3 个工具调用中第 2 个抛异常，其余 2 个真实结果保留，失败项折算错误 `ToolResult` 回传并最终完成任务。
3. `test_cancel_mid_stream_and_mid_tool`：分别在流式半截 JSON 与工具执行中段触发取消，状态为 `ABORTED_BY_USER`，轨迹满足全部 `tool_calls` 与 `ToolResult` 一一配对，紧接着发起下一轮追问无协议报错。
4. `test_doom_loop_and_budget_guardrail`：相同参数加相同报错触达阈值切入 `STOPPED_BY_GUARDRAIL`；同参数但输出变化**不**误杀；步数与 Token 上限正常熔断。
5. `test_retryable_backoff_no_history_pollution`：前 2 次 429 限流后第 3 次成功，断言会话轨迹中无任何 429 脏记录。
6. `test_schema_error_feedback_and_fatal_fail_fast`：单次参数错回传可操作提示并自愈；连续 3 次格式错停机；遇到 401 鉴权错误立即熔断，重试次数为 0。

### 延伸选做（预计 1 小时｜真机实测与框架轨迹对比）

1. 配置任意支持工具调用的真实模型凭证（选型与费率参考附录 C 快照），为 `mini-agent` 挂载只读工具（`list_files`、`search_text`、`read_file`），在 `sample_logs/` 目录执行「定位订单超时报错根因并给出行号证据」，将每轮原始请求/响应落盘为 `trace_mini.jsonl`。
2. 用一款主流框架挂载相同 3 个工具与用户提示词，通过 HTTP 钩子落盘底层原始报文至 `trace_framework.jsonl`。
3. 对比两份轨迹：（1）首轮系统提示词与工具声明的输入 token 差异；（2）总请求轮数与端到端耗时；（3）工具执行中途按 `Ctrl+C` 打断后，哪套实现能无报错承接下一轮追问。

### 常见卡点排查

- **退避测试耗时过长**：检查 `run_with_backoff` 是否写死了 `asyncio.sleep()` 忽略测试传入的短 `base_delay_s`，或未通过 `cancel_event.wait(timeout=...)` 等待。
- **`CancelledError` 跳过收尾**：Python 3.8 起 `asyncio.CancelledError` 继承自 `BaseException`，不会被 `except Exception:` 捕获，必须在工具包装器中显式处理并补齐 `status="cancelled"` 的 `ToolResult`。

---

## 常见误区与翻车急救

### 误区 1：用户点「停止」后，整个对话会话报 400 永久卡死

- **症状**：流式回答或调用工具中途被取消后，下一条用户消息一发出，模型 API 稳定返回 `400 Bad Request`，提示存在未匹配的 `tool_use` 或消息顺序非法。
- **根因**：流式半截 `tool_calls` 过早落盘，或工具取消时直接 `return` 跳出循环，破坏了「`tool_use` 与 `tool_result` 一一配对」不变量。
- **急救**：检查该会话末尾消息，若为未配对的带 `tool_calls` 的 `assistant` 记录，用修补脚本按 `call_id` 补齐 `status="cancelled"` 的 `tool` 结果（或确认无副作用后回滚该条），会话即可恢复。
- **预防**：强制使用 `TurnBuffer` 原子提交，模型流中段取消丢弃半截工具调用，工具阶段取消走统一补齐收尾，并将该场景固化为自动化回归测试。

### 误区 2：Agent 陷入工具死循环，一夜烧光配额

- **症状**：异步或定时任务长时间不退出，事后账单激增，轨迹显示模型连续几十轮以相同参数反复调用同一工具并拿到相同报错。
- **根因**：仅靠提示词软约束退出，未在代码层强制落定 `max_steps`、Token/费用硬上限及基于「调用签名 + 结果摘要」的死循环检测。
- **急救**：立刻在网关或密钥层设临时配额封顶止血，终止空转任务，拉取轨迹定位导致循环空转的原始报错文本。
- **预防**：在 `GuardrailTracker` 中把 4 道硬护栏设为必填项（禁止传 `None` 放空），按任务分级设预算档位，触达无进展重复阈值立刻熔断。

### 误区 3：把限流错误塞进对话历史，或对着参数格式错做网络重试

- **症状**：偶发 429 限流后模型输出偏离任务目标或编造无依据结论；或者工具参数缺必填字段，系统却卡住十几秒原地重试 4 次才报错。
- **根因**：未区分基础设施瞬态故障与模型语义失误，把 429 污染进了推理上下文，又让确定性的 Schema 校验错白跑传输层退避。
- **急救**：排查异常映射表，立刻把 429/5xx 与超时从历史写入路径剥离，并将 `JSONDecodeError` 及参数校验异常移出重试白名单。
- **预防**：落地 17.4 节 3 层异常体系，代码审查严守两条规则：传输层异常严禁写入 `ctx.messages`；喂回模型的语义错必须挂独立连续失败上限。

### 误区 4：以为「用了框架就不用懂运行时」，线上排障无从下手

- **症状**：上线后出现计划外工具调用、提示词被隐式截断或成本异常，团队翻半天框架源码和回调链仍复现不出每轮真实请求。
- **根因**：过早引入厚重抽象层，既未在底层模型出口落盘原始报文，也不了解框架默认注入的隐藏指令与历史裁剪规则 [S01]。
- **急救**：在最贴近底层 HTTP SDK 的位置加只读拦截钩子，将真实 JSON 请求与响应流原样落盘为 JSONL，绕过黑盒直接对照报文定位根因。
- **预防**：无论是否采用框架，先用 `mini-agent` 跑通基线任务并记录轮次、token 与恢复指标；引入框架时将「原始请求可观测、硬护栏显式可控」作为准入红线。

---

## 本章小结

1. **用三层契约守住解耦边界**：`Model–Harness–Environment` 隔离厂商协议、控制循环与外部工具，换模型、换沙箱与离线 Mock 测试互不牵连。
2. **用确定性状态机与 4 道硬护栏管住概率性循环**：最大步数、双重超时、基于调用与结果摘要的死循环检测以及预算上限必须由代码强制执行 [S01][S02]。
3. **守住轨迹配对不变量，流式与打断才不会留脏状态**：流式只在提交点原子落盘，工具分发隔离单点异常并分层调度读写，任意时刻取消都确保 `tool_use` 与 `tool_result` 完整配对。
4. **3 类异常分笼治理**：瞬态故障走可取消抖动退避且不污染历史，语义/格式错反馈可操作信息限次自愈 [S11]，鉴权与越界错误立即熔断或转交人工 [S02]。
5. **先判断要不要 Agent，再判断要不要框架**：固定路径用确定性工作流 [S01]，高危操作未配闸门绝不放权 [S02]，核心场景优先保持底层运行时透明可控。

至此，高阶篇的最小可控引擎 `mini-agent` 已经立住，但当前工具只是轻量级本地模拟函数。一旦引擎需要连接真实外部世界——对接标准化跨进程工具协议、把模型生成的命令关进隔离沙箱、甚至在缺乏 API 的软件里操作浏览器与桌面界面，工程复杂度与安全风险将瞬间跃升。下一章，我们立即攻克 `Environment` 这一最危险也最关键的一层：**工具协议、执行沙箱与 GUI/浏览器环境**。

---

## 本章来源

- `[S01]` Anthropic, *Building effective agents* (2024)
- `[S02]` OpenAI, *A Practical Guide to Building AI Agents* (2025)
- `[S11]` Shunyu Yao et al., *ReAct: Synergizing Reasoning and Acting in Language Models* (ICLR 2023)
