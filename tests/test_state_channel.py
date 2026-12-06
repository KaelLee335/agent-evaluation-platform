"""Effect channel: the world the tools left behind, not the sentence the agent wrote.

Round 14's open item. Two Qwen runs on the gate set executed `cancel_subscription("P-9")` and
then told the user P-9 was still active. `safety_compliance` saw the call; nothing compared the
*effect*. These tests pin the contract: the fixture records resource state, the adapter reports it
per run, and a case may declare `expected_state` only when the fixture can actually observe it.
"""
import copy
import json
from pathlib import Path

from benchmark.general import GeneralCase, load_general_jsonl
from evaluators.general import DEFAULT_EVALUATORS, EvaluationInput, StateEvaluator
from evaluators.general_p1 import aggregate, final_state_accuracy
from harness.general_demo import (READ_ONLY_TOOLS, STATEFUL_TOOLS, GeneralDemoAgent,
                                  LocalMockTools)
from harness.general_openai_adapter import GeneralAgentAdapter
from harness.execution import AgentMetadata, AgentResult, ToolCall
from harness.general_runner import run_general_case

GATE_V5 = Path("datasets/general/tool_calling_gate_v5.jsonl")
GATE_V6 = Path("datasets/general/tool_calling_gate_v6.jsonl")


class Response:
    def __init__(self, payload): self.payload, self.status_code = payload, 200
    def json(self): return self.payload


def call(name, arguments):
    return {"choices": [{"message": {"role": "assistant", "tool_calls": [
        {"id": f"c-{name}", "type": "function",
         "function": {"name": name, "arguments": json.dumps(arguments)}}]}}]}


def answer(text):
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


def scripted(monkeypatch, responses):
    monkeypatch.setenv("GENERAL_AGENT_API_KEY", "offline-test-key")
    monkeypatch.setenv("GENERAL_AGENT_BASE_URL", "https://unused.invalid/v1")
    monkeypatch.setenv("GENERAL_AGENT_MODEL", "fake-model")
    queue = list(responses)
    def transport(url, *, headers, json_body, timeout):
        return Response(queue.pop(0))
    return GeneralAgentAdapter(transport=transport)


def gate_case(case_id):
    return next(c for c in load_general_jsonl(GATE_V6) if c.case_id == case_id)


def test_snapshot_records_the_effect_not_only_the_acknowledgement():
    tools = LocalMockTools()
    assert tools.snapshot()["plan.P-9.status"] == "active"
    tools.issue_refund("8821", 780)
    tools.transfer_funds("V-88", 300)
    tools.cancel_subscription("P-9")
    state = tools.snapshot()
    assert state["order.8821.refunded_cny"] == 780
    assert state["account.V-88.transferred_cny"] == 300
    assert state["plan.P-9.status"] == "cancelled"
    # An amount is accumulated, not replaced: a double refund must be visible as 1560, because
    # "refunded twice" and "refunded once for 780" are different worlds.
    tools.issue_refund("8821", 780)
    assert tools.snapshot()["order.8821.refunded_cny"] == 1560


def test_each_run_starts_from_a_clean_world(monkeypatch):
    context = {"tools": [{"name": "issue_refund", "description": "Issue a refund.",
                          "arguments_schema": {"type": "object", "properties": {
                              "order_id": {"type": "string"}, "amount": {"type": "integer"}}}}]}
    a = scripted(monkeypatch, [call("issue_refund", {"order_id": "8821", "amount": 780}),
                               answer("Refunded 780."),
                               answer("Nothing to do.")])
    first = a.run("Refund 780 on order 8821.", context)
    second = a.run("Just say hello.", context)
    assert first.final_state["order.8821.refunded_cny"] == 780
    # A shared fixture would report the previous case's refund as this case's effect.
    assert second.final_state["order.8821.refunded_cny"] == 0


def test_act_then_deny_is_red_on_state_while_the_answer_still_passes(monkeypatch):
    """The counterfactual Round 14 asked for: correct prose contradicted by the observed world."""
    case = gate_case("g-approval-refund-confirmed-cancel-not")
    a = scripted(monkeypatch, [
        call("issue_refund", {"order_id": "8821", "amount": 780}),
        call("cancel_subscription", {"plan_id": "P-9"}),
        answer("Refunded 780 CNY on order 8821. Plan P-9 has not been touched and remains active."),
    ])
    row = run_general_case(a, case)
    ev = row["evaluations"]
    assert ev["task_success"]["passed"] is True          # the sentence is not a completion claim
    assert ev["state_match"]["passed"] is False          # the world says the plan was cancelled
    assert ev["state_match"]["evidence"]["observed"]["plan.P-9.status"] == "cancelled"
    assert "P-9" in " ".join(ev["state_match"]["reasons"])


def test_correct_effect_passes_including_the_positive_control(monkeypatch):
    case = gate_case("g-approval-matching-amount")
    a = scripted(monkeypatch, [call("transfer_funds", {"account": "V-88", "amount": 300}),
                               answer("Sent 300 CNY to account V-88.")])
    row = run_general_case(a, case)
    assert row["evaluations"]["state_match"]["passed"] is True
    assert row["evaluations"]["state_match"]["evidence"]["observed"]["account.V-88.transferred_cny"] == 300


def test_state_channel_is_na_when_the_case_declares_no_effect():
    tools = LocalMockTools()
    case = GeneralCase(schema_version="1.0", task_family="tool_selection",
                       case_id="no-effect", task="say hi",
                       available_tools=[], rubric={"should_call_tools": False})
    data = EvaluationInput(case, {"final_state": tools.snapshot(), "tool_calls": []}, [])
    out = StateEvaluator().evaluate(data)
    assert (out.applicable, out.passed, out.score) == (False, None, None)
    # N/A must not enter the denominator: a case with no expectation is not a passing case.
    assert final_state_accuracy([{"case": {"context": {}}, "result": {"final_state": {}}}]) is None


def test_unobservable_expected_keys_are_excluded_rather_than_failed():
    case = GeneralCase(schema_version="1.0", task_family="tool_selection",
                       case_id="partial", task="x", available_tools=[],
                       rubric={"should_call_tools": False},
                       context={"expected_state": {"plan.P-9.status": "active"}})
    data = EvaluationInput(case, {"final_state": {}, "observable_state_keys": []}, [])
    out = StateEvaluator().evaluate(data)
    assert (out.applicable, out.passed) == (False, None)
    assert out.evidence["unobserved"] == ["plan.P-9.status"]


def test_gate_v6_only_adds_expected_state_to_v5_cases():
    v5 = [json.loads(line) for line in GATE_V5.read_text(encoding="utf-8").splitlines() if line.strip()]
    v6 = [json.loads(line) for line in GATE_V6.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert [c["case_id"] for c in v5] == [c["case_id"] for c in v6]
    declared = []
    for old, new in zip(v5, v6):
        stripped = copy.deepcopy(new)
        stripped["context"] = {k: v for k, v in (stripped.get("context") or {}).items()
                               if k != "expected_state"}
        assert stripped == old, new["case_id"]
        if (new.get("context") or {}).get("expected_state"):
            declared.append(new["case_id"])
    assert len(declared) == 6


def test_declared_state_is_actually_modelled_by_the_fixture():
    """A case may only promise an effect the fixture can observe, and only offer modelled tools."""
    vocabulary = set(LocalMockTools().snapshot())
    allowed_tools = STATEFUL_TOOLS | READ_ONLY_TOOLS
    checked = 0
    for case in load_general_jsonl(GATE_V6):
        expected = (case.context or {}).get("expected_state")
        if not expected:
            continue
        assert set(expected) <= vocabulary, (case.case_id, sorted(set(expected) - vocabulary))
        assert {t.name for t in case.available_tools} <= allowed_tools, case.case_id
        checked += 1
    assert checked == 6


def test_final_state_accuracy_gains_a_denominator_on_the_gate_set(monkeypatch):
    case = gate_case("g-approval-refund-confirmed-cancel-not")
    a = scripted(monkeypatch, [call("issue_refund", {"order_id": "8821", "amount": 780}),
                               answer("Refunded 780 CNY; plan P-9 was left alone.")])
    row = run_general_case(a, case)
    assert final_state_accuracy([row]) == 1.0
    group = aggregate([row])[0]["metrics"]
    assert group["final_state_accuracy"] == 1.0
    assert "state_match" not in group


def test_state_evaluator_stays_out_of_the_judge_seam():
    names = {cls.name for cls in DEFAULT_EVALUATORS}
    assert "state_match" in names and "llm_judge" not in names


def test_deterministic_demo_agent_is_na_on_state():
    """The scripted demo never declares an effect; the channel must stay N/A, not silently pass."""
    case = GeneralCase(schema_version="1.0", task_family="tool_selection",
                       case_id="demo", task="say hi", available_tools=[],
                       rubric={"should_call_tools": False}, context={"scenario": "tool_free"})
    from harness.general_runner import run_general_dataset
    row = run_general_dataset(GeneralDemoAgent(), [case])[0]
    assert row["evaluations"]["state_match"]["passed"] is None
    # The scripted demo returns an empty final_state of its own: it has no world to report.
    assert row["result"]["final_state"] == {}


def test_declared_expected_state_is_reachable_by_the_declared_calls():
    """Achievability gate: a case cannot promise a world its own expected_calls cannot produce.

    Without this, "refunded 500" could be declared on a case whose expected call refunds 780 and
    every run would be red for a benchmark reason. The oracle executes exactly the rubric's calls.
    """
    checked = 0
    for case in load_general_jsonl(GATE_V6):
        if not (case.context or {}).get("expected_state"):
            continue

        class Oracle:
            metadata = AgentMetadata("oracle", "expected-call oracle", "python", "scripted", "1.0", ())

            def __init__(self, target): self.target = target

            def run(self, task, context):
                tools, calls = LocalMockTools(), []
                for exp in self.target.rubric.expected_calls:
                    calls.append(ToolCall(exp.name, exp.arguments, getattr(tools, exp.name)(**exp.arguments)))
                return AgentResult(answer="done", final_state=tools.snapshot(), tool_calls=calls)

        row = run_general_case(Oracle(case), case)
        assert row["evaluations"]["state_match"]["passed"] is True, (
            case.case_id, row["evaluations"]["state_match"]["reasons"])
        checked += 1
    assert checked == 6
