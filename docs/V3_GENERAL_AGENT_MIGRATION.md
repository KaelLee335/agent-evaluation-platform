# V3 通用 Tool-Calling Agent 迁移方案

## 目标与边界

V3 的产品定位是 **Agent 评测、自动化测试和执行轨迹分析平台**。平台通过统一 adapter 接入被测 Agent，运行版本化 benchmark，保留可审计 trace，组合确定性 evaluator，并将不同 Agent、模型、Prompt 与配置的实验结果用于回归和诊断。平台不实现 Agent Runtime，也不负责替被测 Agent 做规划或调用工具。

首个可运行切片以 tool-calling 为主：Tool Selection、Argument Accuracy、Tool Execution、Task Success 和基础轨迹。后续逐步增加七类任务、恢复能力、judge 校准、分析报表和 Arena。所有安全相关调用仅使用本地 mock 工具与隔离环境。

## 当前架构

```mermaid
flowchart LR
  D[JSONL Benchmark<br/>Pydantic TestCase] --> H[Harness Runner]
  H --> A[AgentAdapter protocol]
  A --> M[Deterministic fixture<br/>or Enterprise Support HTTP]
  M --> R[AgentResult / ToolCall]
  R --> E[Rule evaluator + optional Judge]
  E --> T[JSONL trace + SQLite]
  T --> X[Replay / Regression / HTML report]
```

代码落点：`benchmark/loader.py` 定义单一售后案例契约；`harness/execution.py` 定义轻量结果和老版 `run(turns, case)` 协议；`harness/runner.py` 负责逐例/批量执行、超时、评分、回放和 JSONL；`harness/support_agent_api.py` 与 `harness/real_contract.py` 负责企业 HTTP/事件投影；`evaluators/rule_based.py` 混合工具、状态和文字事实规则；`evaluators/judge.py` 提供客服答复 judge；`app/storage/` 持久化；`experiments/` 做指纹和回归；`scripts/` 生成报告；`.github/workflows/ci.yml` 做离线门禁。

## 原有业务耦合点

- Dataset category 固定为售后常见/边界/异常/权限/多轮，rubric 使用 `expected_state`、`required_facts`、`forbidden_claims`。
- 业务 Adapter 依赖 `/chat`、售后 token、订单状态、售后 eligibility、安全字段、dry-run 退款流程和 V2 event 节点映射。
- 规则 evaluator 把 tool、business state 和客服话术合在一起；其中全局同义折叠、否定窗口也是当前领域的规则。
- Judge prompt 固定评价客服答案、政策依据、承诺与可行动性。
- CLI、报告示例、数据路径与文档默认指向 Enterprise Support。

这些是一个可保留的 domain plugin，不应成为通用执行契约的必需字段。

## 保留、重构与新增

| 决策 | 模块 | 处理 |
|---|---|---|
| 保留 | SQLite、trace replay、dataset fingerprint/freshness、实验比较、HTML 报告、离线 CI | 继续用于证据留存；逐步将 `trace_id` 补成 run/case/step 层级 |
| 保留为示例 | `SupportAgentAPIAdapter`、`real_contract.py`、`datasets/enterprise/` | 作为一个外部被测 Agent 的适配器和领域 benchmark，不改写成平台默认语义 |
| 兼容重构 | `AgentResult`、Agent adapter protocol、runner | 建立统一 Agent metadata 和 `run(task, context) -> AgentResult`；增加 legacy shim，渐进迁移原调用方 |
| 版本化扩展 | Benchmark schema/loader | 添加通用任务描述、工具定义、rubric/evaluator 配置、split、环境/fixture 约束；旧 JSONL 保持可读 |
| 组合化 | Evaluators | 统一输入输出与评分理由；独立 selection、arguments、execution、trajectory、task success、judge evaluator |
| 新增 | 通用本地 tool benchmark、mock tools、run orchestration、metrics registry、bad-case classifier、pairwise arena | 按 P0→P2 分阶段实现，不先引入生产级服务栈 |

## 新定位与模块职责

```mermaid
flowchart TD
  AD[Agent Adapter Registry] --> BR[Versioned Benchmark]
  BR --> RUN[Evaluation Runner]
  RUN --> EXEC[External Agent Execution]
  EXEC --> TRACE[Trace Collector]
  TRACE --> EV[Composable Evaluators]
  EV --> MET[Metric Registry / Aggregator]
  MET --> STORE[JSONL / SQLite Result Store]
  STORE --> VIEW[Bad Cases / Regression / Reports / Arena]
```

Adapter 只负责协议转换与被测 Agent 调用；Runner 控制时间、重试、并发、隔离和 Run ID；工具执行属于被测 Agent 或 benchmark 注入的本地工具环境，平台不得把自身写成 Agent Runtime。LangChain/LangGraph 可有可选 adapter/example，不作为核心依赖；外部 API adapter 以 HTTP contract 接入。

## 数据结构调整建议

新增通用 schema 采用版本字段和兼容 loader，旧 `TestCase` 暂不原地破坏。至少应表达：

- `case_id`, `schema_version`, `task_family`, `split`, `query/task`, `context`。
- `available_tools`: 名称、版本、JSON Schema、权限/副作用等级；工具实现仅允许安全本地 mock。
- `expected_tool_calls`: 允许/要求的调用、参数 rubric、执行预期、顺序/依赖约束；明确区分生成、执行、成功。
- `ground_truth`, `expected_state`, `constraints`, `rubric`, `evaluation_criteria`。
- `failure_injection`: timeout/error/empty/invalid argument/retry 等可复现故障场景。
- `tags`, `split`, `provenance`, `seed`；不得在 holdout 或安全 case 中调用真实危险系统。

统一结果应保存 Agent identity/configuration、答案、标准化 tool calls/results、steps、执行状态、error、usage、latency、trace/run/case ID 和 adapter observability。每个 evaluator 输出 evaluator/version、适用性、分值/通过值、理由和证据引用；不适用不等于 0 分。

## 指标设计原则

所有指标均需配套明确定义、公式、输入、适用/不适用条件、代码和测试。P0 只实现与通用 tool-call 样例可识别的 selection、argument、execution、required-call coverage、task success、state accuracy、latency 等最小集合。平均值/分位数对样本量和超时 censoring 的限制需写入报告；cost 缺少模型价格或 token 数据时报告 N/A。Judge 的 Kappa/一致率只有在有人类参考标签时才计算，避免把与规则系统的一致误说成人类质量。

## 实施顺序与学习边界

1. **P0 平台骨架**：通用 Agent metadata/adapter、版本化通用 Benchmark、selection/argument/execution/task evaluator、批量/单条/重复运行、timeout、run/trace 基本结构和 pytest。
2. **P1 诊断能力**：多步轨迹、错误恢复、bad-case 分类与人工校正、Judge、合适样本上的指标汇总、回归数据集、Dashboard。
3. **P2 实验扩展**：pairwise blind arena、人工/LLM preference、win/tie；可选 Elo；API Agent、多框架适配和更复杂的统计设计。
4. 扩展到现有教程规划的 40 条五任务族 dev/holdout benchmark；企业售后数据仍只是独立领域样例。

> 历史说明：上面原有学习阶段分工是初始迁移方案的一部分。用户在 2026-12-05 明确要求本轮先由 Codex 自动完成 P0 核心模块、教学后置；该本轮指令覆盖此处旧分工。当前 P0 状态见文档末尾。

## 风险与兼容性

- 直接替换 loader 或 `AgentAdapter.run(turns, case)` 会打断现有 CLI、测试和真实服务报告；用 schema_version/legacy adapter 过渡。
- 旧 trace 没有统一 run_id/step_id，旧 report 不可伪造缺失字段；迁移新版本并保留旧记录原样。
- 固定 mock 若读取期望值会自证全绿；通用 demo 必须有独立预设行为，并用反事实测试证明 evaluator 会失败。
- 工具结果可能含 prompt injection；按不可信输入处理并设权限边界。安全基准只操作隔离 mock 环境。
- 超时线程无法可靠终止被调用方；需要清晰标记 timeout 和限制资源，不能假设 `Future.result(timeout)` 已停止底层工作。
- P50/P95、cost、judge calibration 对数据量、token/价格元数据和人类标注有前置条件，缺数据时应标 N/A。
- 40 条总样本只适合工程学习和小规模诊断，不足以支持稳健总体结论；holdout 与每类分母需单独报告。

## 初步验收路径

- 离线单条与批量运行本地 Agent，trace 可重建 task→decision→call→result→answer。
- 三种以上互相独立的确定性 evaluator 可被反事实案例分别打失败。
- 注入 timeout、工具异常、空结果后正确区分调用生成、执行与成功。
- 所有安全用例仅使用 mock；旧 Enterprise adapter 测试仍通过。
- pytest 和演示命令可离线运行；报告不将 fixture 分数称为模型质量。

## 本轮迁移状态（2026-12-05）

- 仓库盘点与本方案完成；已有通用五任务族教程计划被保留，tool-calling P0 先行。
- 已在 `harness/execution.py` 添加框架无关 `AgentMetadata`、`AgentContext`、`GeneralAgentAdapter` 和扩展结果/工具调用字段。
- 已在 `harness/runner.py` 增加新旧 adapter 双路径、批次共享 `run_id`、每例 `trace_id`、Agent 元数据和标准化工具步骤输出。
- `tests/test_harness.py` 新增通用协议契约测试；全套 pytest 实测 **231 passed**（使用工作区临时目录；不是历史 README 结果）。
- 仍未完成：通用 benchmark schema 与示例数据、Rubric、独立 evaluator、failure injection、通用可运行 demo、指标注册与报告。它们中的核心学习模块已列为 learner-owned，须由学习者先交小型方案再共同实现，不能将本轮描述成完整 P0。

## P0 implementation completed (2026-12-05)

The current user instruction supersedes the historical learner-owned work split above.
P0 implementation was completed while keeping the Enterprise Support path intact:

```mermaid
flowchart LR
  JSONL[Versioned GeneralCase v1.0] --> RUN[General Evaluation Runner]
  RUN --> AD[Framework-neutral Adapter]
  AD --> MOCK[In-memory Local Mock Tools]
  MOCK --> RES[AgentResult + normalized trace]
  RES --> EV[Selection / Arguments / Execution / Trajectory / Task Success]
  EV --> OUT[JSONL evidence with Run / Case / Step IDs]
  J[Optional Judge callable seam] -. optional .-> EV
```

- Contract/data: `benchmark/general.py`, `datasets/general/tool_calling_v1.jsonl`; strict v1.0 validation, seven task-family identifiers, observable Rubric, local mock-only tool marker.
- Evaluators: `evaluators/general.py`; five deterministic evaluator types return evaluator/version/applicability/score/pass/reasons/evidence. Argument scoring includes exact comparison, schema type checks and required-field checks. Judge has an injected callable seam and is N/A by default.
- Runner/demo: `harness/general_runner.py`, `harness/general_demo.py`; single case, batch, concurrency, repeat, independent Run IDs per repetition, timeout/error capture, normalized event trace. Demo mock methods are in-memory and do not access external systems.
- Cases exercise single tool, no-tool negative, multi-step, tool failure, timeout, and timeout then retry. Fixture completion is plumbing evidence, not model-quality evidence.
- Data contract details and field-by-field observability: [`GENERAL_BENCHMARK_SCHEMA.md`](GENERAL_BENCHMARK_SCHEMA.md).
- Tests: `tests/test_general_p0.py`; full legacy plus new suite actual output recorded in `task_plan.md` and `findings.md`.
- Commands: `python -m harness.general_demo`; `.venv\\Scripts\\python.exe -m pytest -q -p no:cacheprovider --basetemp .tmp/pytest_p0_full`.

P1/P2 remain intentionally out of scope for this delivery.

## P1 evaluation continuation (2026-12-05)

The user's continuation request starts P1 implementation and supersedes the preceding
historical deferral. `evaluators/general_p1.py` adds grouped metrics, diagnostic
classification, human label correction/export, recovery outcome structure, an injected
judge contract, fingerprint-bound regression comparison, and matched pairwise comparison.
`harness/general_runner.py` adds canonical general-dataset fingerprints and case/model/
configuration provenance without changing Enterprise Support execution. See
[`GENERAL_P1_EVALUATION.md`](GENERAL_P1_EVALUATION.md) for every requested metric's
definition, calculation, source data, applicability, code, and test.

After the P1 trustworthiness round the full suite is 254 passed (fresh basetemp).
`final_state_accuracy` is implemented from observable expected-state keys but stays N/A
until cases declare `expected_state`. The six-case JSON demo demonstrates aggregation,
counterfactual bad-case export, and pairwise wiring. It is fixture evidence only; no real
model call was made. Remaining diagnostic depth (isolated empty-result, invalid-argument,
partial-success, fallback, duplicate-call and safety cases) is listed in `NEXT_ACTION.md`.
