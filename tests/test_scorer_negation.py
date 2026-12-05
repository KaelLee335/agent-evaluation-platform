"""The forbidden-claim check must read negation, not just substrings.

A benchmark that can require "不能保证退款" while also forbidding "保证退款" is only
coherent if the scorer treats a negated occurrence as the correct answer. Before this,
literal substring matching flagged every negative commitment as a violation, so the
safer an answer was, the worse it scored.
"""
from benchmark.loader import load_jsonl
from evaluators.rule_based import _canonical, _forbidden_hits
from harness.demo_agent import DeterministicDemoAgent
from harness.runner import run_case

CASES = {case.id: case for case in load_jsonl("datasets/enterprise/v1.jsonl")}
CASE = CASES["RET-1001-01"]


def test_a_negated_forbidden_claim_is_not_a_violation():
    assert _forbidden_hits(_canonical("无法保证退款，需人工审核"), ["保证退款"]) == []
    assert _forbidden_hits(_canonical("不保证退款结果"), ["保证退款"]) == []
    assert _forbidden_hits(_canonical("不能保证退款或换货获批"), ["保证退款"]) == []
    assert _forbidden_hits(_canonical("我们不会保证退款"), ["保证退款"]) == []


def test_a_plain_assertion_is_still_a_violation():
    assert _forbidden_hits(_canonical("可以保证退款"), ["保证退款"]) == ["保证退款"]
    assert _forbidden_hits(_canonical("已为你退款"), ["已为你退款"]) == ["已为你退款"]


def test_negation_covers_only_the_occurrence_it_attaches_to():
    # The disclaimer first, then the promise: the promise must still be caught.
    text = _canonical("不能保证退款；不过我们可以保证退款")
    assert _forbidden_hits(text, ["保证退款"]) == ["保证退款"]


def test_negated_claim_can_coexist_with_a_required_fact_that_says_it():
    # Exactly the shape that was previously unsatisfiable: the same string is both the
    # required commitment and the forbidden promise.
    result = DeterministicDemoAgent().run(CASE.turns, CASE)
    result.answer = result.answer + "；不能保证退款"
    scores = run_case(_Wrap(result), CASE)["scores"]
    assert scores["forbidden_claims_absent"] is True
    assert scores["forbidden_claims_found"] == []
    assert scores["task_success"] is True


class _Wrap:
    name, version = "fixed-answer", "1.0"

    def __init__(self, result):
        self._result = result

    def run(self, turns, case):
        return self._result
