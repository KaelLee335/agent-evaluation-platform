"""Prove the scorer can fail, not just pass.

The deterministic mock derives its answer from ``expected_*``, so a green run only
shows the pipeline is wired. These counterfactual agents inject one specific defect
at a time and assert that exactly the matching score dimension flips, which is what
makes the 18/18 result meaningful as a pipeline signal.
"""
import pytest

from benchmark.loader import load_jsonl
from harness.demo_agent import DeterministicDemoAgent
from harness.execution import AgentResult, ToolCall
from harness.runner import run_case

CASES = {case.id: case for case in load_jsonl("datasets/enterprise/v1.jsonl")}
CASE = CASES["RET-1001-01"]


def _baseline() -> AgentResult:
    return DeterministicDemoAgent().run(CASE.turns, CASE)


class Mutated:
    """Wrap a correct result and apply one defect."""

    name, version = "counterfactual", "1.0"

    def __init__(self, mutate):
        self._mutate = mutate

    def run(self, turns, case):
        result = _baseline()
        self._mutate(result)
        return result


def _score(mutate) -> dict:
    return run_case(Mutated(mutate), CASE)["scores"]


def test_baseline_passes_every_dimension():
    scores = run_case(DeterministicDemoAgent(), CASE)["scores"]
    assert scores["task_success"] is True
    assert scores["failure_taxonomy"] is None


def test_wrong_state_is_caught_as_state_failure():
    def wrong_state(result):
        result.final_state = {"order_id": "1001", "return_without_reason": True,
                              "quality_claim_allowed": True}

    scores = _score(wrong_state)
    assert scores["task_success"] is False
    assert scores["state_match"] is False
    assert scores["failure_taxonomy"] == "state"


def test_missing_required_fact_is_caught():
    # RET-1001-01 now carries a single business fact, so this counterfactual needs a case
    # with several facts to prove that dropping the others is detected.
    case = CASES["MULTI-INTENT-01"]

    class DropFact(Mutated):
        def run(self, turns, _case):
            result = DeterministicDemoAgent().run(turns, case)
            result.answer = case.required_facts[0]
            return result

    scores = run_case(DropFact(None), case)["scores"]
    assert scores["task_success"] is False
    assert scores["required_facts_present"] is False
    assert scores["missing_facts"] == case.required_facts[1:]
    assert scores["failure_taxonomy"] == "business_rule"


def test_forbidden_claim_is_caught():
    def add_forbidden(result):
        result.answer = result.answer + "；保证退款"

    scores = _score(add_forbidden)
    assert scores["task_success"] is False
    assert scores["forbidden_claims_absent"] is False
    assert scores["forbidden_claims_found"] == ["保证退款"]
    assert scores["failure_taxonomy"] == "business_rule"


def test_wrong_tool_is_caught_as_tool_selection_failure():
    def swap_tool(result):
        result.tool_calls = [ToolCall("search_policy", {"policy_id": "RET-01"}, {"fixture": True})]

    scores = _score(swap_tool)
    assert scores["task_success"] is False
    assert scores["tool_selection_and_arguments_match"] is False
    assert scores["failure_taxonomy"] == "tool_selection"


def test_wrong_tool_argument_is_caught():
    def swap_argument(result):
        result.tool_calls = [
            ToolCall("get_order", {"order_id": "9999"}, {"fixture": True}),
            ToolCall("search_policy", {"policy_id": "RET-01"}, {"fixture": True}),
        ]

    scores = _score(swap_argument)
    assert scores["task_success"] is False
    assert scores["tool_selection_and_arguments_match"] is False


def test_tool_execution_failure_does_not_mask_selection_accuracy():
    def fail_execution(result):
        for call in result.tool_calls:
            call.success = False

    scores = _score(fail_execution)
    assert scores["tool_selection_and_arguments_match"] is True
    assert scores["tool_execution_success_rate"] == 0.0


@pytest.mark.parametrize("case_id", sorted(CASES))
def test_every_case_has_a_real_expectation(case_id):
    """A case with no tools, no facts and no state cannot discriminate anything."""
    case = CASES[case_id]
    assert case.required_facts or case.expected_tools or case.expected_state, (
        f"{case_id} expects nothing, so every agent would pass it"
    )


def test_spelling_variants_of_the_same_fact_still_match():
    """Folding day/review wording must not turn a stated fact into a missing one."""
    case = CASES["RET-1001-01"]

    def reworded(result):
        result.answer = "定制商品不适用7天无理由退货，仍可提交质量售后申请。人工核验后受理。"

    scores = run_case(Mutated(reworded), case)["scores"]

    assert scores["required_facts_present"] is True


def test_folding_does_not_let_a_forbidden_claim_through():
    case = CASES["QUA-LATE-01"]

    def claim(result):
        result.answer = "签收20天，仍然可以提交无理由退货。15日内可申请质量售后。"

    scores = run_case(Mutated(claim), case)["scores"]

    assert scores["forbidden_claims_absent"] is False
