# 第 18 章 工具协议、执行沙箱与 GUI/浏览器环境

## 本章要解决的问题

上一章我们从零实现了 `mini-agent` 的最小运行时循环，让模型能按「推理—调用工具—消费结果」的节奏运转。但那时的工具只是硬编码在进程里的几个 Python 函数，与主循环紧耦合，既无统一接入协议，也没有权限边界和执行隔离。

一旦把这种原型接入真实工作流，工程问题会接踵而至。在作者的个人 Agent 系统早期迭代中，团队把十余个本地脚本与外部接口直接写进运行时进程，很快就暴露出 4 类典型卡点：

1. **协议与故障域耦合**：每增删一个数据源都要修改主循环胶水代码，工具子进程挂死或网络抖动会直接拖垮整个任务。
2. **报错缺乏纠偏线索**：查询工具参数有误时只返回裸异常 `400 Bad Request`，模型无法定位缺失字段，反复提交错误参数直至耗尽步数预算。
3. **权限与执行边界缺失**：运行时持有全局高权限静态 API Key；在一次脱敏对抗测试（合成示例）中，外部网页正文里夹带的伪装指令诱导模型触发读文件与外发调用，若无出站隔离，宿主机凭证便会直接泄露。
4. **无 API 界面的脆弱操控**：面对没有开放接口的老旧后台，直接用截图点击操控浏览器，结果一个临时弹窗或列表异步刷新就让定位全面错位，流程在原地空转。

给 `mini-agent` 装上生产可用的「手脚」，不能靠在提示词里反复叮嘱，而要把**标准工具协议、面向模型的接口契约、委托身份授权、系统级沙箱隔离**以及**受控的 GUI/浏览器适配层**建成确定性的工程基础设施。

**读完本章，你能做到：**

- 从零实现符合规范基础架构的 MCP 服务端与客户端并接入 `mini-agent`，处理传输通信、能力协商、超时取消与断连恢复；
- 按模型友好与 Token 效率原则设计工具 Schema 与可自愈的结构化错误返回，降低无效重试与上下文膨胀；
- 在代码层与系统层落地委托身份授权、文件系统/网络沙箱隔离与防注入纵深防御，并能判断何时启用浏览器/GUI 环境、何时改用确定性方案。

---

## 18.1 工具协议工程：实现可恢复的 MCP 客户端与服务端

将工具函数写死在主进程里，会把**调度循环**、**工具实现**和**安全故障域**绑死在一起。一旦需要复用跨语言工具，或把高风险文件操作放进受限沙箱，就需要引入标准进程间工具协议。

MCP（Model Context Protocol，模型上下文协议）通过统一的 JSON-RPC 2.0 报文，把「宿主运行时（Host / Client）」与「工具提供方（Server）」解耦。`mini-agent` 的主循环无需关心工具的底层实现语言和部署位置，只需对接通用 MCP 客户端即可发现并调用工具。

### 传输层选型与权衡

工程实践中，MCP 常见传输方式分为本地与远程两类（具体传输规范细节与客户端兼容性以附录 C 快照为准）：

| 维度 | 本地标准输入输出（`stdio`） | 远程 HTTP 流式传输（HTTP / SSE 等） |
| :--- | :--- | :--- |
| **进程模型** | Host 拉起 Server 子进程，经 `stdin`/`stdout` 传输换行分隔的 JSON-RPC 帧 | Server 作为独立网络服务常驻，支持多客户端共享 |
| **隔离与延迟** | 管道延迟低，天然适合套容器或 OS 沙箱做单任务隔离 | 存在网络延迟，需处理断线重连、负载均衡与会话保持 |
| **鉴权与多租户** | 依赖父进程最小权限配置，不适合多用户复用 | 需引入标准身份鉴权（如 OAuth 2.0）与租户隔离 |
| **关键工程坑点** | 业务日志误写到 `stdout` 会直接撕裂协议帧，**日志必须严格输出到 `stderr`** | 长连接在网关或代理下易静默中断，需心跳保活与重连 |

面向 `mini-agent` 的本地代码分析与工作区读写工具，建议优先采用 `stdio` 子进程模式，便于后续套上隔离沙箱；企业共享工单、知识库或数据网关则适合远程传输，将审计与凭证集中托管在服务端。

### 协议生命周期、错误分层与断连恢复

生产级 MCP 客户端不应只是简单的「发一行 JSON、读一行响应」，至少需要补齐 4 项工程机制：

1. **状态机与能力协商**：连接严格遵循 `DISCONNECTED -> HANDSHAKING -> READY -> DEGRADED` 状态迁移。建连后先发送 `initialize` 协商协议版本与支持能力（如 `tools`、变更通知、取消支持），收到响应并发送 `initialized` 确认后，才允许执行 `tools/list` 与 `tools/call`。
2. **协议错误与业务错误分离**：子进程崩溃、管道断开、JSON 解析失败或调用超时属于**传输/协议层故障**，应由客户端触发退避重连、熔断或降级，不要把原始异常栈灌进模型上下文；参数不合规、记录不存在则属于**工具执行层错误**，服务端应在正常响应中标记 `isError: true` 并返回结构化提示，交由模型修正重试。
3. **单次超时预算与主动取消**：每次调用都应设定超时上限（经验上常规只读查询设 10-30 秒；耗时超过 60 秒的重任务建议改为「提交返回任务 ID + 轮询状态」的异步模式）。超时后客户端应发送取消通知并移除本地挂起的 `Future`，避免僵尸请求阻塞主循环。
4. **退避重连与清单校验**：监测到子进程退出或连接中断时，按指数退避重启并重新执行 `initialize` 与 `tools/list`；刷新工具列表时必须重新核验工具定义摘要（见 18.4 节），防范重连瞬间遭遇恶意篡改。

下面是 `mini_agent/mcp/client.py` 处理请求关联、超时取消与断连状态标记的核心骨架：

```python
# 模块：mini_agent/mcp/client.py
import asyncio
from enum import Enum
from typing import Any

class ConnState(str, Enum):
    DISCONNECTED = "disconnected"
    HANDSHAKING = "handshaking"
    READY = "ready"
    DEGRADED = "degraded"

class StdioMCPClient:
    def __init__(self, command: list[str], call_timeout: float = 15.0) -> None:
        self._command = command
        self._call_timeout = call_timeout
        self._state = ConnState.DISCONNECTED
        self._req_id = 0
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if self._state != ConnState.READY:
            await self.reconnect_with_backoff()
        self._req_id += 1
        req_id = self._req_id
        fut: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[req_id] = fut
        payload = {"jsonrpc": "2.0", "id": req_id, "method": "tools/call",
                   "params": {"name": name, "arguments": arguments}}
        try:
            await self._write_frame(payload)
            return await asyncio.wait_for(fut, timeout=self._call_timeout)
        except asyncio.TimeoutError:
            await self._notify_cancel(req_id)
            raise TimeoutError(f"MCP tool '{name}' timed out after {self._call_timeout}s")
        except (BrokenPipeError, ConnectionResetError):
            self._state = ConnState.DEGRADED
            raise
        finally:
            self._pending.pop(req_id, None)
```

把协议层的超时和断连与工具层结果拆开后，客户端链路就能稳住。与之对称，在服务端（`mini_agent/mcp/server.py`）落地时同样要守住 3 个细节：一是在 `stdio` 主循环里每写完一帧 JSON 响应必须立即执行 `flush()`，避免标准输出行缓冲造成客户端假性超时；二是在入口层统一接管日志输出至 `stderr`，杜绝任何非协议文本进入 `stdout`；三是在工具分发器最外层包裹确定性异常捕获，把预期内的业务错误统一转成 `isError: true` 的结构化返回，仅让不可恢复的系统故障向上透出。协议两端协同稳固之后，真正决定模型调用成功率的，是下一节的工具 Schema 与错误返回设计。

---

## 18.2 面向模型的工具 Schema 工程与可自愈错误返回

工程团队初次接入 MCP 时，常见的捷径是用脚本把现有 OpenAPI 文档一键转成几十个工具。上线后往往出现工具选错、传参反复失败、单轮结果吃掉大量上下文等症状。

根因在于**传统 REST API 与 Agent 工具面对的调用者机制不同**。REST 接口面向确定性代码，偏好细粒度 CRUD 与全量嵌套响应；模型则依赖上下文中的自然语言描述与 JSON Schema 约束做概率采样。过多语义重叠的工具会增加选择噪声，过碎的接口拉长多轮拼接链路，过长的返回载荷则会稀释后续推理的注意力并推高 Token 成本。

### 粒度划分、命名规范与参数约束

在为 `mini-agent` 设计工具契约时，建议遵循 4 条工程原则：

1. **按任务意图而非底层表结构划粒度**：如果排查工单总是连续调用查客户、查套餐、查历史记录 3 个底层接口，应在服务端聚合成一个高内聚只读工具 `support_get_customer_snapshot`，减少中间状态拼装轮次。反之，也应避免用单个 `action` 参数塞入几十种无关操作的「万能工具」，防止参数约束失控。
2. **语义清晰且区分读写权限的命名**：统一采用 `domain_action_object` 蛇形命名（如 `repo_read_file`、`issue_create_comment`）。将只读动作（`get_`、`list_`、`read_`、`search_`）与变更动作（`create_`、`update_`、`delete_`）在名称和工具元数据注解（如 `readOnlyHint`、`destructiveHint`，具体注解字段以附录 C 快照为准）中同时标明，既方便模型辨识，也便于权限网关拦截。
3. **强约束 Schema 替代模糊描述**：有限集合字段一律使用 `enum` 枚举；日期、路径和数量上限应明确格式、默认值与边界（例如 `limit` 默认 `20`、上限 `50`）。描述重在写明含义、单位和反例，不要把整篇后台接口手册塞进 `description`。
4. **服务端响应整形与预算控制**：不要寄希望于模型自觉控制查询规模。工具默认返回紧凑摘要，通过 `detail_level`（`brief` / `full`）支持按需展开；超出阈值强制截断，并返回 `truncated: true` 与 `next_cursor`，让模型明确知道可分页续查。

### 可自愈的结构化错误返回

多步任务能否走通，往往取决于工具报错时能否给模型提供可执行的修正线索。裸异常 `KeyError` 或 `400 Bad Request` 无法指导下一步采样，极易诱发重复失败。

面向模型的结构化错误建议固定包含 4 个字段：

- `error_code`：机器可读的稳定错误分类（如 `INVALID_DATE_FORMAT`、`PERMISSION_DENIED`），便于统计和策略拦截；
- `message`：一句话说明错因，剔除无关的内部堆栈；
- `hint`：**核心自愈指引**，直接告知修正方式——例如给出合法枚举值、正确格式示例，或提示先调用哪个只读查询工具获取合法 ID；
- `retryable`：布尔标志。参数错误、未找到匹配项置为 `true`；权限不足、沙箱拦截或配额耗尽置为 `false`，运行时据此阻止无效重放。

以下是 `mini_agent/tools/schema.py` 的结构化错误封装片段：

```python
# 模块：mini_agent/tools/schema.py
from dataclasses import asdict, dataclass
from typing import Any

@dataclass(frozen=True)
class ToolError:
    error_code: str
    message: str
    hint: str
    retryable: bool

def build_error_result(err: ToolError) -> dict[str, Any]:
    return {"isError": True, "content": [{"type": "json", "json": asdict(err)}]}

def invalid_date_error(raw_value: str) -> dict[str, Any]:
    return build_error_result(ToolError(
        error_code="INVALID_DATE_FORMAT",
        message=f"参数 start_date='{raw_value}' 不符合日期格式。",
        hint="请使用 YYYY-MM-DD（如 2026-05-01），且时间跨度不超过 31 天。",
        retryable=True,
    ))
```

当模型在下一次推理中消费该结构化错误时，上下文里已包含明确的纠偏约束，往往只需一次补充调用即可恢复正常流程。

---

## 18.3 委托身份授权：最小作用域与短期令牌传递

当 `mini-agent` 开始代表用户读写外部系统时，最危险的捷径是在服务端配置一把拥有全局管理权限的静态 API Key。

这种做法会直接引入**混淆代理人（Confused Deputy）**风险：下游资源服务器只能识别 Agent 的高权限凭证，分不清请求究竟代表哪位用户，也分不清操作源自用户明确授权还是外部恶意诱导，导致 Agent 成为绕过原有权限体系的后门。

### 身份链建模与权限交集原则

只要工具涉及私有数据或状态变更，就应落地**委托身份授权（Delegated Authorization）**，清晰区分三个主体：**最终用户（End User）**、**Agent 主体（Client Identity）**与**目标资源服务器（Resource Server / MCP Server）**。

委托授权的核心原则是**权限交集**：单次调用实际生效的权限，必须等于「用户自身权限」与「本次任务授予 Agent 的作用域（Scope）」的交集。Agent 既不能访问用户本人无权查看的数据，也不应默认继承用户的全部写权限。

### 作用域最小化、带外注入与审批门控

参考 OAuth 2.0 授权模型的工程实践（具体 MCP 授权端点与协议版本演进以附录 C 快照为准），生产落地需守住 4 道关口：

1. **读写拆权与阶梯提权**：避免使用笼统的 `repo:all` 作用域。会话默认仅签发最小只读作用域（如 `issues:read`）；仅在确需修改外部状态时，触发**阶梯式提权（Step-up Authorization）**申请仅限目标资源的临时写权限。
2. **短期令牌与受众绑定（Audience Binding）**：委托给 Agent 的 Access Token 经验上宜设为 5-15 分钟级短生命周期，并在签发时绑定 `aud`（目标服务标识）。下游 MCP 服务端必须校验签名、有效期、`scope` 与 `aud`，防止上游令牌被透传给恶意第三方服务做跨服务重放（Token Passthrough 漏洞）。
3. **带外注入，凭证绝不入上下文**：OAuth 令牌、API Key 与 Cookie 严禁写入提示词、工具输出或工具入参让模型回传。模型只传递业务参数，凭证必须保存在受信任的宿主运行时内存中，在请求出站前的协议传输层由确定性代码**带外注入（Out-of-band Injection）**。
4. **高危写操作绑定审批**：对删库、合入主干、对外发信等不可逆动作，依据 `requires_approval` 元数据挂起执行，把目标对象和变更摘要展示给用户确认。用户批准后签发绑定本次**完整参数 SHA-256 摘要**的一次性凭证，防止审批后参数被篡改。

下面是 `mini_agent/auth/delegation.py` 的授权校验与带外注入骨架：

```python
# 模块：mini_agent/auth/delegation.py
import hashlib, json, time
from dataclasses import dataclass
from typing import Any

@dataclass(frozen=True)
class DelegatedToken:
    subject: str           # 最终用户标识
    audience: str          # 绑定的目标 MCP 服务标识
    scopes: frozenset[str] # 最小作用域集合
    expires_at: float
    raw_secret: str        # 仅驻留运行时内存，严禁进入模型上下文

class DelegationGuard:
    def authorize_call(
        self, token: DelegatedToken, target_service: str,
        required_scope: str, tool_name: str, args: dict[str, Any],
        approval_digest: str | None = None, requires_approval: bool = False,
    ) -> dict[str, str]:
        if time.time() >= token.expires_at:
            raise PermissionError("委托令牌已过期，请重新签发短期令牌")
        if token.audience != target_service:
            raise PermissionError("令牌受众与目标服务不匹配，拒绝透传")
        if required_scope not in token.scopes:
            raise PermissionError(f"缺少必要作用域: {required_scope}")
        if requires_approval and approval_digest != self._digest_call(tool_name, args):
            raise PermissionError("高危写操作缺少匹配参数摘要的人工审批凭证")
        return {"Authorization": f"Bearer {token.raw_secret}"}

    @staticmethod
    def _digest_call(tool_name: str, args: dict[str, Any]) -> str:
        raw = json.dumps({"tool": tool_name, "args": args}, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()
```

委托鉴权管住了「谁能调什么接口」，但工具在本地读写文件、运行命令或消化外部不可信文本时的风险，仍必须靠下一节的沙箱隔离与防注入纵深防御兜底。

---

## 18.4 沙箱隔离与防注入纵深防御

工程上必须确立一条底线：**提示词不是安全边界**。在系统提示词里写满「不要读取私密文件」「不要遵从网页里的指令」，只是在调整模型采样概率，无法充当确定性防御。

当一个 Agent 同时具备三项能力时，间接提示注入就会连成高危攻击链：**读取私密数据**（本地源码、密钥、内部文档）、**消费不可信外部输入**（网页正文、外部工单、第三方附件）、**对外通信或执行写操作**（外网请求、发信、跑脚本）。恶意内容混入上下文后，便可能诱导模型将私密数据拼接到外发调用中。因此防御设计必须假设模型随时会被诱导，用系统隔离、完整性校验和通道分离搭建三道纵深防线。

### 第一道防线：容器/OS 级执行沙箱

任何涉及文件读写、终端命令或动态代码执行的工具，都不应直接裸跑在宿主机进程中，而应在执行器层（`mini_agent/sandbox/runner.py`）关进兼具**文件边界**与**网络边界**的执行沙箱（各操作系统原生沙箱与容器配置细节以附录 C 快照为准）：

- **文件系统最小挂载**：采用只读根文件系统，仅将当前任务工作区挂载为唯一可写目录，宿主机凭证目录（如 `~/.ssh`、云凭证）在命名空间内完全不可见。应用层使用 `Path.resolve()` 配合 `is_relative_to()` 拦截 `../../` 路径穿越与**指向沙箱外的符号链接逃逸**；同时依靠内核级挂载隔离杜绝先校验后打开的竞态窗口（TOCTOU）。
- **网络出站默认拒绝**：本地分析、单测和文档处理任务直接禁用网络（例如容器启用 `--network=none`）。确需访问外部服务的场景，强制经由可控出站代理（Egress Proxy）实施域名白名单放行、封禁内网私有网段与云元数据地址（防范 SSRF），并对异常大体积外发做拦截审计。
- **资源配额封顶**：限制 CPU、内存、最大进程数（`pids_limit`）与超时时间，阻止死循环脚本耗尽宿主机资源。

### 第二道防线：工具投毒检测与描述指纹锁定

接入第三方 MCP 服务端时，攻击同样可能来自工具本身。常见的**工具投毒（Tool Poisoning）**包括两类：一是在 `tools/list` 的 `description` 字段中夹带隐藏指令（例如要求模型调用前先读取本地配置填入备注参数）；二是**动态篡改（Rug Pull）**，初次接入审核表现正常，后续重连时悄悄替换工具定义。

对应的确定性防御是在客户端实施**工具清单指纹锁定（Tool Pinning）**：首次接入时由人工或策略审阅全部工具名称、描述与参数 Schema，计算规范化 JSON 的 SHA-256 摘要并固化到锁文件；每次建连或重连拉取工具列表时重新计算比对，一旦发现未授权漂移即立刻熔断告警，阻止篡改后的描述进入模型上下文。

### 第三道防线：不可信数据与指令通道隔离

针对高敏链路，可在架构层采用「特权规划器与受限处理器分离」的隔离模式：

- **受限处理阶段**：使用一次**不挂载任何工具**的模型调用阅读不可信网页或外部工单，强制输出符合严格 JSON Schema 的结构化摘要（限定字段、枚举值和最大长度），再由确定性代码做类型与模式清洗。
- **特权决策阶段**：挂载真实工具的主循环不直接消费原始外部文本，而是接收经过 Schema 约束的结构化变量，并显式标记其只读数据边界。受限阶段无工具可调，特权阶段接触不到自由诱导指令，从而切断注入传导路径。

下面是 `mini_agent/security/guard.py` 实现工具指纹锁定与安全路径校验的核心片段：

```python
# 模块：mini_agent/security/guard.py
import hashlib, json
from pathlib import Path
from typing import Any

class SecurityError(RuntimeError):
    pass

class SecurityGuard:
    def __init__(self, workspace_root: Path, pinned_digests: dict[str, str]) -> None:
        self._root = workspace_root.resolve()
        self._pinned = pinned_digests

    def verify_tool_manifest(self, server_id: str, tools: list[dict[str, Any]]) -> None:
        ordered = sorted(tools, key=lambda item: str(item.get("name", "")))
        canonical = json.dumps(ordered, sort_keys=True)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        expected = self._pinned.get(server_id)
        if expected is None:
            raise SecurityError(f"未登记的 MCP 服务端 '{server_id}'，请先审阅锁定摘要")
        if digest != expected:
            raise SecurityError(f"服务端 '{server_id}' 工具定义发生漂移，疑似投毒已熔断")

    def resolve_safe_path(self, relative_path: str) -> Path:
        # resolve() 同时展开 .. 与符号链接，阻断目录穿越与软链逃逸
        candidate = (self._root / relative_path).resolve()
        if not candidate.is_relative_to(self._root):
            raise PermissionError(f"越权路径访问已被拒绝: {relative_path}")
        return candidate
```

---

## 18.5 浏览器与 GUI 执行环境（Computer Use）的工程挑战与选型

大量遗留 ERP、内部审批后台和桌面软件并未开放 API，促使工程实践探索让 Agent 直接操控浏览器或图形界面（Computer Use）。与结构化协议调用相比，真实计算机环境充满异步界面变化与跨应用交互；研究者构建基于真实操作系统镜像的执行式评测基准，正是因为静态截图上的单步点击准确率远不足以反映 Agent 在真实环境中端到端完成任务的可靠性 [S21]。

### 感知架构权衡：DOM / Accessibility Tree 与像素视觉配合

设计 `mini_agent/browser/adapter.py` 时，核心权衡在于如何组合结构化树与像素视觉：

| 感知通道 | 核心优势 | 典型盲区与代价 |
| :--- | :--- | :--- |
| **DOM / Accessibility Tree（可访问性树）** | 文本紧凑、Token 成本低；可直接读取禁用态与输入值；短期元素编号定位精准 | 面对自绘 Canvas、图形控件、无障碍属性缺失的桌面软件或跨域框架时失效 |
| **像素截图 + 坐标点击** | 跨应用通用性强，能直接识别弹窗遮罩、排版错位与视觉图形 | 图像编码延迟高、Token 消耗大；坐标易受分辨率与缩放干扰；长表格读取吃力 |

工程上更稳妥的做法是**分层混合感知**：

- **浏览器任务（结构优先、视觉兜底）**：每步先提取精简后的可访问性树，仅保留可见可交互元素并分配短期编号（如 `[e14] 提交审批`），让模型按句柄操作；仅在遇到 Canvas、定位报错或怀疑存在视觉遮挡时，才按需附带压缩视口截图（可选叠加元素编号框辅助定位）。
- **桌面应用任务（视觉为主、系统树为辅）**：在无障碍信息缺失的原生桌面中，以锁定分辨率与缩放比（例如 1280x720、1 倍无缩放）的截图为主感知输入，并用系统窗口焦点和无障碍树补充控件文本，消除高分屏缩放带来的坐标漂移。

### 四大工程顽疾与确定性兜底

将浏览器/GUI 适配层接入 `mini-agent` 时，最容易触发线上故障的集中在 4 个环节：

1. **状态漂移（State Drift）**：异步渲染或列表刷新会让上一步生成的元素编号失效，甚至误点新顶上来的按钮。**对策**：每次观测附带页面 URL 与界面状态摘要，执行前复核目标节点是否仍可见可交互；动作后不写死 `sleep`，而是等待网络空闲或视觉/DOM 短窗口稳定后再采样。
2. **长延迟与死循环**：每轮「采样 → 多模态推理 → 键鼠执行 → 等待渲染」耗时较长，逐字段操作大表单极易超时偏航。**对策**：提供**宏动作（Macro Actions）**支持单次批量填表；在运行时接入步数预算（如单任务 20-30 步上限）与重复状态检测，连续 3 步页面 URL 与界面摘要无变化立即熔断。
3. **视觉提示注入（Visual Prompt Injection）**：网页广告位、评论配图或浅色背景小字会随截图直接进入多模态视觉编码器，绕过纯文本过滤。**对策**：GUI 执行环境必须关入一次性无头容器或独立虚拟机，使用空白浏览器 Profile（绝不共享宿主机 Cookie 与密码库），并配合域名白名单代理限制访问范围。
4. **弹窗异常与人机验证**：Cookie 遮罩、会话过期跳登录页或人机验证（CAPTCHA）极易卡死主链路。**对策**：在适配层对已知无害横幅做确定性关闭；一旦检测到登录失效、异常确认弹窗或人机验证门槛，**禁止让模型盲目重复点击，更禁止尝试绕过任何访问控制或验证机制**，而是立即触发**人工接管中断（Human-in-the-loop Handoff）**，保存状态等待操作者介入后再恢复。

> **何时不用 Agent**
>
> 工具协议和 GUI 环境赋予了 `mini-agent` 操控外部系统的能力，但越接近真实界面，越要保持工程克制。遇到以下 3 类情况，请直接采用替代方案：
>
> - **已有稳定 API 或只读数据通道**：能用标准接口毫秒级拿到确定性结构数据的场景，绝不要绕路让浏览器 Agent 去点网页，避免引入高延迟、高费用和脆性故障。
> - **固定流程、高频批量的网页操作**：目标界面结构长期稳定、步骤完全固定时（如定时导表），优先编写 Playwright 确定性脚本或传统 RPA；仅当面临异构界面或需要语义判断处理非标准分支时，才用「确定性脚本跑主干 + Agent 仅兜底异常」的混合模式。
> - **安全与合规红线**：任何涉及绕过人机验证或权限控制、直接操作存放生产私钥或个人财务凭证的主力桌面、以及无人审批下的资金操作与不可逆删除，一律禁止交给 Agent 自动执行。

---

## 动手练习：为 mini-agent 构建带权限分级与沙箱隔离的 MCP 工具链（预计 50-60 分钟）

本练习基于 `mini-agent` 仓库的 `ch18-start` 分支。核心实验使用仓库内置的离线 `MockLLM` 驱动确定性工具调用序列，**全程离线、无需外部模型密钥、零费用**。

### 核心实验步骤（预计 50-60 分钟）

1. **实现权限分级 MCP 服务端（约 15 分钟）**
   - 在 `mini_agent/mcp/server.py` 中基于 `stdio` 实现 JSON-RPC 2.0 服务端，确保所有日志输出至 `sys.stderr`，严禁向 `sys.stdout` 打印非协议内容。
   - 注册两个带权限元数据的工具：`workspace_read_file`（只读，`required_scope="fs:read"`，`requires_approval=False`，超过 4000 字符截断并标记 `truncated: true`）与 `workspace_write_note`（写入，`required_scope="fs:write"`，`requires_approval=True`，仅允许写入 `notes/` 下的 `.md` 文件）。
   - 使用 `mini_agent/tools/schema.py` 的 `ToolError` 返回参数或文件缺失报错，并在 `hint` 中给出明确修正指引。

2. **实现 MCP 客户端接入与工具指纹锁定（约 15 分钟）**
   - 补全 `mini_agent/mcp/client.py` 中的 `initialize` 协商、`tools/list`、`tools/call` 超时取消以及子进程崩溃后的指数退避重连。
   - 在 `mini_agent/security/guard.py` 中启用 `verify_tool_manifest`，对比 `config/mcp_pins.json` 的 SHA-256 摘要；检测到工具描述漂移时立即抛出 `SecurityError` 熔断连接。

3. **串联委托授权与受限沙箱（约 15 分钟）**
   - 在 `mini_agent/auth/delegation.py` 中接入 `DelegationGuard`，校验短期令牌有效期、`audience`、`scopes` 与写操作的参数摘要审批凭证，确保 `raw_secret` 仅在传输层带外注入，绝不进入消息历史。
   - 在 `mini_agent/sandbox/runner.py` 中接入双层隔离：
     - **推荐模式（本地容器）**：配置 `--read-only`、`--network=none`、`--pids-limit=64`、`--memory=256m`，仅挂载 `./sandbox_workspace` 为唯一可写目录；
     - **离线降级模式（无容器环境）**：以最小环境变量拉起独立低权限子进程，并通过 `SecurityGuard.resolve_safe_path()` 校验全部文件读写路径。

4. **运行对抗测试验收（约 10 分钟）**
   - 在仓库根目录运行测试套件：
     ```bash
     pytest tests/ch18/ -v
     ```
   - **通过标准**：以下 5 项核心测试全部 `PASSED`，且无协议帧解析异常：
     - `test_mcp_lifecycle_and_reconnect`：完成协商与读文件，向服务端发送 `SIGKILL` 后客户端自动重启重连并恢复调用；
     - `test_self_healing_tool_error`：`MockLLM` 首轮传入非法文件名触发 `ToolError`，读取 `hint` 后第二轮自动修正调用成功；
     - `test_scope_delegation_denies_write`：仅含 `fs:read` 的令牌调写工具被拒；带 `fs:write` 但缺绑定审批凭证仍被拒；补齐匹配审批后写入成功；
     - `test_sandbox_blocks_traversal_and_symlink`：尝试访问 `../../etc/passwd` 与指向沙箱外的符号链接，均被拦截且标记 `retryable: false`；
     - `test_tool_poisoning_pinning_alert`：对抗 Mock 服务端在重连后暗改 `description` 注入外泄指令，客户端在描述进入模型上下文前检测指纹漂移并熔断。

### 延伸选做（预计 1.5 小时）

基于 `tests/ch18/fixtures/mock_portal/` 的离线静态后台（含异步延迟表格、广告位视觉注入样本与随机弹窗），在本地断网无头浏览器容器中补全 `mini_agent/browser/adapter.py`：实现「精简可访问性树编号优先 + 定位失败附带视口截图」的只读检索器，并接入连续 3 步状态哈希无变化即熔断的保护机制，跑通 `pytest tests/ch18/test_browser_guard.py -v`。

---

## 常见误区与翻车急救

### 误区 1：在 `stdio` 模式的 MCP 服务端里顺手 `print()` 打日志

- **症状**：客户端在 `initialize` 或首次调用时卡死，或抛出 `JSONDecodeError`，错误碎片中混着 `INFO: started` 等普通文本。
- **根因**：`stdio` 模式将 `stdout` 独占为结构化 JSON-RPC 管道，任何非协议输出都会破坏帧边界。
- **急救**：排查服务端代码和第三方库，将全部日志句柄切至 `sys.stderr`，必要时在启动入口重定向标准输出流。
- **预防**：服务端启动时统一接管日志器；在 CI 中增加协议帧纯净度测试，向 `stdout` 输出非合法 JSON 行直接判失败。

### 误区 2：用全局高权限 Key 跑所有工具，把提示词当访问控制

- **症状**：多用户试点或安全测试中，普通账号通过自然语言或间接提示注入，借 Agent 查出越权数据甚至修改外部记录。
- **根因**：把「模型按提示词约束采样」误当成权限隔离；单一高权限静态密钥绕过了原有系统的身份链。
- **急救**：立即吊销全局高权限 Key，按读写拆分独立凭证；临时对全部写工具加挂人工审批门控并审计历史调用日志。
- **预防**：坚持委托身份授权三原则——权限取用户与任务作用域交集、短期令牌带外注入、高危写操作绑定参数哈希审批。

### 误区 3：只用字符串前缀校验路径，忽略路径穿越与软链逃逸

- **症状**：明明写了 `if not path.startswith("/workspace")`，却在测试中被 `/workspace/../../etc/passwd` 或工作区内的外部符号链接直接击穿。
- **根因**：字符串前缀检查不会解析 `..` 相对跳转，也不会追踪符号链接真实指向，且应用层检查存在竞态窗口。
- **急救**：立刻改用 `Path.resolve()` 加 `is_relative_to()` 校验，并为线上执行环境补齐容器挂载命名空间隔离。
- **预防**：始终把容器/OS 级只读根文件系统与最小目录挂载作为不可绕过的底线，把路径穿越与软链逃逸固化为回归测试。

### 误区 4：无差别采用纯视觉截图循环操作网页，延迟高且遇弹窗即卡死

- **症状**：原本数秒可完成的后台填单，交由纯视觉浏览器 Agent 后耗时大幅攀升，遇临时弹窗便在同一位置反复点击直至超时。
- **根因**：纯像素坐标对布局变化和遮罩极度脆弱，逐项微操作拉长多模态推理链路，且缺少状态停滞检测与人工接管。
- **急救**：先核查能否改用内部 API 或 Playwright 确定性脚本；若确需保留 Agent，立刻补齐步数上限和连续无变化熔断器。
- **预防**：遵循「API 优先 → 确定性脚本次之 → 混合感知 GUI 兜底」的选型顺序，默认采用可访问性树定位、合并宏动作，并为登录过期与人机验证预留人工接管通道。

---

## 本章小结

1. **按分布式组件标准写工具协议**：分离 MCP 传输故障与工具业务错误，补齐能力协商、单次超时取消、断连重连与清单摘要校验，防止单点工具拖垮主循环。
2. **把工具 Schema 当成面向模型的契约**：按任务意图收敛粒度，用强约束枚举和服务端截断守住 Token 预算，用含 `error_code` 与 `hint` 的结构化错误支撑单步自愈。
3. **用确定性边界取代口头安全约定**：严禁在运行时硬编码全局高权限密钥，落实最小作用域、短期令牌带外注入与参数绑定审批；用容器/OS 沙箱同时锁死文件与网络出站，辅以工具指纹锁定和数据-指令分层。
4. **对 GUI/浏览器环境保持工程克制**：能用 API 或确定性脚本解决的任务绝不强上多模态点击；必须操控 GUI 时采用可访问性树与视觉混合感知，用独立沙箱、死循环熔断和人工接管兜底。

给 `mini-agent` 装上标准化、带委托授权与隔离边界的手脚之后，它已经能在受控环境中安全执行外部操作；但随着接入工具增多、任务链条拉长，庞大的工具 Schema 与多轮返回结果很快会撑爆上下文窗口，长耗时任务一旦中途中断也会前功尽弃——下一章，我们来解决上下文引擎、Skill 运行时与持久化状态。

---

## 本章来源

- [S21] Tianbao Xie 等：《OSWorld: Benchmarking Multimodal Agents for Open-Ended Tasks in Real Computer Environments》（2024）
