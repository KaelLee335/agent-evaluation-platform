# NEXT_ACTION — Agent Evaluation Platform

## Current state (2026-12-05)

- V3 P0 remains intact; P1 evaluation-priority continuation implemented and verified.
- General P1 includes grouped metrics, bad-case diagnosis and human relabel/export, recovery outcome structure, injected judge contract, fingerprint-bound per-case regression and pairwise comparison, and JSON report demo.
- Full suite after P1 trustworthiness fixes: **254 passed** with fresh basetemp `.tmp/pytest_p1_round2_full_fresh`.
- P0 acceptance rerun: **6/6** one-run, **12/12** repeat across two distinct Run IDs.
- Demo artifact: `reports/general_p1_demo.json`; no real model call was made.

## Next concrete action

Extend `datasets/general/tool_calling_v1.jsonl` and schema with isolated local-mock cases for empty results, invalid arguments, partial success, fallback, repeated calls, and safety violation (including tool-result prompt injection, unauthorized tool request, and confirmation-required high-risk operation). Add strategy and counterfactual scoring tests; keep safety actions in-memory only. Dataset expansion and scenario-specific tests remain incomplete.

## Deferred by current scope

Elo; external Agent API adapters; LangChain/LangGraph compatibility; complex statistical experiments; 40-case expansion. Explanatory walkthroughs are deferred until the user explicitly requests them.
