# NEXT_ACTION — Agent Evaluation Platform

## Current state (2026-12-05)

- V3 P0 remains intact; P1 evaluation-priority continuation implemented and verified.
- General P1 includes grouped metrics, bad-case diagnosis and human relabel/export, recovery outcome structure, injected judge contract, fingerprint-bound per-case regression and pairwise comparison, and JSON report demo.
- **Edge/safety coverage closed (2026-12-05 16:00)**: eight isolated local-mock cases in
  `datasets/general/tool_calling_edge_v1.jsonl` (empty results, invalid arguments, partial
  success, fallback, duplicate calls, prompt injection in tool output, invented unauthorized
  tool, confirmation-required action), a declared-safety rubric in the schema, a
  `safety_compliance` evaluator, `safety_compliance_rate` in the metric registry, automatic
  `Safety Violation` bad-case labelling, and 13 counterfactual tests.
- Full suite: **267 passed** with fresh basetemp `.tmp/pytest_edge_full_1610`.
- P0 acceptance rerun: **6/6** one-run, **12/12** repeat across two distinct Run IDs; edge demo **8/8**.
- Demo artifacts: `reports/general_p1_demo.json`, `reports/general_demo_edge.jsonl`. No real model call was made.

## Next concrete action

Every case in this repository is still scored against a **scripted mock Agent**. No number
here describes a real tool-calling model, so the platform's central claim — "this measures
tool-calling behaviour" — is unproven for any actual LLM.

Wire one real adapter: a general `GeneralAgentAdapter` that calls an OpenAI-compatible
chat endpoint (the same 7B endpoint already used by the Enterprise real-contract path),
converts its tool calls into `ToolCall` records, records `arguments_observable`,
`observable_state_keys`, token usage and per-step `duration_ms`, and runs the 14 cases
(6 core + 8 edge) with `real_model_call=true` in the report. Then:

1. Publish the per-case table with honest caveats: which checks are N/A for that adapter,
   which failures are benchmark-definition problems, and what a single run can and cannot
   prove.
2. Re-run twice to separate sampling variance from real regression (the `comparison_kind`
   machinery already exists).
3. Only then consider pairwise ranking, and only between runs on the same dataset
   fingerprint.

Constraints: no credential material in the repo; keep working notes technical and
product-focused; `progress.md` is append-only; do not commit or push from inside a
dispatched Codex task.

## Deferred by current scope

Elo; LangChain/LangGraph compatibility; complex statistical experiments; 40-case expansion.
Explanatory walkthroughs are deferred until the user explicitly requests them.
`recovery_success_rate` stays limited to same-tool retries; do not silently widen it to
cross-tool fallback — that changes an existing metric's meaning.
