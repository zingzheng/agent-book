# mini-agent：《驾驭 Agent》高阶篇配套参考仓库

极简、零第三方运行时依赖、离线 Mock 回放的 Agent 系统教学实现。Python 3.11+（代码同时兼容 3.8+ 语法子集），无需 API Key 即可跑通全部测试。

## 运行测试

```bash
python3 -m unittest discover -s tests -v   # 标准库, 无需安装
python3 -m pytest -q                        # 若已安装 pytest, 同样可跑
```

## 模块与章节映射

| 模块 | 内容 | 对应章节 |
|---|---|---|
| `mini_agent/types.py` `model.py` | 消息/工具调用类型、模型协议、MockModel 回放 | 第 17 章 |
| `mini_agent/runtime.py` | 循环状态机、步数/token 护栏、重复检测、取消、错误分层恢复 | 第 17 章 |
| `mini_agent/tools.py` `sandbox.py` | 工具注册表、参数校验、权限分级、文件沙箱 | 第 18 章 |
| `mini_agent/context.py` `skills.py` `checkpoint.py` | 上下文预算与裁剪、工具输出落盘、Skill 渐进加载、检查点续跑 | 第 19 章 |
| `mini_agent/memory.py` | 文件化记忆、纯 Python BM25 混合检索基础 | 第 20 章 |
| `mini_agent/orchestrator.py` | 主控拆解、并行子任务、交接包、全局预算/超时 | 第 21 章 |
| `mini_agent/evals.py` | 版本化用例、确定性评分、pass^k、回归 diff | 第 22 章 |
| `mini_agent/tracing.py` `guard.py` | Span 追踪与回放、预算熔断、幂等、熔断器 | 第 23 章 |

## 设计原则

- 反框架崇拜：每个机制都用最少的代码显式实现，方便对照框架看清它封装了什么。
- 离线优先：MockModel 按脚本回放模型响应，控制流、沙箱、续跑、评测全部零费用可复现。
- 安全默认：工具默认只读，写权限显式开启；沙箱拦截路径穿越与符号链接逃逸。
