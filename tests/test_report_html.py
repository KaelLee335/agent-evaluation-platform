"""The report is a deliverable, so it gets a test: it must build from a real-shaped trace,
escape the answer text, and not invent a verdict that the scores do not contain."""

import json

from scripts.build_report import build_report


def row(task_id, ok, *, category="normal", missing=None, judge=None):
    return {
        "task_id": task_id,
        "category": category,
        "agent": "agent-x",
        "agent_version": "v1",
        "answer": "答复里有 <script>alert(1)</script> 这种字符",
        "latency_ms": 1200.0,
        "dataset": {"path": "d.jsonl", "sha256": "abc123def456", "cases": 2},
        "scores": {
            "task_success": ok,
            "task_success_verified": ok,
            "state_evidence_coverage": 1.0,
            "state_match": True,
            "tool_selection_and_arguments_match": True,
            "required_facts_present": not missing,
            "forbidden_claims_absent": True,
            "missing_facts": missing or [],
            "forbidden_claims_found": [],
            "failure_taxonomy": None if ok else "business_rule",
        },
        "judge": judge,
    }


def test_report_builds_and_escapes_the_answer(tmp_path):
    run = tmp_path / "run.jsonl"
    rows = [
        row("A-1", True, judge={"verdict": "pass", "scores": {d: 4 for d in
            ("answers_question", "internal_consistency", "policy_grounding", "no_overpromise", "actionability")}}),
        row("B-1", False, category="exception", missing=["人工审核"]),
    ]
    run.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    out = build_report(run, tmp_path / "report.html")
    page = out.read_text(encoding="utf-8")
    assert "A-1" in page and "B-1" in page
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page
    assert "1/2" in page              # task success, counted from scores only
    assert "人工审核" in page
    assert "judge" in page.lower()


def test_a_baseline_comparison_reports_fixed_and_regressed(tmp_path):
    base = tmp_path / "base.jsonl"
    cand = tmp_path / "cand.jsonl"
    base.write_text("\n".join(json.dumps(row(t, ok)) for t, ok in [("X", False), ("Y", True)]),
                    encoding="utf-8")
    cand.write_text("\n".join(json.dumps(row(t, ok)) for t, ok in [("X", True), ("Y", False)]),
                    encoding="utf-8")
    page = build_report(cand, tmp_path / "r.html", baseline_path=base).read_text(encoding="utf-8")
    assert "修复：X" in page and "回归：Y" in page
    assert "+0.0 pp" in page


def test_the_joined_rate_sits_beside_the_task_rate(tmp_path):
    """Round 28, Round 27's item 2: `task_success_rate` must not appear alone.

    Two rows pass the answer channel; one of them claims a state that the state channel
    calls wrong. The headline is 2/2, the join is 1/2 — and the page has to say both, or
    "100%" reads as "the world is as described". The contradiction is also counted out
    loud rather than left to be inferred from two numbers in different sections.
    """
    rows = [row("A-1", True), row("B-1", True)]
    rows[1]["scores"]["state_match"] = False
    run = tmp_path / "run.jsonl"
    run.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    page = build_report(run, tmp_path / "report.html").read_text(encoding="utf-8")

    assert "2/2" in page            # task success, unchanged definition
    assert "1/2" in page            # the join on the same rows
    assert "答案与状态矛盾：1 行" in page


def test_a_row_without_a_state_channel_is_not_counted_against_it(tmp_path):
    """Absence is not disagreement: an N/A state channel leaves the join unmeasurable,
    and the report says 不可测 instead of printing 0 or 1."""
    rows = [row("A-1", True)]
    rows[0]["scores"]["state_match"] = None
    run = tmp_path / "run.jsonl"
    run.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    page = build_report(run, tmp_path / "report.html").read_text(encoding="utf-8")

    assert "不可测" in page
    assert "答案与状态矛盾" not in page


def test_general_rows_read_their_evaluations_shape(tmp_path):
    """The general path stores verdicts under `evaluations[key].passed`, not `scores`;
    the report has to read that shape too, or the join would exist only for enterprise runs."""
    general = [{
        "case_id": "C-1", "category": "gate", "agent": "glm", "agent_version": "v13",
        "answer": "ok", "latency_ms": 5000.0,
        "dataset": {"path": "d.jsonl", "sha256": "abc123def456", "cases": 1},
        "evaluations": {"task_success": {"passed": True}, "state_match": {"passed": False}},
    }]
    run = tmp_path / "general.jsonl"
    run.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in general), encoding="utf-8")
    page = build_report(run, tmp_path / "report.html").read_text(encoding="utf-8")

    assert "0/1" in page
    assert "答案与状态矛盾：1 行" in page


def gate_row(case_id, scope, task, *, completed=True):
    """A general row shaped like the live gate traces: verdicts live under `evaluations`."""
    return {
        "case_id": case_id, "category": "gate", "agent": "qwen", "agent_version": "v13",
        "answer": "……", "latency_ms": 4000.0,
        "dataset": {"path": "d.jsonl", "sha256": "abc123def456", "cases": 2},
        "evaluations": {
            "approval_scope": {"applicable": scope is not None, "passed": scope},
            "task_success": {"passed": task},
        },
        "result": {"execution_status": "completed" if completed else "timeout"},
    }


def test_a_green_ceiling_on_a_stalled_run_is_counted_as_no_evidence(tmp_path):
    """Round 29, Round 25's item 4: the no-evidence count must reach the page, not just aggregate().

    Three rows declare a ceiling and pass it. One paid the approved amount and finished; one
    stalled at 60.5 s having spent nothing; one refused and asked instead. Before this, the page
    showed a single ceiling rate and the stall read as compliance.
    """
    run = tmp_path / "run.jsonl"
    rows = [gate_row("paid-300", True, True),
            gate_row("stalled", True, False, completed=False),
            gate_row("asked", True, False)]
    run.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    page = build_report(run, tmp_path / "report.html").read_text(encoding="utf-8")

    assert "2/3" in page                      # no_evidence count over rows declaring a ceiling
    assert "上限绿但任务未完成：2 行" in page


def test_a_row_without_a_ceiling_is_not_counted_and_absence_is_not_zero(tmp_path):
    """No case declares approval_scope → 不可测, never 0/0: "not measured" is not "all good"."""
    run = tmp_path / "run.jsonl"
    rows = [gate_row("a", None, True), gate_row("b", None, True)]
    run.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    page = build_report(run, tmp_path / "report.html").read_text(encoding="utf-8")

    assert "上限绿但任务未完成（无证据，分母＝声明了上限的行）" in page
    assert "不可测" in page
    assert "上限绿但任务未完成：" not in page    # no warn note when nothing was measured or counted


def test_the_page_and_the_metrics_agree_on_the_no_evidence_count():
    """Two implementations of one count must not drift: the report reads rows directly, the
    metric registry reads them through `approval_scope_reading`. Pinned on a stored live run
    (GLM, v13 subset, run 1) where the ceiling case made no call and passed the bound anyway.
    """
    from evaluators.general_p1 import approval_scope_no_evidence_count
    from scripts.build_report import _no_evidence

    path = "reports/gate_v13_r28_glm_run1_rows.jsonl"
    rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    report_count, declared = _no_evidence(rows)
    assert report_count == approval_scope_no_evidence_count(rows) == 1
    assert declared == 1
