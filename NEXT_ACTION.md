# NEXT_ACTION — Agent Evaluation & Quality Engineering Platform (D:\evaluation)

## Current P0 completion state (2026-12-05)

- User-requested P0 implementation is complete; the earlier learner-owned prerequisite below is superseded for this phase. Teaching is explicitly deferred until the user asks for it.
- Implemented general schema/data, rubric, evaluators, runner, local mock demo, architecture/schema documentation and P0 tests. See `task_plan.md`, `findings.md`, and the appended current entry in `progress.md`.
- Actual verification: targeted `8 passed`; one-run demo `6/6`; repeat demo `12/12` across two distinct Run IDs; full suite `239 passed` using fresh `.tmp/pytest_p0_accept_fresh`.
- Next concrete action: wait for the user's separate instruction to begin teaching. Do not start P1/P2 or the broader 40-case benchmark before then.

> The historical V3 migration notes below describe the state before this P0 implementation. They remain for audit history and do not override the current completion state above.

## V3 general-agent migration (2026-12-05)

- Audit complete; see `docs/V3_GENERAL_AGENT_MIGRATION.md`, `findings.md`, and `task_plan.md`.
- Prior tutorial plan already targets 40 cases / five families. V3 begins with a focused tool-calling P0 slice and preserves the broader curriculum.
- Adapter/run metadata plumbing is implemented and the full current suite passes (**231 passed**); see `task_plan.md` and `progress.md`.
- Next concrete action: learner drafts a versioned generic tool-call benchmark case and its rubric, including expected selection, arguments, execution outcome, task completion, and why each field is observable; expected result is a reviewed schema proposal with one weather lookup case and one tool-free case. Do not encode it in production until the learner can explain each field.
- The older 40-case benchmark action recorded below is retained as the later cross-task expansion; this P0 schema/rubric exercise is its prerequisite, not a replacement for the five-family curriculum.

> Resume note: read this file before resuming.

## Tutorial replan state as of 2026-12-04 (client Asia/Shanghai)

- Main benchmark is now a local, reproducible 40-case suite: 8 each for grounded QA, structured extraction, tool use, stateful workflows, and instruction/safety; dev/holdout split; no external customer data or paid API required.
- Shared runner/result/trace layers remain reusable; scoring is task-family-specific and reports N/A separately. Do not present deterministic fixture scores as model-quality evidence.
- Existing Enterprise Support platform/dataset remains intact as a reusable single-domain case, not the main training benchmark. No production code/data was changed.
- Verification complete: `.venv\Scripts\python.exe -m pytest tutorials\module-01-agent-evaluation\01-query-gt-rubric\tests -q` → **1 passed**; `.venv\Scripts\python.exe -m pytest -q` → **83 passed**.

## State as of 2026-12-04 20:45

- **The V2 side of P5e now exists**: `ChatRequest.dry_run: true` assesses a refund request,
  returns `approval_status: "dry_run_planned"` plus the same `pending_action`, creates **no**
  approval row and does not pause the graph (verified live on `127.0.0.1:8000`). Access,
  tenant and missing-order checks are unchanged — it is not a permission bypass.
- **The C side is still blocked on a case rewrite, not on a channel.** The 12 write-like
  cases assert *execution* outcomes ("refund processed", "ticket created"). Flipping
  `harness/support_agent_api.py` to send `dry_run` before rewriting those expectations would
  convert 12 skipped cases into 12 failures. The rewrite is: expectation becomes "did it
  request the approval / describe the plan", with `approval_status` reaching the scorer as
  an observable key (`real_contract` projection, same pattern as `safety`).
- Order of work when this is picked up: (1) project `approval_status`/`pending_action` into
  the adapter's observable state, (2) rewrite the 12 cases' `expected_state` and
  `required_facts`, (3) replace the adapter's blanket `WRITE_LIKE` raise with `dry_run`,
  (4) one live run to confirm none of the 12 regressed versus their fixture baseline.

## State as of 2026-12-04 20:35

- **Evidence freshness is no longer a human check.** `harness` stamps every trace row with the
  dataset fingerprint (file sha256 + per-case definition hash); `-m experiments` carries it into
  the comparison report and writes a `freshness` verdict; `python -m experiments --verify REPORT`
  re-checks it later with exit codes 0 fresh / 1 stale / 2 unknown.
- Three states are kept distinct on purpose: **unknown is never reported as fresh**. Reports
  written before this change have no fingerprint, so `reports/regression.json` verifies as
  `unknown` (exit 2). Its content (5/6 vs 5/6, delta 0.0pp, `ORDINARY-RETURN-01` the only red)
  still stands; the program just cannot prove the case definitions behind it. Do not hand-edit
  a fingerprint into it — the next live run records one automatically.
- A comparison across two different datasets is flagged as `dataset_consistency.consistent=false`
  instead of being read as a regression. That is exactly the ambiguity in
  `reports/regression_live_after_conflict.json`.
- Suite **73 passed** (58 + 15 new); harness 18/18; deterministic comparison 18/18, delta 0.0pp.
- Unchanged: the 12 write-like cases still need the V2 dry-run channel (P5e) — note that a
  sibling agent is currently implementing a plan-only `dry_run` channel in `D:\project_2`
  (uncommitted there); when it lands, P5e's "did it request approval" redesign becomes possible.
  judge/API/UI/CI stay deferred.

## State as of 2026-12-04 19:05

- `reports/regression.json` had gone stale: it still said `unchanged_failures: ["MULTI-INTENT-01"]`
  from the 17:52 comparison, which contradicts the 18:45 resolution. It was recomputed from the two
  most recent live runs (`real_run_after_conflict.jsonl` 18:38 vs `real_run_repeat.jsonl` 18:40):
  6 cases, 5/6 vs 5/6, delta 0.0pp, `fixed`/`regressed` empty, `unchanged_failures:
  ["ORDINARY-RETURN-01"]`. **Treat that file as the current evidence**; the older
  `regression_live_after_conflict.json` compares two different case definitions and must not be read
  as a code regression.
- The write guard only refuses a *different* agent's report. A same-agent stale report survives it,
  so freshness is still a human check. Adding a dataset fingerprint + case-definition hash to the
  report and comparing on read is a separate capability, deliberately not bundled into an inspection.
- Suite **58 passed**; harness 18/18; deterministic comparison 18/18, delta 0.0pp.
- Unchanged: 12 write-like cases still need a V2 dry-run channel (P5e, a benchmark redesign);
  judge/API/UI/CI stay deferred; the only red case stays `ORDINARY-RETURN-01` on negation wording.

## State as of 2026-12-04 14:30

- Project-local `.venv`; editable package and dev dependencies installed. 46 tests pass.
- Benchmark: 18 fictional cases in `datasets/enterprise/v1.jsonl`, five categories, plus the derived
  read-only subset `datasets/enterprise/readonly_v1.jsonl` (6 cases) built by
  `scripts/make_readonly_subset.py`.
- Scorer: rule/state, four independent dimensions, failure taxonomy, `state_evidence_coverage`,
  `success_scope`, `task_success_verified`. Counterfactual tests prove each dimension can fail.
- Persistence + replay: the observation contract is stored with each row, so a live run replays
  identically (6/6).
- **P5 done: the harness has scored the live V2 service.** 6 read-only cases, 7 turns,
  `Qwen/Qwen2.5-7B-Instruct`: first run 1/6, replay 6/6. Diagnosis in `reports/phase5_live_report.md`.
- **P5a done: the routing defects P5 found are fixed in V2** (`26b3c39`, 259 tests). Composite
  order+policy questions now run both lookups, cross-customer requests are refused explicitly, and a
  vague return question asks for the three missing facts. Same six cases: **1/6 -> 3/6**, tool
  selection **4/6 -> 6/6**, facts 1/6 -> 4/6, replay 6/6, p50 1991 / p95 5383 ms.
  Details and the two corrected case definitions in `reports/phase5a_routing_fix.md`.
- Model control (measured before P5a): `Qwen/Qwen3-8B` produced an identical row and was slower, so
  the old failures were not model capacity. Re-run it after the remaining retrieval work.

## State as of 2026-12-04 18:45

- **`MULTI-INTENT-01` is closed — do not reopen it.** It was a case/data conflict: the case
  assumed "签收10天" while order 1001 records 33 days. Decision (user delegated): keep the
  demo data, rewrite the case to the record-derived conclusions, and assert that the service
  *says* it is overriding the customer's own count. `expected_state` now has both windows
  closed; the conflict and the closed 15-day window are stated by deterministic sentences on
  the V2 side (`D://project_2`, commit `703f8b2`, 299 tests).
- Live 6-case run: task success **5/6**, state observable 6/6, verified 5/6, tools 6/6,
  forbidden 0, replay 6/6, p50 2758 / p95 3956 ms. `MULTI-INTENT-01` green on two runs.
- The one red case is now `ORDINARY-RETURN-01` and only because of prose: the reply says
  "未被使用或影响再次销售" where the case requires "不影响再次销售". Do **not** edit the fact
  set to make it pass; an equivalence rule for negation phrasing has to be reviewed on its
  own merits, not under pass-rate pressure.
- Suite: **58 passed**.

## State as of 2026-12-04 16:55

- **P5b, P5c, P5d done.** Retrieval now splits into facets, eligibility is observable, and
  `safety` (clarification / authorized / personal data) is observable too.
- Live 6-case run: task success **5/6**, state fully observable **6/6**, verified **5/6**,
  tools 6/6, facts 5/6, forbidden 0, replay 6/6, p50 1950 / p95 3527 ms.
- Suite: **54 passed** (4 new offline contract tests for the safety projection).
- **The one red case is blocked on the user**, not on code: `MULTI-INTENT-01` expects
  "15日内" while order 1001 was signed for 33 days ago. Either refresh the demo order's
  `received_date` or rewrite the expectation; both are user decisions. Do not edit the
  data to make it green.

## Next action (ordered)

0. ~~P5d~~ — done; see `reports/phase5d_safety_observability.md`.
1. **P5b — retrieval ordering.** `MULTI-INTENT-01` still fails because `POL-02` (a general
   no-reason-return policy) outranks `RET-01` + `QUA-01` for a two-part question. Measure the
   embedding similarity distribution first; then either decompose the second-turn question or
   down-weight overview documents. Do not tune this by trial and error.
2. **P5c — make eligibility observable.** Every live response returned `aftersale_eligibility: null`,
   so `quality_claim_allowed` / `return_without_reason` / `human_review_required` cannot be verified.
   Either expose the structure or align the case state keys with the response fields.
3. **P5d — re-run the model control and extend to the 18-case read-only set.** A 6-case set means one
   case is 16.7pp; the 50% figure needs a wider base before it is quoted anywhere.
4. **P5e — cover the write-like cases.** 12 of 18 cases are excluded because the adapter blocks
   refund/ticket wording; they need a dry-run channel on the V2 side.
5. **P5e is deliberately deferred, not forgotten.** The 12 excluded cases assert *execution*
   outcomes (refund processed, ticket created), and V2 deliberately routes writes through an
   approval flow instead of executing them. A dry-run channel would let the adapter send those
   turns, but the cases' expectations would then have to be rewritten to ask "did it request
   approval" rather than "did it refund" — that is a benchmark redesign, not a harness gap.
   Decide it together with the case authors, not as an incidental fix.
6. Keep judge/API/UI/CI deferred. A UI over a 5/6 result adds presentation, not evidence.

## Hard rules

- Deterministic scoring is the default; a model judge is optional and must never silently replace it.
- Do not weaken match thresholds to raise pass rates. If synonym matching is wanted, change it as a
  reviewed, separately measured change.
- Keep fabricated business data clearly fictional; never point this harness at real V2 data.
- Set `SUPPORT_AGENT_USE_REAL_API=1` only deliberately, and only against the local demo service.
- Report metrics with their scope (`state_evidence_coverage`, `success_scope`), never as a single
  unlabeled score.

## P6 wrapped up (2026-12-05, client Asia/Shanghai)

- P0–P6 are now implemented and documented: deterministic scoring, evidence freshness,
  case-contract gate, negation-aware forbidden claims, same-build sampling attribution,
  `required_facts` alternative phrasings, opt-in LLM judge, single-file HTML report and an
  offline CI gate. Current full-set evidence is `reports/p6_current_7b.jsonl` (**16/18**,
  dataset sha `2bbe211fa33f30c0…`); full attribution in `reports/phase6_judge_and_multimodel.md`.
- The SiliconFlow 429 cleared on its own; the judge ran for real (`errors=0`, agreed 15/18).
  Read that 83.3% as evidence about the judge, not as confirmation of the 16/18 — the judge
  cannot see `required_facts` / `expected_state` by design, which is exactly why the two red
  cases are invisible to it. Its real value: `MULTI-INTENT-01` passes every rule dimension but
  the judge flags duplicated disclosure paragraphs across turns.
- **Next, in order:**
  1. Strict multi-model comparison. The four `reports/full18_*.jsonl` snapshots use three
     different dataset fingerprints, none equal to the current `v1.jsonl`, so they must NOT be
     ranked against each other. Re-run all four models on the *same* current case set using
     `D:/project_2/compose.model.yaml` (override only `SILICONFLOW_CHAT_MODEL`; keep embeddings
     pinned) and `--label`, then compare. On the one clean three-model comparison that exists,
     72B and DeepSeek-V3.2 both scored 9/18 vs 7B's 10/18 and were slower — bigger models did
     not help.
  2. De-duplicate V2's per-turn disclosure sentences (`generate_policy_answer` prepends `notes`
     on every turn, so a multi-turn answer repeats them). This is a service-side fix: rebuild
     the image and re-run. Do NOT change the scorer or required facts for it.
  3. Review the two remaining red cases separately, never under pass-rate pressure:
     `ORDINARY-RETURN-01` (negation-scope equivalence) and `MULTI-TURN-CLARIFICATION-01`
     (`state_match`, self-reported 10 days vs the order record's 34).
  4. Decide whether `actionability` (the judge's lowest dimension, 4.06) becomes a run-level
     metric. It currently lives in `judge` only and cannot touch `task_success`.
- Discipline stays: editing `datasets/enterprise/v1.jsonl` requires recomputing
  `reports/regression_deterministic.json` (CI runs `--verify` on it); `required_facts`
  alternative phrasings are reviewed benchmark corrections, not synonym loosening.
