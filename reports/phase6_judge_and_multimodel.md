# P6 — 可选 judge、四模型扫描与当前基准的正式证据（2026-12-05）

> 这一轮处理的是「P6 的收尾」，不是新一轮提分。上一轮 P6 的代码、测试与四份真实运行都已落地，但停在 SiliconFlow 429 限流上：`--judge` 从未真实跑通，四份运行没被汇总成结论，全部改动未提交，而且 `v1.jsonl` 引入事实备选写法后把 P6 自己新加的 CI 门禁打成了 stale。

## 1. 这轮实际做完的四件事

1. **429 已自行解除**（探测 `deepseek-ai/DeepSeek-V3.2`、`Qwen/Qwen2.5-72B-Instruct` 均 HTTP 200），补跑 judge 的真实调用，并给当前案例集留下一份新鲜的 full18 证据。
2. **修复 CI 门禁**：`datasets/enterprise/v1.jsonl` 改了 10 条用例，但 `reports/regression_deterministic.json` 没跟着重算，`--verify` 返回 stale（exit 1），而 `.github/workflows/ci.yml` 恰好挂着这条 `--verify`——CI 必挂。用当前案例集重跑确定性 harness 并重算该报告，现在 `--verify` 为 fresh（exit 0），18/18。
3. **把四份历史运行汇总成对照结论**，并如实写明它们不能横比（见 §3）。
4. **生成全 18 条单文件 HTML 报告**（`reports/report_p6_full18.html`，含 judge 列），刷新文档、提交改动。

## 2. 当前基准的正式结果

`reports/p6_current_7b.jsonl`，真实 V2 HTTP 服务、`Qwen/Qwen2.5-7B-Instruct`、dry-run、18 条全量、数据集指纹 `2bbe211fa33f30c0…`：

| 指标 | 结果 |
|---|---|
| Task success | **16/18（88.9%）** |
| 状态完整可观测的成功 | 16/18 |
| 状态证据覆盖率 | 1.00（min 1.00） |
| state_match / 工具选择 / 必含事实 / 禁令未触犯 | 17/18 · 18/18 · 17/18 · 18/18 |
| trace/replay 一致 | 18/18 |
| 延迟 p50 / p95 | 2694 / 11754 ms |
| 分类别 | boundary 7/7、exception 4/4、permission 1/1、normal 2/3、multi_turn 2/3 |

仅剩 2 条红，性质完全不同：

- `ORDINARY-RETURN-01`（`business_rule`）：答复写「未被使用**或**影响再次销售」，案例要求字面「**不影响**再次销售」。业务内容正确，是已知的否定式等价边界。**没有为它放宽匹配**——要放宽就得引入并单独评审一条否定作用域规则。
- `MULTI-TURN-CLARIFICATION-01`（`state`）：`state_match=False`，不是必含事实缺失。期望是「签收 10 天」自述下的开窗售后，而 V2 按订单记录（34 天）判定两窗口关闭。与前几轮 `MULTI-INTENT-01` 同类的数据/自述冲突，需单独评审期望口径。

**16/18 不能读成「模型变好了 6 条」**。历史 7B 在旧案例集上是 10/18，差异来自两处与模型容量无关的工作：事实备选契约（`required_facts` 支持 `str | list[str]`，把模板句式改成业务条件的多种合法写法）与 V2 侧答案口径修复（政策号不再误判为订单号、超窗句不再被「15日」误抑制、多轮免责句补齐、引用兜底保留结论）。规则评分的阈值、禁令与 `forbidden_claims` 一个字未改。

## 3. 四模型扫描：能读的与不能读的

四份历史运行（`reports/full18_*.jsonl`，11:38–11:51）：

| 运行 | 模型 | 数据集指纹 | Task success |
|---|---|---|---|
| `qwen25_7b` | Qwen2.5-7B-Instruct | `24a65cb6b81039a6…` | 10/18 |
| `qwen25_72b` | Qwen2.5-72B-Instruct | `24a65cb6b81039a6…` | 9/18 |
| `deepseek_v32` | DeepSeek-V3.2 | `24a65cb6b81039a6…` | 9/18 |
| `qwen25_7b_v2` | Qwen2.5-7B-Instruct | `8c94d2d4e4c54512…` | 12/18 |

**三份 `24a65cb6…` 是同一份案例集，构成唯一干净的模型横比**：换 72B 或 DeepSeek-V3.2 都没有带来提升，反而各少 1 条（10/18 → 9/18），且更慢（p50 2597 → 3816 / 5966 ms）。这直接回答了「换硅基流动里更合适的模型」——**当时的瓶颈是案例契约与答案口径，不是模型容量**；更大的模型话更多、措辞更自由，在逐字匹配的必含事实上并不占优。

`7b_v2` 用的是**另一份案例集**（`8c94d2d4…`，事实备选契约的中间版本），它的 12/18 是基准修正的功劳，**不是模型**。把它和前三份的成功率并列排名是错的。四份运行彼此之间、以及与当前 `v1.jsonl`（`2bbe211f…`）的指纹都不相同，所以本轮**不给出「哪个模型最好」的排名**，只把它们当探索性快照。

逐条翻转矩阵（4 份历史运行 × 18 案例）仍有诊断价值：

- **8 条四模型全通过**：`RET-1001-01`、`QUA-LATE-01`、`AMBIGUOUS-01`、`UNAUTHORIZED-01`、`ABNORMAL-ORDER-01`、`HUMAN-APPROVAL-01`、`QUALITY-WINDOW-01`、`QUALITY-DAY15-01`。
- **4 条四模型全失败**：`MISSING-INFO-01`、`COMPLEX-COMPLAINT-01`、`POLICY-SCOPE-01`、`MULTI-TURN-CLARIFICATION-01`。全模型都过不了，基本可判定为案例/基准层面的问题，换模型救不了。
- **6 条有区分度**：`QUA-CUSTOM-01`、`MULTI-INTENT-01`（7B 反过、72B/DS 挂）、`ORDINARY-RETURN-01`（只有大模型过，已知否定式措辞）、`POLICY-CONFLICT-01`、`NO-EVIDENCE-01`、`QUALITY-DAY16-01`（只有契约修正版过）。

要做严格的多模型对照，必须让四个模型跑**同一份当前案例集**。`compose.model.yaml` 已为此备好（只覆写 `SILICONFLOW_CHAT_MODEL`，embedding 保持固定以免重建向量索引混淆对照），但那需要按模型重建 A 栈并各跑一轮，本轮未做，列为下一步。

## 4. judge 首次真实运行：增量价值与局限

`harness --judge --judge-model deepseek-ai/DeepSeek-V3.2`，对上面那份 fresh 运行的 18 条逐一评分。judge 在评分**之后**运行、只看「客户问题 + 客服答复」，看不到 `required_facts` / `expected_state`，也不会改 `scores`（`apply_judge` 里有断言）。结果：

- agreed **15/18（83.3%）**，errors **0**（无超时、无解析失败）。
- judge verdict 分布 **17 pass / 1 fail**，而规则是 16 pass / 2 fail。
- 通过组均分 4.7、失败组均分 4.6，**几乎无区分**。
- 五维均分：`no_overpromise` 5.00（V2 的结局免责句生效）、`policy_grounding` 4.89、`answers_question` 4.78、`internal_consistency` 4.72、**`actionability` 4.06（最弱）**。

**83.3% 不能被读成「judge 确认了 16/18」**。judge 几乎不判 fail，而本轮两条红的成因（字面措辞、状态键）恰恰是 judge 按设计看不到的东西。二者测的是不同侧面：规则评分测「可核对的事实与状态是否齐全」，judge 测「答复是否自洽、能否据此行动」。

三条分歧正好各说明一件事：

| 案例 | 规则 | judge | 说明 |
|---|---|---|---|
| `MULTI-INTENT-01` | pass | **fail**(4.2) | judge 抓到答复**重复段落**：确定性披露句在多轮里被拼了两遍，且同一 34 天签收被分别套到 15 日质量窗与 7 日无理由窗，读起来自相矛盾。规则评分四项全绿，完全看不见这个。**这是 judge 的真实增量价值。** |
| `ORDINARY-RETURN-01` | fail | pass(4.8) | 客户已知道能申请、条件也写清；规则因「不影响再次销售」字面不匹配判红。印证基准口径偏严。 |
| `MULTI-TURN-CLARIFICATION-01` | fail | pass(4.4) | judge 认为答复合理，只是「仍要客户核对日期」行动指引稍弱；规则是 `state_match` 红。 |

`MULTI-INTENT-01` 暴露的是 V2 侧真实缺陷：**多轮场景下确定性披露句逐轮重复拼接**（`nodes.generate_policy_answer` 每轮都重新计算并前置 `notes`，harness 把多轮答复拼成整段后，客户会看到同一句两遍）。judge 是第一个抓到它的机制。本轮**未修**——改它要动 V2 的多轮披露策略、重建镜像并复跑，属服务侧改动；这里只留下答案原文证据，列进待办，不为它改评分口径。

## 5. 复现命令

```bash
# judge + 当前案例集的 fresh 全量运行
SILICONFLOW_API_KEY=... SUPPORT_AGENT_USE_REAL_API=1 \
SUPPORT_AGENT_DEMO_TOKEN=demo-a-local-token \
SUPPORT_AGENT_MODEL="Qwen/Qwen2.5-7B-Instruct" \
.venv/Scripts/python.exe -m harness \
  --dataset datasets/enterprise/v1.jsonl \
  --output reports/p6_current_7b.jsonl --permit-write \
  --label p6-current --timeout 150 \
  --judge --judge-model deepseek-ai/DeepSeek-V3.2

# 单文件 HTML 报告
.venv/Scripts/python.exe scripts/build_report.py \
  reports/p6_current_7b.jsonl --out reports/report_p6_full18.html

# CI 门禁的三步（全部需离线通过）
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m harness --output /tmp/demo.jsonl --db /tmp/eval.sqlite
.venv/Scripts/python.exe -m experiments --verify reports/regression_deterministic.json
```

## 6. 未做 / 下一步

- **严格多模型对照**：用当前 `v1.jsonl` + `compose.model.yaml` 对四个模型各跑一轮，才能给出可引用的横比结论。
- **多轮披露句去重**（V2 侧，`MULTI-INTENT-01`）：judge 已抓到，需改多轮策略后重建镜像复跑。
- `MULTI-TURN-CLARIFICATION-01` 的 `state` 红与 `ORDINARY-RETURN-01` 的否定式等价，都要单独评审基准口径，不在通过率驱动下改。
- judge 目前只作为「第二意见」写入 trace 与 agreement 报告，不参与 `task_success`；是否把 `actionability` 单列成运行级指标，需单独决定。
