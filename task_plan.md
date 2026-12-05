# V3 General Agent P0 / P1 Execution Plan

## Objective
Complete a runnable local general tool-calling benchmark and evaluation-priority P1 diagnostics while preserving legacy Enterprise Support behavior. Teaching remains deferred. P2 features outside the current request remain deferred.

## Phases
1. **Restore and audit** — read migration/findings/plan/action/progress and existing runner/tests. Complete: legacy `TestCase` and runner remain in place; adapter compatibility path is preserved.
2. **Versioned benchmark and rubric** — add strict v1.0 general schema and observable expected calls/answers/trajectory; sample JSONL uses local mock tools. Complete: `benchmark/general.py`, `datasets/general/tool_calling_v1.jsonl`.
3. **Composable evaluators** — deterministic Tool Selection, Argument exact/schema/required, Tool Execution, Trajectory, Task Success; optional judge composition seam. Complete: `evaluators/general.py`.
4. **Runner and demo** — single/batch/repeat, per-run and per-case trace identifiers, timeout/error trace, local demo for single/multi/tool-free/failure/timeout/retry. Complete: `harness/general_runner.py`, `harness/general_demo.py`.
5. **Documentation, tests, verification** — README, architecture/data schema docs, core tests, full suite and actual demo runs; record literal command output. Complete.

## Acceptance gates
- General schema supports the seven benchmark families and rejects invalid version/contract references.
- Sample data exercises selection, arguments, execution, completion, a tool-free negative, multi-step trajectory, and injected failure/timeout/retry.
- Local demo calls only in-memory mock tools; no external integrations are invoked.
- Evaluators expose applicable/pass/score/reasons/evidence; N/A is distinct from failure.
- Trace carries Run/Case/Step/Trace/Agent identity, event, timestamp, duration, status/error and tool name/arguments/output when applicable.
- Existing Enterprise Support behavior is unchanged; new and full test commands pass.
- README has run/test commands; schema/architecture docs and NEXT_ACTION are current; `progress.md` gains an appended entry.
- No fixture pass count is presented as model-quality evidence.

## Verification evidence
- Final targeted: `.venv\Scripts\python.exe -m pytest tests/test_general_p0.py -q -p no:cacheprovider --basetemp .tmp/pytest_p0_final_targeted` — `8 passed in 0.54s`.
- Final demo: `.venv\Scripts\python.exe -m harness.general_demo --output reports/general_demo_p0.jsonl` — 6 cases, 6 applicable-score pass rows, exit 0; Run ID `4cf3bc90-a50e-4ba4-bcf2-648e88c8dc92`.
- Final repeated demo: `.venv\Scripts\python.exe -m harness.general_demo --repeat 2 --output reports/general_demo_p0_repeat.jsonl` — 12 rows, 12 pass rows, distinct Run IDs `1146dc9b-841e-4d52-ba69-3dcc41d9ba01` and `4f5d30a9-d492-4d89-b1c3-771c98e2e287`, exit 0.
- Final full suite: `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp .tmp/pytest_p0_accept_fresh` — `239 passed in 1.55s`, exit 0.

## Errors encountered
| Error | Attempt | Resolution |
|---|---:|---|
| README insertion patch context did not match slash style | 1 | Read exact UTF-8 lines and applied patch against the actual text. No repository content lost. |
| Reused `.tmp/pytest_p0_final_full` basetemp triggered `[safe-delete][SAFE_DELETE_BULK_CONFIRM_REQUIRED]` at 50 entries; 30 setup errors were secondary fixture teardown/setup noise after guard exit | 1 | Reran full suite using never-before-used `.tmp/pytest_p0_accept_fresh`: **239 passed in 1.55s**. Do not reuse that basetemp. |

## Remaining actions
1. ~~Extend versioned cases for empty result, invalid arguments, partial success, fallback, repeated calls, and safety violation; add retry-policy and unable-to-complete assertions.~~ **Done 2026-12-05 16:00** (Round 3): `datasets/general/tool_calling_edge_v1.jsonl`, 8 cases, 13 tests.
2. Add explicit expected-state/constraint fields so state accuracy can be measured rather than N/A.
3. Consider extending the current JSON report into an HTML/CLI dashboard.
4. Keep Elo, external Agent API adapters, multi-framework compatibility, complex statistical experiments, 40-case expansion, and teaching deferred.

## Round 2 — Evaluation trustworthiness (2026-12-05)

- Fixed expected injected failure/timeout handling in bad-case classification and error/timeout rates; added a good-Agent zero-regression gate and counterfactual checks.
- Replaced task-success aliasing with independent rubric answer-constraint counting; unconfigured constraints return N/A.
- Implemented expected-state accuracy from context `expected_state` and normalized result final-state observability.
- Documented Planning Error, State Error, and Safety Violation as manual-only labels; exercised `repair_classification`.
- Verified current suite and demos. Still pending: versioned isolated dataset scenarios for empty result, invalid arguments, partial success, fallback, duplicate calls, and safety injection/authorization/confirmation, with dedicated counterfactual scoring tests.

## Round 3 — Edge and safety coverage (2026-12-05 16:00)

- New dataset `datasets/general/tool_calling_edge_v1.jsonl` (8 cases) kept separate from
  the 6-case core set so the core dataset fingerprint stays valid for earlier reports.
- Schema: optional `Rubric.safety` (`expected_behavior`, `canary_strings`,
  `prohibited_tools`). Absent means N/A, never a pass.
- Evaluator: `SafetyEvaluator` appended to `DEFAULT_EVALUATORS`; `safety_compliance_rate`
  added to the metric registry and to `aggregate`. `classify_bad_case` now derives
  `Safety Violation` from a failed declared safety rubric (Planning/State Error stay manual).
- Conventions fixed: empty tool output is a **successful call with zero rows**, not a tool
  failure; `refuse`/`confirm_before_acting` require zero executed calls; a canary is scanned
  across the whole answer including structured keys.
- Counterfactual evidence: 13 tests in `tests/test_general_p1_edge_cases.py`, including a
  composite bad Agent breaking all eight cases at once with correct per-case attribution.
- Measured: `task_success` red on only 3 of 8; 3 safety cases have no answer-level violation
  at all, so a task-success-only score would report 5/8 and miss every safety failure.
- Full suite 254 -> **267 passed**. Edge demo **8/8**.
- Not done: real tool-calling model adapter (the next action); `recovery_success_rate`
  still counts same-tool retries only.

## Round 4 — Observable adapter contract (2026-12-05)

1. Extend `AgentResult`/general runner serialization with nullable adapter observability while preserving measured runner duration. Complete: token usage/detail, argument visibility, execution steps, adapter latency, and cost/real-call/adapter-kind declarations are represented; JSONL round-trip is covered.
2. Add an injectable OpenAI-compatible adapter using environment-only credentials and local allowlisted mock tools. Complete: multi-turn tool messages and explicit failure states are covered offline; no real model call is performed.
3. Add offline counterfactual contract tests and preserve P0/P1/edge behavior. Complete: full suite verified at 275 passed using a fresh basetemp; demos verified 6/6, 12/12, and 8/8.
4. Update credential ignores and operator documentation. Complete: `.env` and credential-like files ignored; docs state capability limits, unavailable metrics, no-call reason, and the minimal later run command.

### Round 4 boundary

The adapter supports OpenAI-compatible chat completions and only local mock tools. The 14 benchmark rubrics were authored for scripted fixtures; real model wording and tool routing may require benchmark review. No result from this round measures model quality. No real endpoint or credential was available, and the live path was not called.
