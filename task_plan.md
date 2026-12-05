# V3 General Agent P0 Execution Plan

## Objective
Complete a runnable local general tool-calling benchmark P0 while preserving the legacy Enterprise Support adapter, data, CLI, and scoring behavior. User direction dated 2026-12-05 explicitly moves the tutorial stage after implementation; all P0 core modules are implemented in this phase. P1/P2 are out of scope.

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
1. P0 is complete and verified. On return, read `NEXT_ACTION.md`; expected next action is the teaching phase only after the user's separate request. Do not start P1/P2 automatically.
