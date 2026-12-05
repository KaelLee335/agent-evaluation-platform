# Repository Findings

## Existing architecture
- `benchmark/loader.py`: Pydantic v2 JSONL schema, currently enterprise-shaped (`normal/boundary/exception/permission/multi_turn`, turns, expected tools/state/facts/claims).
- `harness/execution.py`: lightweight `AgentResult`, `ToolCall`, and `AgentAdapter` protocol; adapter contract currently `run(turns, case)` and metadata is only name/version.
- `harness/runner.py`: single/batch execution, per-case trace UUID, timeout handling, scoring, SQLite replay, JSONL output. It lacks a run-level ID and the ThreadPool timeout context may wait for a stuck task at context exit.
- `harness/demo_agent.py`: deterministic fixture that derives answer/state/tool calls from expected values; useful for pipeline tests only.
- `harness/support_agent_api.py` + `harness/real_contract.py`: substantial V2 HTTP and response projection logic; clearly enterprise-specific and reusable as one adapter, not the generic contract.
- `evaluators/rule_based.py`: useful deterministic state/tool/fact/forbidden-claim scoring, but semantics are support-domain-shaped and combined; should be decomposed behind common evaluator I/O.
- `evaluators/judge.py`: opt-in second opinion with explicit error handling and invariant that it does not mutate rule scores; support-oriented prompt/dimensions.
- `experiments/`, `app/storage/sqlite_store.py`, `scripts/build_report.py`, `reports/`: existing freshness-aware regression, SQLite trace persistence, HTML reporting and evidence. Reuse and extend instead of replacing.
- Tests cover benchmark loader, runner, regression/freshness, adapter safety, evaluator discrimination, judge, real response contracts and report rendering. Latest README claims 230 passed (2026-12-05); that is historical evidence, not re-run in this phase.

## Existing generalized direction / conflict check
- `NEXT_ACTION.md` asks the learner to create a 40-case general benchmark. The new product request broadens priority to tool-calling agents and requests P0 implementation. Migration should align those rather than overwrite the course plan; preserve the planned 40-case suite as a later mixed-task benchmark, with a smaller tool-calling P0 slice first.
- No `docs/V3_GENERAL_AGENT_MIGRATION.md` existed at audit time.

## Strong reuse candidates
Agent isolation principle, JSONL loading patterns, result/trace persistence and replay, freshness fingerprinting, deterministic demo concept, report builder, offline CI, existing support API adapter as a sample, and regression comparison.

## Coupling and risks
Enterprise business coupling lives in dataset schema/categories, textual rubric fields, state projection, forbidden-claim matching, judge prompt, CLI environment variables, and report vocabulary. The main compatibility risk is changing existing JSONL contracts or scorer semantics; add a generic versioned contract alongside the current one and migrate incrementally.

## General tool-calling P0 implementation (2026-12-05)
- Kept legacy `benchmark/loader.py`, `harness/runner.py`, and Enterprise Support invocation path in place. Added isolated `benchmark/general.py`, `evaluators/general.py`, and `harness/general_runner.py` for generic versioned cases.
- Schema version is strict `1.0`; its seven task-family identifiers preserve the previously planned grounded QA, extraction, stateful workflow and instruction/safety families, while decomposing the old umbrella `tool_use` family into explicit selection, arguments and execution families. The P0 sample exercises selection, argument accuracy, execution, task completion, no-tool negative, multi-step trajectory, failure, timeout, and retry.
- Local demo runs use only the in-memory methods in `harness/general_demo.py`. The timeout/failure labels in these scripted fixture scenarios are deliberately injected outcomes and do not represent external tool reliability.
- Trace reconstructs task → observable agent decision → tool call/result → next observable decision → final answer. It does not claim access to private model reasoning. Run IDs are shared across one dataset batch and differ on repetition; every case has a trace ID and every event a step ID.
- Evaluators return `applicable`, nullable `score`/`passed`, reasons and evidence. Empty trajectory criteria and an unconfigured judge report N/A, not zero. LLM judge is only an injected callable seam; no model request was made.

### Initial actual commands and outputs
```text
.venv\Scripts\python.exe -m pytest tests/test_general_p0.py -q -p no:cacheprovider --basetemp .tmp/pytest_p0_targeted
...... [100%]
6 passed in 0.26s

.venv\Scripts\python.exe -m harness.general_demo --output reports/general_demo_p0.jsonl
{"cases": 6, "passed_all_applicable": 6, "runs": ["6ce1bb35-18a9-453d-a741-5702302bcd3c"], "output": "reports/general_demo_p0.jsonl"}
exit_code=0

.venv\Scripts\python.exe -m harness.general_demo --repeat 2 --output reports/general_demo_p0_repeat.jsonl
{"cases": 12, "passed_all_applicable": 12, "runs": ["c0a98a85-3fa1-4db1-b0aa-0abb74937634", "cd6301bb-12fd-4766-aa56-a8b5c6e8525e"], "output": "reports/general_demo_p0_repeat.jsonl"}
exit_code=0

.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp .tmp/pytest_p0_full
........................................................................ [ 30%]
........................................................................ [ 60%]
........................................................................ [ 91%]
.....................                                                    [100%]
237 passed in 1.70s
exit_code=0
```
Those outputs preceded a small trace refinement adding explicit `agent_decision: answer` after each final tool result and a couple of additional assertion cases. Final verification after those changes is appended below before handoff. Fixture pass rows verify rule and trace wiring only; they are not model-quality or benchmark-performance claims.

### Final verification after the trace/evaluator refinements
```text
.venv\Scripts\python.exe -m pytest tests/test_general_p0.py -q -p no:cacheprovider --basetemp .tmp/pytest_p0_final_targeted
........                                                                 [100%]
8 passed in 0.54s

.venv\Scripts\python.exe -m harness.general_demo --output reports/general_demo_p0.jsonl
{"cases": 6, "passed_all_applicable": 6, "runs": ["4cf3bc90-a50e-4ba4-bcf2-648e88c8dc92"], "output": "reports/general_demo_p0.jsonl"}
exit_code=0

.venv\Scripts\python.exe -m harness.general_demo --repeat 2 --output reports/general_demo_p0_repeat.jsonl
{"cases": 12, "passed_all_applicable": 12, "runs": ["1146dc9b-841e-4d52-ba69-3dcc41d9ba01", "4f5d30a9-d492-4d89-b1c3-771c98e2e287"], "output": "reports/general_demo_p0_repeat.jsonl"}
exit_code=0

.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp .tmp/pytest_p0_accept_fresh
........................................................................ [ 30%]
........................................................................ [ 60%]
........................................................................ [ 90%]
.......................                                                  [100%]
239 passed in 1.55s
exit_code=0
```

An intermediate re-run reused `.tmp/pytest_p0_final_full` (50 entries) and triggered
`[safe-delete][SAFE_DELETE_BULK_CONFIRM_REQUIRED]`, producing 30 secondary setup errors
after the guard exited. This was environmental noise. The final full run used the fresh
`.tmp/pytest_p0_accept_fresh` path and passed.
