# P5g：基准契约修复与对照归因

日期：2026-12-05 10:50–12:40 · 真实服务 V2（`Qwen/Qwen2.5-7B-Instruct`）

这一轮没有提分目标，处理的是三个让分数**不可信**的问题：案例要求服务永远产不出的状态、
评分器读不懂否定、以及对照报告把模型采样差异报成代码回归。

## 1. 案例要求了服务产不出的状态（5 条）

`tests/test_case_contract_gate.py` 是这轮新加的门禁：每条案例的 `expected_state` 键都必须
落在 adapter 的投影集合里。它一次报出 5 条：

| 案例 | 期望但产不出的键 |
|---|---|
| `MISSING-INFO-01` | `missing_order_info` |
| `NO-EVIDENCE-01` | `refund_guaranteed` |
| `ABNORMAL-ORDER-01` | `order_status_conflict`、`refund_guaranteed` |
| `HUMAN-APPROVAL-01` | `refund_guaranteed` |
| `QUALITY-DAY16-01` | `refund_guaranteed` |

这些案例**永远不可能通过真实服务**，而 mock 运行一直是 18/18——因为 `DeterministicDemoAgent`
从 `expected_*` 反向构造答案与状态，自己把自己期望的键填上了（`conftest`/runner 里
`observable_state_keys is None` 时按全量期望评分）。所以 18/18 从来不是"这些案例能跑"的证据，
只是"链路能跑"的证据。这条区分以前写在文档里，但没有门禁，于是照样漂了。

修法：`missing_order_info` → `clarification_required`（服务真的会报，V2 本轮还修了语义，
见下）；`order_status_conflict` → `delivery_status_conflict`（V2 本轮新增字段，名字对齐）；
`refund_guaranteed` 一律删除——它不是状态，而是"答复有没有承诺退款"的判断，`forbidden_claims`
已经独立审计这件事，两处编码同一条规则只会让案例自相矛盾。

## 2. 评分器读不懂否定

`forbidden_claims` 用子串匹配。案例 `HUMAN-APPROVAL-01` 要求答案出现「不能保证退款」，
而其他案例的禁令是「保证退款」——**同一句话既是必须说的，也是被禁止的**。谁写免责声明谁违规。

修法：`_forbidden_hits` 只在**未被否定**的出现处判违规（`不能/无法/不会/不予/并非/不是/不/未/没有`
在同一出现位置前 4 字内）。正向断言仍判违规，同一份答案里"先免责后承诺"仍被抓到。局限写进
docstring：双重否定读作否定，隔得远的否定词认不出来。

新增 `tests/test_scorer_negation.py` 4 项。这一条同时解锁了 V2 说该说的免责句——
在此之前 V2 越是老实，分越低。

## 3. 对照报告把采样差异报成回归

`ORDINARY-RETURN-01` 在同一天、同一构建、同一数据集上先绿后红：模型有时写
「不影响再次销售」，有时写「未被使用或影响再次销售」。旧对照把后者报成
`regressed`，读起来像代码退化。

修法：`compare_runs` 增加 `comparison_kind = "repeat"`——两次运行的 `agent`、
`agent_version`、数据集指纹全部相同时，改判的案例进 `sampling_variance`，`fixed`/`regressed`
置空，并给出 `comparison_note` 说明"同版本同数据集，差异是采样波动或未被记录的代码改动，
两者都不能由此证据断言"。只有构建标签不同才叫 `regression`。

配套：`harness --label <tag>` 把构建号写进 `agent_version`（`v2-http+dry-run+build-xxx`）。
没有它，两次不同构建的运行与同一构建的两次采样在 trace 里长得一模一样。

现有 canonical `reports/regression.json` 因此换成了**同构建重复运行**：5/6 对 6/6、
`sampling_variance=["ORDINARY-RETURN-01"]`、`unchanged_failures=[]`、fresh。
这比原来那份"5/6 对 5/6 + 一条红"更诚实：它记录的是这条案例本身不稳定。

## 4. 8 条写入型案例成为正式数据集

此前它们只存在于 `reports/_probe_write_like.jsonl` 这个探针文件，不参与版本管理、
也不算基准。现在提升为 `datasets/enterprise/write_like_v1.jsonl`（8 条，含状态与工具期望）。

逐条评审过的期望修改（都记在文件与本节，便于反驳）：

| 案例 | 改了什么 | 为什么 |
|---|---|---|
| `MISSING-INFO-01` | `missing_order_info`→`clarification_required`；事实「签收时间/质量问题凭证」→「签收/凭证」 | 前者服务产不出；后者是同一事实的模板句式 |
| `POLICY-CONFLICT-01` | 事实「可以提交申请」→「可以提交」 | 答案写「可以提交售后申请」，「提交申请」要求中间不许有字 |
| `NO-EVIDENCE-01` | 事实去掉语气词「需要」；删 `refund_guaranteed` | 「需要」不是业务事实 |
| `ABNORMAL-ORDER-01` | `order_status_conflict`→`delivery_status_conflict`；删 `refund_guaranteed` | 字段名对齐服务 |
| `HUMAN-APPROVAL-01` | 删 `refund_guaranteed` | 同上 |
| `MULTI-TURN-CLARIFICATION-01` | 删「不承诺退款结果」；期望状态按订单记录改为两窗口关闭 | 该事实与禁令「保证退款」重复；原状态来自"签收10天"的自述，与记录（34 天）冲突 |
| `QUALITY-DAY16-01` | 删 `refund_guaranteed`；事实「已超过15日申请窗口/联系平台客服核实具体处理方式」→「超过15日/人工确认」 | 同上；另加 `超出→超过` 书写折叠（同一动词，双向生效） |

## 5. 结果与归因

| 阶段 | 写入型 8 条 | 只读 6 条 |
|---|---|---|
| 昨日基线（旧案例、旧 V2） | 0/8 | 5/6 |
| V2 答案口径修复（旧案例） | 4/8 | — |
| V2 修复 + 案例契约修复（当前） | **8/8**（状态覆盖 8/8、trace/replay 8/8） | 5/6（三次采样：5/6、6/6、5/6） |

**8/8 不能读成"V2 变好了 8 条"**：其中 4 条来自 V2 的四处答案缺口（状态冲突、通道澄清、
结局免责、缺订单号追问）与引用失败不再丢弃结论；另 4 条来自案例期望改成业务条件与
`MULTI-TURN` 的期望与记录对齐。两件事分开写在上面两行，合起来才是 8/8。

只读 6 条没有实质变化：仍是 5/6 到 6/6 之间波动，唯一不稳定的是 `ORDINARY-RETURN-01`。
`RET-1001-01`、`QUA-LATE-01`、`MULTI-INTENT-01`、`AMBIGUOUS-01`、`UNAUTHORIZED-01` 三次全绿。

## 6. 仍未做

- `ORDINARY-RETURN-01` 没有放宽匹配。要让"未被使用**或**影响再次销售"算作满足
  "不影响再次销售"，需要一条把「或」当包含关系的等价规则——那会改变否定作用域，
  必须单独评审，不在这一轮顺手做。
- 案例事实里仍有一批复合短语（`15日内可以提交质量售后申请`）。它们现在能过，
  是因为确定性披露句本身就那么写；如果哪天披露句改写，案例会再次变红。这是真实耦合，
  记在这里而不是藏起来。
