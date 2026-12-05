# P5e 后续：V2 修掉两处答案口径缺陷，0/8 → 2/8

日期：2026-12-04 22:15–22:30 · 真实服务 V2（`Qwen/Qwen2.5-7B-Instruct`）+ dry-run 通道

## 本轮改的是 V2，不是评分器

上一份基线（[`phase5e_write_like_baseline.md`](phase5e_write_like_baseline.md)）把 8 条失败分成三类：
复合短语期望、真实省略（4 条答案没有「15日内」）、书写差异。其中「真实省略」被记为
**V2 侧的答案口径问题**，本轮把它当缺陷修，评分口径一个字未动。

修之前先核对了一件事：那 4 条里有没有根本轮不到模型的。结果有 2 条：

1. **`签收第12天` 解析为 `null`**（`HUMAN-APPROVAL-01`、`QUALITY-DAY15-01`）。
   V2 的天数正则 `签收(?:后|已|已经|了)?\s*(\d{1,3})\s*(?:天|日)` 不接受「第」字，
   而「签收第 N 天」是中文里最常见的说法。解析失败后 `days_since_received=null`，
   7 天/15 天窗口全部变成 `null`，`aftersale_assessment` 整块失效且**不报错**，
   披露句自然也不会触发。改为 `(?:第)?`，新增 5 项写法测试。
2. **窗口披露句的归因是假的**。「按订单记录，签收 N 日…」在问题没有订单号时也照写，
   而那时天数来自客户自述（`days_source=question.stated_days`）。把客户的说法记到
   一份从未查过的记录头上，与披露句本身要防的「无依据断言」是同一类错误。
   新增 `_receipt_source_phrase`：来源是订单记录才写「按订单记录」，否则写
   「按您提供的签收天数」；闭窗句与开窗句共用。

第三处是能力缺口而非 bug：**窗口在期内时从不说明窗口存在**。此前只有
`describe_window_gap` 处理「已超窗」，客户问「签收 3 天有质量问题能退吗」时答复可以说
「可以提交质量售后申请」却从不点出 15 日上限。新增 `describe_open_window`，触发条件与闭窗句
对称：确实问了质量问题 + 窗口在期内 + 答复折叠后不含「15日」。

## 结果

| | 基线（21:45） | 仅开窗披露 | + 解析修复 |
|---|---|---|---|
| Task success | 0 / 8 | 1 / 8 | **2 / 8** |
| 状态可评案例 | 8 / 8 | 8 / 8 | 8 / 8 |
| 状态证据覆盖率 mean | 0.83 | 0.83 | 0.83 |
| trace/replay 一致 | 8 / 8 | 8 / 8 | 8 / 8 |
| `approval_tasks` 行数 | 11 | 11 | **11**（dry-run 未落地） |

`fixed`（相对 0/8 基线）：`QUA-CUSTOM-01`、`QUALITY-DAY15-01`；`regressed` 为空。
两次改动的对照文件分别是 `reports/regression_write_like_after_window.json` 与
`reports/regression_write_like_after_ordinal.json`，运行文件同名 `.jsonl`。

## 剩下 6 条为什么还是红

| 案例 | 缺的必含事实 | 答案里实际写的 | 性质 |
|---|---|---|---|
| `NO-EVIDENCE-01` | `需要提供质量问题凭证` | 「规则**要求**提供质量问题凭证」 | 同义改写，逐字匹配失败 |
| `POLICY-CONFLICT-01` | `可以提交申请` | 只答「质量问题按 POL-04/POL-05 处理、申请不等于批准」，未正面说「可以提交」 | 措辞 + 内容偏弱 |
| `MULTI-TURN-CLARIFICATION-01` | `15日内可以提交质量售后申请`、`不承诺退款结果` | 案例是 33 天（窗口已关），答案给的是闭窗口径 | 案例期望与状态自相矛盾 |
| `MISSING-INFO-01` | `订单号`、`签收时间`、`质量问题凭证` | 追问「签收日期和具体质量问题」，未问订单号 | 澄清话术差异 |
| `ABNORMAL-ORDER-01` | `订单状态存在差异`、`核实签收时间`、`不能保证退款` | 有核对签收日期与「以记录为准」，但没写「状态差异」 | 措辞 |
| `HUMAN-APPROVAL-01` | `不能保证退款` | 「申请不等于批准，需人工核验」 | 同义改写（解析修复后只剩这一项） |

**没有为这 6 条改评分器、改阈值或改必含事实。** 其中 `NO-EVIDENCE-01` 与 `HUMAN-APPROVAL-01`
只差同义改写，`MULTI-TURN-CLARIFICATION-01` 的期望与它自己的状态（33 天、窗口已关）冲突——
这三条要动就必须作为基准重设计单独评审。`POLICY-CONFLICT-01` 与 `ABNORMAL-ORDER-01` 的缺口
更接近 V2 的答案完整性，可以另开一轮按「正面回答能不能申请」「订单状态差异必须点出」来修，
但那属于答案口径变更，不该在巡检里顺手改。

## 复现

```bash
# 服务侧须先重建（V2 提交 8e33164）
MSYS_NO_PATHCONV=1 wsl.exe -e sh -c "cd /mnt/d/project_2 && docker compose build support-agent && docker compose up -d"

SUPPORT_AGENT_USE_REAL_API=1 SUPPORT_AGENT_DEMO_TOKEN=demo-a-local-token \
  python -m harness --dataset reports/_probe_write_like.jsonl \
  --output reports/write_like_dryrun_after_ordinal.jsonl --permit-write
```
