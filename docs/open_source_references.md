# 开源架构参考

检查日期：2026-12-04。仅参考上游公开文档/仓库架构；未复制代码，也未将这些项目作为依赖。版本/许可证应在项目发布前再次按上游锁定版本核验。

| 项目 | 任务模型 | 执行机制 | 评分与日志 | 本项目借鉴/实现 | 未采用 |
|---|---|---|---|---|---|
| [τ²-bench](https://github.com/sierra-research/tau2-bench) | 业务任务、用户、工具和环境状态 | 多轮交互、可重复模拟 | 通过最终数据库状态/断言评分，保存轨迹 | `TestCase.expected_state` 以状态验收优先，业务模拟环境待 Harness 模块实现 | 不复刻完整模拟器、用户 LLM 或数据库哈希环境 |
| [Inspect AI](https://inspect.aisi.org.uk/tasks) | Task = Dataset + Solver + Scorer | 批量任务/求解器执行 | scorer 可独立，EvalLog 可检查和重评分 | 将 benchmark 数据、未来 adapter/runner 与 evaluator 分层 | 不引入整个框架为依赖，核心评分保持可读 |
| [Promptfoo](https://www.promptfoo.dev/docs/configuration/expected-outputs/) | 配置化测试与 providers | CLI 执行、CI 集成 | 每例 assertions、比较与结果存储 | case 级预期与失败即时报错；后续接回归命令 | 不引入 Node 工具链或替换业务状态 scorer |
| [BFCL](https://github.com/ShishirPatil/gorilla/tree/main/berkeley-function-call-leaderboard) | 函数调用任务 | 多轮与 no-tool 样例 | 工具选择及参数准确性 | 预期工具及参数字段；实现时分别计分 | 不引入庞大公开数据集 |
| [SWE-bench](https://github.com/SWE-bench/SWE-bench) | 数据集绑定任务和测试条件 | 隔离环境执行 | 以测试/最终状态验证 | 可复现输入、状态验证理念 | 不运行其大规模容器任务 |
| [lm-evaluation-harness](https://github.com/EleutherAI/lm-evaluation-harness) / [OpenCompass](https://github.com/open-compass/opencompass) | 通用模型任务/配置矩阵 | 模型批次执行 | 汇总基准分数和配置 | 了解模型/数据配置组织；Agent 需额外环境与工具轨迹 | 不添加框架依赖 |

本机可执行替代：本模块提供严格 Pydantic JSONL loader 和确定性 pytest，不调用外部模型。尚未实际运行 Promptfoo/Inspect 命令，因此不声称完成其运行示例；后续模块应使用同一 toy adapter 做最小对照。
