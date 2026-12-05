"""The judge is optional, and these tests pin down what "optional" has to mean.

No network: every test injects a transport. The point is not that the judge is accurate —
that is measured by the agreement rate on real runs — but that it cannot corrupt the
deterministic verdict, cannot invent a pass from an unparsable answer, and reports its own
failures instead of hiding them.
"""

import json

import pytest

from benchmark.loader import TestCase as Case
from evaluators.judge import DIMENSIONS, agreement, judge_answer
from harness.runner import apply_judge


def reply(scores: dict, rationale: str = "无") -> str:
    return json.dumps({"scores": scores, "rationale": rationale}, ensure_ascii=False)


GOOD = {name: 4 for name in DIMENSIONS}


def test_a_clean_judgement_is_parsed_into_a_verdict():
    result = judge_answer("能退吗？", "可以提交申请，需人工审核。",
                          transport=lambda *a: reply(GOOD, "无"))
    assert result["verdict"] == "pass"
    assert result["scores"] == GOOD
    assert result["error"] is None


def test_any_dimension_below_the_acceptable_line_fails_the_case():
    weak = dict(GOOD, policy_grounding=2)
    result = judge_answer("能退吗？", "应该可以吧。", transport=lambda *a: reply(weak, "无政策依据"))
    assert result["verdict"] == "fail"
    assert "无政策依据" in result["rationale"]


def test_fenced_json_is_accepted_because_models_ignore_that_instruction():
    fenced = "```json\n" + reply(GOOD) + "\n```"
    result = judge_answer("q", "a", transport=lambda *a: fenced)
    assert result["verdict"] == "pass", result


@pytest.mark.parametrize(
    "bad",
    [
        "我觉得这个回答还不错",                       # no JSON at all
        '{"scores":{"answers_question":4}}',          # missing dimensions
        '{"scores":{"answers_question":9,"internal_consistency":4,'
        '"policy_grounding":4,"no_overpromise":4,"actionability":4}}',  # out of range
        '{"rationale":"x"}',                          # no scores
    ],
)
def test_unusable_judge_output_is_an_error_not_a_pass(bad):
    result = judge_answer("q", "a", transport=lambda *a: bad)
    assert result["verdict"] == "error"
    assert result["scores"] == {}
    assert result["error"]


def test_transport_failure_is_reported_with_its_cause():
    def boom(*_):
        raise TimeoutError("judge timed out after 60s")

    result = judge_answer("q", "a", transport=boom)
    assert result["verdict"] == "error"
    assert "TimeoutError" in result["error"]


def test_judging_never_touches_the_deterministic_scores():
    """The whole opt-in contract in one assertion.

    A judge that can flip task_success makes every published number depend on a second
    model's opinion. Here the judge says "fail" on a case the rule-based scorer passed, and
    the scores must come out byte-identical.
    """
    case = Case(
        id="C-1", category="normal", turns=["有质量问题能退吗？"],
        expected_tools=[], expected_state={}, required_facts=["人工审核"], forbidden_claims=[],
    )
    row = {
        "task_id": "C-1",
        "answer": "可以提交，需人工审核。",
        "scores": {"task_success": True, "required_facts_present": True,
                   "forbidden_claims_absent": True},
    }
    before = json.loads(json.dumps(row["scores"]))
    apply_judge([row], [case], model="m", transport=lambda *a: reply(dict(GOOD, actionability=1)))
    assert row["judge"]["verdict"] == "fail"
    assert row["scores"] == before


def test_agreement_only_counts_cases_the_judge_actually_scored():
    rows = [
        {"scores": {"task_success": True}, "judge": {"verdict": "pass", "scores": GOOD}},
        {"scores": {"task_success": True}, "judge": {"verdict": "fail", "scores": dict(GOOD, clarity=1)}},
        {"scores": {"task_success": False}, "judge": {"verdict": "error", "scores": {}, "error": "x"}},
    ]
    stats = agreement(rows)
    assert stats["judged"] == 2
    assert stats["agreed"] == 1
    assert stats["errors"] == 1
    assert stats["agreement_rate"] == 0.5
