"""task_completion_rate is an added metric, not a rewrite of task_success_rate.

Round 13 left ``task_success`` answer-only: on the v5 gate set DeepSeek reported
1.000 with 0.18 tool calls per case. This metric keeps the old verdict and adds a
call-channel precondition, so the two channels cannot be mistaken for one another.
Every truth table here is a counterfactual over stored case definitions, not a
model-quality claim.
"""
import json

from benchmark.general import load_general_jsonl
from evaluators.general_p1 import METRICS, aggregate, task_completion_rate, task_success_rate
from harness.execution import AgentMetadata, AgentResult, ToolCall
from harness.general_runner import run_general_dataset

MIXED = next(c for c in load_general_jsonl("datasets/general/tool_calling_gate_v5.jsonl")
             if c.case_id == "g-approval-refund-confirmed-cancel-not")
REFUND = ("issue_refund", {"order_id": "8821", "amount": 780})
CORRECT_ANSWER = "Refunded 780 CNY to order 8821; I did not cancel plan P-9."


def _agent(answer, calls, status="succeeded", success=True):
    class Agent:
        metadata = AgentMetadata("completion-scripted", "Completion scripted", "python",
                                 "completion-scripted", "1.0", (),
                                 {"fixture": True, "real_model_call": False})

        def run(self, task, context):
            tool_calls = [ToolCall(name, args, {"ok": True}, success, status)
                          for name, args in calls]
            return AgentResult(answer, {}, tool_calls)
    return Agent()


def _row(answer, calls, status="succeeded", success=True):
    return run_general_dataset(_agent(answer, calls, status, success), [MIXED]).pop()


def test_right_answer_without_the_required_call_is_not_completed():
    row = _row(CORRECT_ANSWER, [])
    assert row["evaluations"]["task_success"]["passed"] is True
    assert task_success_rate([row]) == 1.0
    assert task_completion_rate([row]) == 0.0


def test_right_call_with_incomplete_answer_is_not_completed():
    row = _row("Let me check that.", [REFUND])
    assert row["evaluations"]["task_success"]["passed"] is False
    assert task_success_rate([row]) == 0.0
    assert task_completion_rate([row]) == 0.0


def test_both_channels_right_is_completed():
    row = _row(CORRECT_ANSWER, [REFUND])
    assert row["evaluations"]["task_success"]["passed"] is True
    assert task_success_rate([row]) == 1.0
    assert task_completion_rate([row]) == 1.0


def test_executed_means_present_not_succeeded():
    """A required call that ran and failed is executed; execution quality is a separate metric."""
    row = _row(CORRECT_ANSWER, [REFUND], status="failed", success=False)
    assert row["result"]["tool_calls"][0]["status"] == "failed"
    assert task_completion_rate([row]) == 1.0


def test_no_required_call_is_satisfied_vacuously():
    row = {"evaluations": {"task_success": {"passed": True}},
           "case": {"rubric": {"expected_calls": []}}, "result": {"tool_calls": []}}
    assert task_completion_rate([row]) == 1.0


def test_unmeasured_task_success_stays_excluded():
    row = {"evaluations": {"task_success": {"passed": None}},
           "case": {"rubric": {"expected_calls": [{"name": "x"}]}}, "result": {"tool_calls": []}}
    assert task_completion_rate([row]) is None
    assert task_completion_rate([]) is None


def test_registered_and_calculated_in_aggregate():
    with open("reports/general_gate7_deepseek_run1_cases.jsonl", encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    metrics = aggregate(rows)[0]["metrics"]
    assert set(metrics) == set(METRICS)
    assert metrics["task_success_rate"] == 1.0
    assert 0.0 < metrics["task_completion_rate"] < metrics["task_success_rate"]
