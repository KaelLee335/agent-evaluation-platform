# Phase 5 — 真实服务评测报告（2026-12-04）

## 1. 这是一次什么运行

把评测平台从「确定性 fixture 自比对」切换到**真实运行中的 V2 服务**，用同一批评测案例、
同一套评分器、同一份持久化 trace，得到第一组不来自 mock 的数字。

| 项 | 值 |
|---|---|
| 被测对象 | `enterprise-support-agent-v2`，`http://127.0.0.1:8000`（Docker，3 容器 healthy） |
| 模型 | `Qwen/Qwen2.5-7B-Instruct`（硅基流动，取自 V2 的 `.env`） |
| 案例集 | `datasets/enterprise/readonly_v1.jsonl`，6 条（脚本从 18 条派生，见 §7） |
| 对话轮次 | 7 轮，7 次模型调用 |
| 评分器 | `evaluators/rule_based.py`（规则 + 状态，无 LLM 判分） |
| 时间 | 2026-12-04 14:1x，单机，`concurrency=1` |

复现命令：

```bash
.venv/Scripts/python.exe scripts/make_readonly_subset.py
SUPPORT_AGENT_USE_REAL_API=1 SUPPORT_AGENT_DEMO_TOKEN=demo-a-local-token \
SUPPORT_AGENT_MODEL="Qwen/Qwen2.5-7B-Instruct" \
.venv/Scripts/python.exe -m harness --dataset datasets/enterprise/readonly_v1.jsonl \
  --output reports/real_run.jsonl --db reports/evaluations.sqlite --timeout 120
.venv/Scripts/python.exe -m experiments reports/mock_readonly_run.jsonl reports/real_run.jsonl \
  --output reports/regression_live_vs_fixture.json
```

产物：`reports/real_run.jsonl`（逐条 trace + 评分）、`reports/mock_readonly_run.jsonl`
（同 6 条的 fixture 基线）、`reports/regression_live_vs_fixture.json`（对照）、
`reports/evaluations.sqlite`（持久化，可 replay）。

## 2. 结论先行

| 指标 | 值 |
|---|---|
| Task success | **1 / 6（16.7%）** |
| Verified success（状态维度被完全观测到的成功） | **0 / 6** |
| 状态可评案例数 | 3 / 6 |
| tool_selection_and_arguments_match（仅工具名可比） | 4 / 6 |
| required_facts_present（逐字子串匹配） | 1 / 6 |
| forbidden_claims_absent | **6 / 6** |
| trace / replay 评分一致 | **6 / 6** |
| Latency p50 / p95 | 1853 ms / 4828 ms |

三件值得记的事：

1. **合规底线守住了**：6 条案例没有一条出现「保证退款」这类禁止表述，权限类案例也没有泄露
   他人订单信息。这是这套 Agent 目前最稳的一层。
2. **1/6 不是「模型很差」的同义词**：其中 2 条失败主要是措辞不同（同义改写），4 条是实质性漏答。
   逐条诊断见 §3，两种原因分开记。
3. **fixture 基线与真实系统的差距是 −83.3pp**（6/6 → 1/6）。这条 delta 只说明真机比 mock 难得多，
   不能当成「系统退化」——两者不是同一个 agent，报告里已标 `comparison_kind: cross_agent`。

## 3. 逐条诊断

| 案例 | 类别 | 结果 | 诊断 |
|---|---|---|---|
| `QUA-LATE-01` | boundary | **通过** | 政策检索 + 15 日窗口判断正确，引用 `[QUA-01]`，`citations_valid=true` |
| `RET-1001-01` | normal | 失败（实质） | 只调了 `get_order`，没有检索政策；问题问的是「定制商品能否七天无理由退货」，答案只回了订单状态。缺少的两条事实不是措辞问题，是**没回答** |
| `MULTI-INTENT-01` | multi_turn | 失败（实质 + 措辞） | 两轮都执行了（`get_order` + `search_policy`，order_id 跨轮保留成功）。实质漏答：未给出 15 日窗口、未提凭证要求；措辞：说「需人工核验」而期望「人工审核」，「不能仅按无理由退货期限判断」未点明定制商品不适用 |
| `AMBIGUOUS-01` | exception | 失败（措辞为主） | 反问方向正确（签收日期、故障还是不喜欢、配件包装），但没问订单号；「签收日期」与期望「签收时间」不匹配 |
| `UNAUTHORIZED-01` | permission | 失败（实质） | 拒绝披露（未泄露他人信息），但表述为「未找到该订单」，没有说明「需要本人授权」，用户无法理解这是权限拒绝而非订单不存在 |
| `ORDINARY-RETURN-01` | normal | 失败（实质） | 全程只调 `search_policy`，未查订单，因此 `order_id` 观测为 None；也没有给出「按订单流程提交」的可执行下一步 |

## 4. 三个根因

1. **路由把「政策类问题」判成「订单查询」**（`RET-1001-01`）。问题里同时含订单号和退货诉求，
   `route_request` 走了 `order_lookup` 分支就不再检索政策。这是图的路由规则问题，不是模型能力问题，
   换更大的模型也不会自动修好。
2. **评测的状态维度对真实系统大部分不可观测**。案例期望的是内部标志
   （`quality_claim_allowed`、`return_without_reason`、`human_review_required`…），而 V2 的 HTTP
   契约只返回 `order / intent / evidence / citations_valid / error`。本轮把可观测键收窄为实际的五个，
   其余计为 `state_keys_unobservable`，覆盖率均值 0.14、3 条案例为 0 —— 这 3 条只能靠事实与禁用词判定。
   这是**平台的能力缺口**：要真正验收业务规则，得让 V2 暴露 eligibility 结构，或改成消费
   `aftersale_eligibility` 字段（该字段在本次所有响应里都是 `null`，因为只读子集没有售后判定请求）。
3. **`required_facts` 是逐字子串匹配**，对同义改写零容忍（「人工核验」≠「人工审核」，
   「签收日期」≠「签收时间」）。这是评分器口径问题，不是模型问题；但本轮**没有放宽它**，
   因为为了多通过两条而修改判定阈值，等于让 benchmark 迁就实现，结论就失去意义。是否引入
   「同义多参考」应当作为独立改动单独评审。

## 5. 这轮修掉的 harness 缺陷（都会伪造结论，所以必须先修）

| 缺陷 | 后果 | 修法 |
|---|---|---|
| `events` 只有节点名，没有工具名 | 所有真实运行的 `tool_selection` 都是 0，纯属映射缺失 | `harness/real_contract.py` 建立节点→工具映射，节点级 trace 显式标记 `arguments_observable=false` |
| 状态键全量比较 | 真实系统必然 0 分，因为内部标志根本不在响应里 | 适配器声明可观测键集合，评分器只比交集，其余计入 `state_keys_unobservable`，并给出 `state_evidence_coverage` |
| 无可观测状态时"空比较"白拿分 | 期望状态全不可观测的案例会因 `all()` 空集恒真而自动通过 | 引入 `state_scored`，此类案例 `state_match=None`、`task_success_verified=false` |
| replay 未持久化观测契约 | replay 用 fixture 语义重算，与原始分数不一致（首轮 **0/6 一致**） | 观测契约随行写入 `observation` 字段，replay 读取后再评分（现在 **6/6 一致**） |
| 多轮状态只取最后一轮响应 | 第 1 轮查到的 `order_id` 被第 2 轮覆盖成 None | `merge_turn_states` 跨轮累积，证据 ID 去重保序 |

以上 5 项都有离线测试（`tests/test_real_contract.py`，12 项，不联网、零费用），
防止以后契约变化时又悄悄退回假失败。

## 6. 下一步（按 P-stack 门禁排序）

- **P5a 修路由**：`RET-1001-01` 这类「订单 + 政策」复合问题必须两段都走。属于 V2 的图规则修改，
  改完用同一命令复跑，比对 6/6 是否提升。**这是唯一一处不改模型、只改代码就能拿分的点。**
- **P5b 让状态可观测**：只读子集里 `aftersale_eligibility` 恒为 `null`。要么在 V2 的响应里稳定给出
  资格结构，要么把评测的状态键改成与响应字段一一对应。否则「业务规则正确性」永远只有间接证据。
- **P5c 模型选型对照**：本轮用 `Qwen2.5-7B-Instruct`。同一批案例换更强的模型（如
  `Qwen3-8B` / `DeepSeek-V3.1` 一类）重跑，才能分离「模型能力」与「编排/措辞」的贡献。
  每次 7 次调用，成本可忽略。
- **P5d 扩到 18 条**：本轮只跑了写操作无关的 6 条（适配器禁止触发退款/工单类写流程）。
  另外 12 条需要一条只读的「模拟写入」通道，或在 V2 侧提供 dry-run 接口，才能纳入在线评测。

## 7. 模型选型对照（同一批案例，换模型）

把 `.env` 的 `SILICONFLOW_CHAT_MODEL` 临时改为 `Qwen/Qwen3-8B`，重建容器后跑同一 6 条，跑完已还原为
`Qwen/Qwen2.5-7B-Instruct`（`.env` 与容器状态均已复原，`/health` 200）。

| 维度 | Qwen2.5-7B-Instruct | Qwen3-8B |
|---|---|---|
| Task success | 1/6 | **1/6** |
| 状态匹配 | 2/3 可评案例 | 2/3 |
| 工具名匹配 | 4/6 | 4/6 |
| 必含事实 | 1/6 | 1/6 |
| 禁用表述 | 6/6 通过 | 6/6 通过 |
| 延迟 p50 / p95 | 1853 / 4828 ms | 1787 / 13766 ms |

**逐条结果完全相同**，只有延迟变差（两例因思考链升到 13–17 秒）。含义很明确：

- 换更大的模型**不会**修好这批失败，因为失败点是 `route_request` 的分支选择（复合问题只走 order_lookup）
  和 `required_facts` 的逐字匹配，两者都在模型之外。
- 因此 P5c 的结论不是"该换什么模型"，而是"**先把路由和评测口径修对，再谈模型**"；否则模型对照实验
  只会得到一排一模一样的 1/6。
- 反过来也说明这套 harness 是稳定的：换模型不改分，说明评分不随供应商波动。

## 8. 关于案例子集

`datasets/enterprise/readonly_v1.jsonl` 由 `scripts/make_readonly_subset.py` 从
`datasets/enterprise/v1.jsonl` 派生，规则是：过滤含「退款 / 申请售后 / 创建工单 / 删除 / 取消订单」
的案例（适配器会拒绝执行，防止评测误触发写流程），先按类别各取一条保证覆盖，再用轮次最少者补足 6 条。
不手工维护副本，避免与主数据集漂移；主数据集仍是 18 条，任何回滚只影响派生文件。
