from dataclasses import replace

from benchmark.general import load_general_jsonl
from evaluators.general import DEFAULT_EVALUATORS
from evaluators.general_p1 import (
    aggregate, classify_bad_case, constraint_satisfaction_rate, regression_dataset,
    repair_classification, task_success_rate,
)
from harness.execution import AgentMetadata, AgentResult, ToolCall
from harness.general_demo import GeneralDemoAgent
from harness.general_runner import run_general_dataset


CASES = load_general_jsonl("datasets/general/tool_calling_v1.jsonl")
BASE = GeneralDemoAgent()


def agent(name, mutate):
    class MockAgent:
        metadata = AgentMetadata(name, name, "python", "scripted", "1", ("lookup", "format_answer"))

        def run(self, task, context):
            result = BASE.run(task, context)
            mutate(context["context"]["scenario"], result)
            return result
    return MockAgent()


def run_bad(name, mutate):
    return run_general_dataset(agent(name, mutate), CASES)


def test_good_agent_passes_every_case_and_exports_no_regressions():
    rows = run_general_dataset(BASE, CASES)
    assert len(rows) == 6
    assert all(all(item["passed"] is not False for item in row["evaluations"].values()) for row in rows)
    assert regression_dataset(rows) == []
    assert aggregate(rows)[0]["metrics"]["tool_selection_accuracy"] == 1.0
    assert "llm_judge" not in {e.name for e in DEFAULT_EVALUATORS}


def test_expected_failure_timeout_and_retry_are_not_bad_cases_or_agent_errors():
    rows = run_general_dataset(BASE, CASES)
    for case_id in ("tool-failure", "tool-timeout", "tool-timeout-retry"):
        row = next(row for row in rows if row["case_id"] == case_id)
        assert classify_bad_case(row) == []
    metrics = aggregate(rows)[0]["metrics"]
    assert metrics["error_rate"] == 0
    assert metrics["timeout_rate"] == 0
    assert metrics["recovery_success_rate"] == 1


def test_expected_failures_have_counterfactual_classification():
    rows = run_general_dataset(BASE, CASES)
    failed = next(r for r in rows if r["case_id"] == "tool-failure")
    failed["result"]["tool_calls"][0]["status"] = "succeeded"
    assert "Tool Failure" in classify_bad_case(failed)
    timeout = next(r for r in rows if r["case_id"] == "tool-timeout")
    timeout["result"]["tool_calls"][0]["status"] = "succeeded"
    assert "Timeout" not in classify_bad_case(timeout)
    retry = next(r for r in rows if r["case_id"] == "tool-timeout-retry")
    retry["result"]["tool_calls"] = retry["result"]["tool_calls"][:1]
    retry["evaluations"]["task_success"]["passed"] = False
    assert "Task Incomplete" in classify_bad_case(retry)
    assert regression_dataset([retry])


def test_constraint_rate_is_independent_and_unconfigured_is_na():
    row = {"case": {"rubric": {"required_answer_facts": ["needle"]}},
           "result": {"answer": "missing"}, "evaluations": {"task_success": {"passed": True}}}
    assert constraint_satisfaction_rate([row]) == 0
    assert task_success_rate([row]) == 1
    assert constraint_satisfaction_rate([{"case": {"rubric": {}}, "result": {"answer": "anything"}}]) is None


def test_bad_agent_probes_are_separated_on_the_same_dataset():
    probes = {
        "wrong_tool": (lambda s, r: setattr(r.tool_calls[0], "name", "format_answer") if s == "single" else None, "Wrong Tool"),
        "wrong_arguments": (lambda s, r: setattr(r.tool_calls[0], "arguments", {"query": "wrong"}) if s == "single" else None, "Wrong Arguments"),
        "missing_call": (lambda s, r: setattr(r, "tool_calls", []) if s == "single" else None, "Missing Tool Call"),
        "redundant": (lambda s, r: r.tool_calls.extend([replace(r.tool_calls[0], step_id="dup1"), replace(r.tool_calls[0], step_id="dup2")]) if s == "single" else None, "Redundant Tool Call"),
        "no_retry": (lambda s, r: (setattr(r, "tool_calls", r.tool_calls[:1]), setattr(r, "answer", "timed out")) if s == "retry" else None, "Task Incomplete"),
        "tool_free_violation": (lambda s, r: r.tool_calls.append(ToolCall("lookup", {"query": "weather"})) if s == "tool_free" else None, "Redundant Tool Call"),
    }
    good = aggregate(run_general_dataset(BASE, CASES))[0]["metrics"]
    for name, (mutate, expected_label) in probes.items():
        rows = run_bad(name, mutate)
        assert any(expected_label in classify_bad_case(row) for row in rows), name
        if name in {"wrong_tool", "missing_call", "tool_free_violation"}:
            assert aggregate(rows)[0]["metrics"]["tool_selection_accuracy"] < good["tool_selection_accuracy"]
    redundant = aggregate(run_bad("redundant", probes["redundant"][0]))[0]["metrics"]
    assert redundant["redundant_tool_call_rate"] > 0


def test_infinite_retry_is_detected_and_human_labels_override_automation():
    def loop(s, r):
        if s == "retry":
            r.tool_calls = [replace(r.tool_calls[0], step_id=f"loop-{i}") for i in range(4)]
            r.answer = "timed out"
    rows = run_bad("loop", loop)
    metrics = aggregate(rows)[0]["metrics"]
    assert metrics["recovery_success_rate"] == 0
    assert metrics["repeated_call_rate"] > 0
    row = next(r for r in rows if r["case_id"] == "weather-single")
    fixed = repair_classification(row, ["Planning Error"])
    assert regression_dataset([fixed])[0]["bad_case_labels"] == ["Planning Error"]
