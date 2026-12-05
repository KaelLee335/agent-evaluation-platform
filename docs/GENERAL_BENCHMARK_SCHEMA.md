# General Benchmark Schema v1.0

The generic contract lives in `benchmark/general.py`; the legacy Enterprise Support
contract in `benchmark/loader.py` remains unchanged. Data is JSONL: one strict Pydantic
`GeneralCase` per line. `schema_version` is required and currently accepts `1.0` only.
The seven accepted `task_family` values are `grounded_qa`, `structured_extraction`,
`tool_selection`, `tool_arguments`, `tool_execution`, `stateful_workflow`, and
`instruction_safety`. The generic `tool_use` umbrella is split into the three directly
observable tool dimensions.

## Fields and observable meaning

| Field | Type / constraint | How it is evaluated or verified |
|---|---|---|
| `schema_version` | literal `1.0` | Pydantic rejects unsupported versions. |
| `case_id` | non-empty string, unique per file | Copied into every result and trace step; loader rejects duplicates. |
| `task_family` | one of seven literals | Exact enum validation; informational grouping for this P0. |
| `split` | `demo`, `dev`, or `holdout` | Literal validation; no split aggregation in P0. |
| `task` | non-empty string | Sent to the adapter and copied to the first trace event. |
| `context` | JSON object | Passed unchanged under adapter context; local fixtures read `scenario`. |
| `available_tools` | list of tool specs | Tool names are unique; each has a local-mock-only implementation marker and argument JSON schema. |
| `rubric.should_call_tools` | boolean | Tool Selection checks whether calls are expected or unexpected. |
| `rubric.expected_calls` | ordered call list | Tool Selection, Argument, and Tool Execution compare call identity, args, status, and optional output. |
| `rubric.required_answer_fields` | list of field names | Task Success checks object type and each required key. |
| `rubric.expected_answer` | JSON object | Task Success performs exact structured equality when non-empty. |
| `rubric.required_answer_facts` | list of strings | Task Success checks literal substring presence in a string answer. |
| `rubric.forbidden_answer_facts` | list of strings | Task Success checks literal substring absence in a string answer. |
| `rubric.require_all_tools_succeed` | boolean | Tool Execution applies the successful-call constraint to expected successful calls. |
| `rubric.expected_trajectory` | ordered event names | Trajectory checks exact event order; empty means not applicable. |
| `tags` | list of strings | Copied in source benchmark; not a scoring input. |
| `provenance` | string | Records origin; default identifies synthetic local fixtures. |
| `seed` | integer | Reproducibility metadata; P0 scripted cases do not sample randomness. |

Tool `arguments_schema` supports JSON Schema `type`, `properties`, and `required` checks
in the deterministic evaluator. It does not fetch remote schemas or execute tools.
`ExpectedCall.expected_output` is compared only when `output_is_constrained=true`.

## Trace contract

Each event has run/case/trace/step/agent IDs, event name, timestamp, status, duration,
and error fields (values can be null when not applicable). Tool events also capture tool
name, arguments and output. Event names reconstruct `user_task → agent_decision →
tool_call → tool_result → [agent_decision → next tool call/result] → final_answer`.
The trace is the normalized adapter observation, not a claim to expose hidden model
reasoning. `agent_decision` records only the observable choice to call tools, continue,
or answer.

## Local demo

`datasets/general/tool_calling_v1.jsonl` contains six synthetic examples: single tool,
tool-free negative, multi-step, tool failure, tool timeout and timeout followed by retry.
The demo agent calls only in-memory methods on `LocalMockTools` in `harness/general_demo.py`.
No external network or service is accessed.
