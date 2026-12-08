# Dashboard design references

Checked 2026-12-08. Original local HTML/CSS/JavaScript implementation; no upstream code or brand assets copied.

- Langfuse: https://langfuse.com/docs/evaluation/overview — workspace sidebar, evaluation-to-trace navigation, explicit score channels.
- Braintrust: https://www.braintrust.dev/foundations/how-to-analyze-your-eval-results — experiment selection, aggregate metrics and drill-down to individual cases.

Implementation: dashboard/app.py serves saved run records, dashboard/index.html renders a responsive workspace. It supports task_id/scores and case_id/evaluations schemas. Search, failure filter, trace drawer, JSON export, refresh, and mobile layout work offline. API binds only to localhost. Task and state channels retain separate denominators. No model calls are initiated by the dashboard.

Verification: Playwright Chromium at 1500x1100 and 390x844; 4 real-run rows, 1 failing row, drawer content, no JavaScript errors. Existing core suite excludes the separately configured oss_bug_lab.
