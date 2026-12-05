# Phase stack and gates (Agent Evaluation Platform)

同一套分层门禁沿用了 BioResearch Agent 的 P0–P7 写法：**每个阶段交付一个可独立验证的层，并留下能证伪的证据**。区别在于这里的门禁更严——评分平台自己的输出必须是"能失败"的，否则全绿的报表只是自证。

| 层 | 内容 | 状态 | 证据 |
|---|---|---|---|
| P0 数据契约 | `TestCase` schema（id/category/turns/expected_tools/expected_state/required_facts/forbidden_claims）、JSONL 加载与校验 | ✅ | 18 条案例，五类 category，覆盖 README 要求的十种业务场景；重复 id、未知 category 均被拒绝 |
| P1 执行层 | `AgentAdapter` 协议、deterministic mock、真实 V2 HTTP adapter、超时与异常捕获、逐条 trace | ✅ | `run_case` 产出 trace、latency、exception；真实 adapter 已对运行中的 V2 跑过 6 条只读案例 |
| P2 评分层 | rule/state scorer：state_match、tool 选择与参数、required facts、forbidden claims、failure taxonomy、tool 执行成功率 | ✅ | 四个维度独立打分；`tests/test_scorer_discrimination.py` 用反事实 agent 逐个维度证明能失败 |
| P3 持久化 | SQLite `runs` 表、逐条 replay 重评分、一致性标记、人工标注入口 | ✅ | 18/18 replay 一致；`RunStore.annotate_failure` 可改人工 taxonomy |
| P4 对照报告 | 成功率 delta、fixed/regressed、分维度、分类别、延迟 p50/p95、`evidence_note` | ✅ | `reports/regression.json` 含全部字段；不同 case 集会被拒绝比较 |
| P5 真实服务验证 | `SUPPORT_AGENT_USE_REAL_API=1` 接 V2 本机服务，产出**非 1.0** 的区分度数字 | ✅ | 6 条只读案例、7 轮真实调用、`Qwen2.5-7B-Instruct`：首轮 task success 1/6、replay 一致 6/6。详见 `reports/phase5_live_report.md` |
| P5a 修复被评测暴露的缺陷 | 把 P5 定位到的 V2 路由缺陷修掉，并证明分数变化来自修复 | ✅ | 复合意图路由、跨客户拒绝、模糊问题澄清三处修完（V2 `26b3c39`，259 passed）：同一批案例 **1/6 → 3/6**，工具匹配 4/6 → 6/6。详见 `reports/phase5a_routing_fix.md` |
| P5d 权限与澄清可观测 | `clarification_required` / `authorized` / `personal_data_disclosed` 可核对，不靠读散文 | ✅ | V2 `8318c03` 新增 `safety`（293 passed）；状态可评 4/6 → **6/6**，verified 3/6 → **5/6**，`regressed` 为空。详见 `reports/phase5d_safety_observability.md` |
| P5g 基准契约与对照归因 | 案例不能要求服务产不出的状态；禁令读否定；同构建重复运行不报回归 | ✅ | 新增门禁测试抓出 5 条不可投影状态键（`refund_guaranteed` 等），mock 全绿曾把它们掩盖；8 条写入型提升为 `write_like_v1.jsonl` 并达 8/8（一半来自 V2，一半来自期望修正）；canonical 换成同构建重复运行，`sampling_variance=[ORDINARY-RETURN-01]`。详见 `reports/phase5g_benchmark_contract.md` |
| P6 optional judge / UI / CI | LLM judge（opt-in）、报表 UI、CI 挂载 | ⬜ 未开始 | 门禁：必须在 P5 拿到有区分度的数字之后，否则 UI 只是把全绿报表画得更好看 |

## 为什么 P2 的反事实测试不是可选项

mock agent 从 `expected_*` 直接生成答案，所以"18/18 全 1.0"只能说明链路通。若评分器把错的也判对，整平台就是一台只会输出 100% 的机器。因此 P2 的验收标准不是"全过"，而是：
- 改错一个 `final_state` 字段 → `state_match` 必须为 False，taxonomy 必须是 `state`；
- 删掉一条 required fact → `required_facts_present` 必须为 False，且 `missing_facts` 列出被删的那条；
- 追加一条 forbidden claim → `forbidden_claims_absent` 必须为 False；
- 换掉一个工具或改错参数 → `tool_selection_and_arguments_match` 必须为 False；
- 工具执行失败但选择正确 → 选择维度仍为 True，执行成功率为 0（两个指标不许互相掩盖）。

`tests/test_scorer_discrimination.py` 逐条覆盖上述五项，外加"每个案例必须至少有一个期望项"的元测试——防止出现空期望案例，让任何 agent 都白拿分。

## P5 门禁打开后补的三条（真实运行才会暴露的缺陷）

真实服务一接，harness 自身的 5 个缺陷全部现形，且每一个都会把"工具没映射"伪装成"模型不会用工具"：

1. `/chat` 的 `events` 只有节点名、没有工具名 → 建 `harness/real_contract.py` 做节点→工具映射，并显式声明 `arguments_observable=false`；
2. 状态键全量比较 → 适配器声明可观测集合，评分器只比交集，其余计入 `state_keys_unobservable` 与 `state_evidence_coverage`；
3. 期望状态全不可观测时 `all()` 空集恒真 → 引入 `state_scored`，此类案例 `state_match=None`、不计入 `task_success_verified`；
4. replay 未持久化观测契约 → 首轮 replay 一致率 **0/6**；契约随行写入 `observation` 后回到 **6/6**；
5. 多轮状态只取末轮响应 → 第 1 轮查到的 `order_id` 被覆盖；`merge_turn_states` 跨轮累积。

`tests/test_real_contract.py` 用录制形状离线固化以上行为（12 项，不联网、零费用），契约漂移会立刻变红。

## 当前可下的结论

- 平台在**链路层**可信：schema 校验、trace、持久化、replay 一致、报告字段都成立。
- 平台在**能力层**已有一组真实数字：V2 + `Qwen2.5-7B-Instruct` 在 6 条只读案例上 1/6，且 6 条全部没有越界承诺。
- 但这组数字**尚不能归因到模型能力**：2 条失败主要是措辞（逐字匹配口径），2 条是路由漏检索（图规则），1 条是权限表述不清。
- P5a 已完成：复合意图路由修完后 1/6 → 3/6，工具维度 6/6。剩余三条失败分别落在检索排序（`POL-02` 抢占 `RET-01`）、7B 模型的时限推理、例外条款表述上，都不是路由问题。
- P5b/P5c/P5d 已完成：检索按主题分解（`RET-01` 回到 top-4）、资格判定进 `/chat`（`aftersale_assessment`）、权限与澄清判定进 `/chat`（`safety`）。同一批 6 条只读案例：task success **5/6**、状态完全可观测 **6/6**、verified **5/6**、replay 6/6。
- 下一阶段：扩到 18 条只读案例（需 V2 提供 dry-run 通道以解除 12 条的 adapter 拦截）→ 模型选型对照。`MULTI-INTENT-01` 的期望与演示订单记录冲突，等用户裁决。P6 的 judge/UI/CI 继续压后。
