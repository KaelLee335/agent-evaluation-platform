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
