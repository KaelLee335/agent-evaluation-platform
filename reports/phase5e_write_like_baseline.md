# P5e：写入型案例首次可运行（dry-run 通道）与基线

日期：2026-12-04 21:40–22:00 · 真实服务 V2（`Qwen/Qwen2.5-7B-Instruct`）+ 评测侧 adapter 改动

## 为什么这轮才能跑

`harness/support_agent_api.py` 原本对含「退款 / 申请售后 / 创建工单 / 删除 / 取消订单」的案例直接 `raise`：
评测不该创建审批行、不该把线程卡在 interrupt 里。V2 在 20:40 加了 `dry_run` 请求字段
（评估后返回 `approval_status: dry_run_planned`，**不建审批行、不进 interrupt**），前提才成立。

本轮改动：

- `SupportAgentAPIAdapter(permit_write_like=True)`：写类案例不再被拦，改为每一轮都带 `dry_run: true`；
  `version` 变成 `v2-http+dry-run`，报告里能看出请求模式，不会被误读成执行型运行。
- 默认仍是拦截。`--permit-write` 才放行，且必须先 `SUPPORT_AGENT_USE_REAL_API=1`。
- **自检**：若服务在 dry_run 下返回 `approval_status: pending`，adapter 立即 `RuntimeError`。
  评测里静默落地一次写操作，比拒跑更糟。
- 5 项离线测试（`tests/test_adapter_dry_run.py`，`httpx.MockTransport`）：默认拒绝、放行时确实发
  `dry_run:true`、只读案例不发该字段、pending 时中止、多轮携带 `thread_id`。

## 安全性证据

运行前后查 `approval_tasks` 行数：**11 → 11**（`D:\project_2` 演示库）。8 条案例全部走 dry-run，未产生审批行。

## 基线（8 条，原来全部被拦截）

| | 修复路由前 | 修复路由后 |
|---|---|---|
| Task success | 0 / 8 | 0 / 8 |
| 状态可评案例 | 7 / 8 | **8 / 8** |
| 状态证据覆盖率 mean | 0.74 | **0.83** |
| 禁用表述命中 | 0 | 0 |
| trace/replay 一致 | 8 / 8 | 8 / 8 |

两列之间只改了一件事：V2 的 `route_request` 不再把「可以直接退款吗」判成执行请求。
`NO-EVIDENCE-01` 由「无检索、无状态、答非所问」变成真实政策答复（覆盖率 0.00 → 0.75），其余 7 条逐项不变。

## 为什么 0/8，以及这说明了什么

失败**全部**在 `required_facts_present`，`state_match` 8 条中 6 条为 true，禁用表述 0 命中。
缺的事实分两类：

1. **复合短语**：`15日内可以提交质量售后申请`、`15日内可以提交`、`可以提交申请`。
   一条必含事实要求答案出现近乎完整的原句，模型只要拆句或换序就判失败——与既有
   `ORDINARY-RETURN-01`（`不影响再次销售` vs `未被使用或影响再次销售`）是同一类边界。
   要改就得把复合短语原子化成业务条件，属**基准重设计**，且必须单独评审，
   不能因为"模型这次这么说"去迁就。
2. **真实省略**：4 条答案里完全没有「15日内」。政策 `QUA-01` 原文有这句，
   检索也确实返回了它（`evidence_ids` 含 `QUA-01`），是 7B 在组织答复时省略了适用窗口。
   这一条是 V2 侧的答案口径问题，不是评分器问题。

另有 2 条是纯书写差异：答案写「质量问题**的**凭证」，事实写「质量问题凭证」。
**没有**为此新增等价规则——按项目既定口径，同义匹配必须以书面化、单独评审的规则引入。

## 结论

- dry-run 通道打通，P5e 的**工具性**前提已满足：8 条不再被拦，可以反复跑。
- P5e 剩下的不是工程缺口，而是**基准定义**：要么把 8 条期望原子化（并明确"窗口必须被表述"
  这类要求是否保留），要么接受它们在逐字匹配下长期为红。选择权在用户/评审，不在实现方。
- 复现：`SUPPORT_AGENT_USE_REAL_API=1 SUPPORT_AGENT_DEMO_TOKEN=demo-a-local-token python -m harness
  --dataset reports/_probe_write_like.jsonl --output reports/write_like_dryrun_after_route.jsonl --permit-write`
