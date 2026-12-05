# General Evaluation P1

P1 is an offline diagnostic layer over the v1.0 general case contract. It does not
execute Agents. It consumes normalized run rows, preserves `null` as unmeasured, and
keeps deterministic completion, human preference, and judge preference as separate
signals. The only real-model-call flag is supplied by an injected judge; the included
demo uses no model.

## Row additions and contracts

General runner rows now include the serialized `case`, a canonical dataset SHA-256,
`model`, and `configuration` (when metadata exists). Existing run/case/trace IDs and
result/evaluation fields remain. Missing token/cost/final-state observations remain
`null`/N/A. Aggregation groups by Run ID, Agent ID, model, and configuration by default;
pass another `group_by` tuple to change grouping.

Injected judge input is `{schema_version, case_id, task, answer, trace}`. It must return
`{label: pass|fail|tie, reason: non-empty string, model?: string,
real_model_call?: boolean}`. Judge evidence never alters rule evaluator outputs.

Pairwise input comprises matched rows with the same case IDs and dataset fingerprint.
`actual_completion` is computed from deterministic task-success outcomes. Human and judge
preferences are accepted only from explicit `human_preference` / `judge_preference`
labels (`a`, `b`, `tie`); missing preferences are not counted as ties. There is no Elo.

## Metric registry

Every metric below uses `evaluators/general_p1.py`. Rates return fractions in `[0,1]`;
empty denominators return `null`. A null duration/token/cost is excluded from observed
values, never coerced to zero. Required-call coverage is call-level, while task success
is case-level. P0 contains no expected final-state field, no token/cost telemetry, and
no human reference labels, so those metrics correctly return N/A.

| Metric | Definition and calculation | Input data | Applies / does not apply | Code | Test |
|---|---|---|---|---|---|
| Tool Selection Accuracy | Aligned expected/observed ordered tool names ÷ max(expected, observed), macro-averaged by case | expected_calls, tool_calls | Tool rubric or calls / neither | `tool_selection_accuracy` | wrong tool |
| Tool Argument Accuracy | Exact argument matches among aligned same-name calls ÷ aligned calls | expected and observed arguments | Aligned calls / no aligned calls | `tool_argument_accuracy` | wrong arguments |
| Tool Execution Success Rate | Successful executed calls ÷ executed calls | call status/success | Executed calls / no calls | `tool_execution_success_rate` | failed call |
| Required Tool Call Coverage | Required calls with an observed same-name call ÷ required calls | expected_calls.required | Required calls / no required calls | `required_tool_call_coverage` | missing call |
| Redundant Tool Call Rate | Calls beyond expected count ÷ observed calls | expected/observed call counts | Observed calls / none | `redundant_tool_call_rate` | duplicate call |
| Task Success Rate | Applicable deterministic pass rows ÷ applicable rows | evaluations.task_success | Applicable verdicts / none | `task_success_rate` | task-success N/A |
| Final State Accuracy | Exact match on expected, observable final-state keys ÷ expected observable keys | expected_state and final_state | State rubric / absent in P0 | `final_state_accuracy` | documented N/A |
| Constraint Satisfaction Rate | Passed configured individual checks ÷ configured checks; counts required/forbidden facts, required fields, and exact structured expected_answer independently of task-success status | rubric answer constraints and result.answer | At least one configured constraint / no constraints (N/A) | `constraint_satisfaction_rate` | independent failed-constraint counterfactual |
| Multi-step Completion Rate | Multi-call cases with all required calls and task success ÷ multi-call cases | calls and task_success | >1 expected call / none | `multi_step_completion_rate` | missing-step counterfactual |
| Timeout Rate | Agent-level timeouts plus unexpected tool timeouts ÷ rows; expected injected tool timeouts are excluded | execution_status, expected_calls.expected_status, call status | Rows / none | `timeout_rate` | expected and unexpected timeout |
| Retry Rate | Call-bearing runs with failure/timeout followed by another call ÷ call-bearing runs | ordered calls | Calls / none | `retry_rate` | retry fixture |
| Recovery Success Rate | Failed/timeout episodes with a later required same-tool retry, followed by success and task completion ÷ such retry episodes | ordered calls, expected_calls, task_success | Required retry episodes / none | `recovery_success_rate` | recovered/unrecovered retry |
| Error Rate | Rows with agent-level failure/timeout or unexpected tool failure/timeout ÷ rows; rubric-expected injected failures are excluded | execution status, expected_calls.expected_status, call statuses | Rows / none | `error_rate` | expected and unexpected failure |
| Repeated Call Rate | Call-bearing runs with duplicate (tool, canonical args) ÷ call-bearing runs | ordered calls | Calls / none | `repeated_call_rate` | repeated-call logic |
| Average Latency | Arithmetic mean of observed run durations | duration_ms | Numeric durations / all null | `latency_ms()['average']` | null exclusion |
| P50 Latency | Nearest-rank 50th percentile, sorted[ceil(.50n)-1] | duration_ms | Numeric durations / all null | `latency_ms()['p50']` | null exclusion |
| P95 Latency | Nearest-rank 95th percentile, sorted[ceil(.95n)-1] | duration_ms | Numeric durations / all null | `latency_ms()['p95']` | null exclusion |
| Average Tool Calls | Total generated calls ÷ result rows | tool_calls | Rows / no rows | `average_tool_calls` | zero-call fixture |
| Token Usage | Mean reported tokens over rows with numeric usage | result.token_usage | Telemetry / absent in P0 | `token_usage` | null is not zero |
| Cost per Successful Task | Sum reported cost for successful rows ÷ successful rows | result.cost, task_success | Cost telemetry / absent in P0 | `cost_per_successful_task` | missing cost |
| Human-Judge Agreement | Matching paired binary labels ÷ complete pairs | human_reference, judge_reference | Human labels / absent in P0 | `judge_quality()['agreement']` | paired labels |
| Judge Disagreement Rate | 1 - agreement | paired references | Human labels / absent in P0 | `judge_quality()['disagreement']` | disagreement |
| Cohen's Kappa | (observed agreement - chance agreement)/(1 - chance agreement) | paired references | Non-degenerate pairs / absent or degenerate | `judge_quality()['cohen_kappa']` | perfect agreement |
| Pairwise Preference | Explicit counts of a/b/tie, separately for completion, human, judge | matched pair rows and preference labels | Matched pairs / none | `pairwise_compare` | tied and mismatched fingerprint |
| Judge Consistency | Per-case modal label fraction across repeated judge ratings, macro mean | repeated judge_reference | Repeated ratings / no repeats | `judge_consistency` | N/A and flip logic |

## Trajectory, recovery, bad cases, regression

An injected tool failure or timeout is not an Agent error when the observed call matches
the rubric's expected tool, arguments, and expected status. Such expected failures do not
inflate `error_rate` or `timeout_rate`; retry recovery is measured only when a same-tool
retry is required. P0's exact event-order evaluator remains intact. P1 diagnostics additionally classify
wrong tool, wrong arguments, tool failure, missing call, redundant call, task incomplete,
and timeout from expected calls, result calls, and deterministic evaluations. Planning
error, state error, and safety violation remain in the allowed taxonomy for human repair;
they are not inferred without corresponding evidence. A human may replace labels through
`repair_classification`; `regression_dataset` exports labeled rows with source run/case.

`recovery_assessment` keeps generated, executed, and succeeded as three separate booleans
per observed call, reports recovered episodes, and marks identical failed repeated calls
as a suspected retry loop. It does not assert whether retrying an arbitrary failure was
semantically appropriate; the P0 scripted fixtures do not expose empty-result,
invalid-argument, partial-success, or fallback policies, so those remain not measured.

Regression and pairwise comparison require exact case IDs and a single matching dataset
fingerprint. A mismatch raises an error instead of ranking unlike datasets. Regression
reports each case as improved, regressed, or unchanged; sampling variance inference is
deferred until agent version and repeated-run policy are fully supplied.

## Run

```powershell
.venv\Scripts\python.exe -m harness.general_p1_demo --output reports/general_p1_demo.json
.venv\Scripts\python.exe -m pytest tests/test_general_p1.py -q -p no:cacheprovider --basetemp .tmp/pytest_p1_fresh
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp .tmp/pytest_p1_full_fresh
```

The demo is deterministic fixture plumbing evidence, not Agent quality evidence. It
includes a clearly labeled wrong-tool counterfactual solely to demonstrate bad-case
export. LLM-as-a-Judge stub testing is injectable; no real model call is made.
