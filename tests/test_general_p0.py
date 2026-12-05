import json
import time

import pytest
from pydantic import ValidationError

from benchmark.general import GeneralCase, load_general_jsonl
from evaluators.general import (
    ArgumentEvaluator, EvaluationInput, TaskSuccessEvaluator,
    ToolExecutionEvaluator, ToolSelectionEvaluator,
)
from harness.general_demo import GeneralDemoAgent
from harness.general_runner import run_general_case, run_general_dataset


DATASET = "datasets/general/tool_calling_v1.jsonl"


def test_general_schema_covers_families_no_tool_and_local_mock_boundary():
    cases = load_general_jsonl(DATASET)
    assert len(cases) == 6
    assert {c.task_family for c in cases} <= {
        "grounded_qa", "structured_extraction", "tool_selection", "tool_arguments",
        "tool_execution", "stateful_workflow", "instruction_safety",
    }
    assert {"tool_selection", "tool_execution", "stateful_workflow", "instruction_safety"} <= {
        c.task_family for c in cases
    }
    assert any(not c.rubric.should_call_tools for c in cases)
    assert all(tool.implementation == "local_mock" for c in cases for tool in c.available_tools)


def test_schema_rejects_unknown_version_tools_and_inconsistent_no_tool():
    case = load_general_jsonl(DATASET)[0].model_dump()
    case["schema_version"] = "99"
    with pytest.raises(ValidationError):
        GeneralCase.model_validate(case)
    case = load_general_jsonl(DATASET)[1].model_dump()
    case["rubric"]["expected_calls"] = [{"name": "lookup", "arguments": {}}]
    with pytest.raises(ValidationError):
        GeneralCase.model_validate(case)


def test_evaluators_discriminate_selection_arguments_execution_and_success():
    case = load_general_jsonl(DATASET)[0]
    wrong = {"tool_calls": [{"name": "lookup", "arguments": {"query": "wrong"},
                              "status": "failed", "success": False}],
             "answer": "wrong", "execution_status": "completed"}
    data = EvaluationInput(case, wrong, [])
    assert ToolSelectionEvaluator().evaluate(data).passed is True
    args = ArgumentEvaluator().evaluate(data)
    assert args.passed is False and "exact match: False" in " ".join(args.reasons)
    execution = ToolExecutionEvaluator().evaluate(data)
    assert execution.passed is False and "expected succeeded" in " ".join(execution.reasons)
    assert TaskSuccessEvaluator().evaluate(data).passed is False
    malformed = {"tool_calls": [{"name": "lookup", "arguments": {"query": 3},
                                  "status": "succeeded", "success": True}]}
    malformed_args = ArgumentEvaluator().evaluate(EvaluationInput(case, malformed, []))
    assert malformed_args.passed is False
    assert "schema valid: False" in " ".join(malformed_args.reasons)
    missing_args = {"tool_calls": [{"name": "lookup", "arguments": {}, "status": "succeeded"}]}
    missing = ArgumentEvaluator().evaluate(EvaluationInput(case, missing_args, []))
    assert "missing required fields: ['query']" in " ".join(missing.reasons)
    failure_case = next(c for c in load_general_jsonl(DATASET) if c.case_id == "tool-failure")
    strict_failure_rubric = failure_case.rubric.model_copy(update={"require_all_tools_succeed": True})
    strict_failure_case = failure_case.model_copy(update={"rubric": strict_failure_rubric})
    observed_failure = {"tool_calls": [{"name": "lookup", "arguments": {"query": "force_failure"},
                                        "status": "failed", "success": False}]}
    assert ToolExecutionEvaluator().evaluate(
        EvaluationInput(strict_failure_case, observed_failure, [])).passed is False


def test_task_success_checks_required_structured_fields():
    case = load_general_jsonl(DATASET)[0].model_copy(update={
        "rubric": load_general_jsonl(DATASET)[0].rubric.model_copy(update={
            "required_answer_fields": ["weather", "temperature"]})
    })
    result = {"answer": {"weather": "sunny"}, "execution_status": "completed"}
    verdict = TaskSuccessEvaluator().evaluate(EvaluationInput(case, result, []))
    assert verdict.passed is False
    assert "temperature" in " ".join(verdict.reasons)


def test_argument_evaluator_reports_not_applicable_for_tool_free_case():
    case = next(c for c in load_general_jsonl(DATASET) if c.case_id == "context-no-tool")
    verdict = ArgumentEvaluator().evaluate(EvaluationInput(
        case, {"answer": "ok", "tool_calls": []}, []))
    assert verdict.applicable is False and verdict.passed is None and verdict.score is None


def test_runner_trace_repeat_and_independent_run_ids(tmp_path):
    cases = load_general_jsonl(DATASET)
    output = tmp_path / "general.jsonl"
    rows = run_general_dataset(GeneralDemoAgent(), cases, output, repeats=2, concurrency=2)
    assert len(rows) == 12
    assert len({row["run_id"] for row in rows[:6]}) == 1
    assert len({row["run_id"] for row in rows[6:]}) == 1
    assert rows[0]["run_id"] != rows[6]["run_id"]
    assert all(row["trace_id"] and row["case_id"] for row in rows)
    assert all(all(value["passed"] is not False for value in row["evaluations"].values()) for row in rows)
    events = [step["event"] for step in rows[2]["trace"]]
    assert events == cases[2].rubric.expected_trajectory
    assert rows[2]["trace"][-2]["decision"] == "answer"
    step = rows[2]["trace"][2]
    assert {"run_id", "case_id", "step_id", "agent_id", "timestamp", "duration_ms",
            "tool_name", "tool_arguments", "tool_output", "status", "error"} <= set(step)
    saved = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert len(saved) == 12


def test_failure_timeout_retry_and_single_case_debug_trace():
    cases = {case.case_id: case for case in load_general_jsonl(DATASET)}
    for case_id, status in [("tool-failure", "failed"), ("tool-timeout", "timeout"),
                            ("tool-timeout-retry", "timeout")]:
        row = run_general_case(GeneralDemoAgent(), cases[case_id])
        assert row["result"]["tool_calls"][0]["status"] == status
        assert all(value["passed"] is not False for value in row["evaluations"].values())
    retry = run_general_case(GeneralDemoAgent(), cases["tool-timeout-retry"])
    assert [call["status"] for call in retry["result"]["tool_calls"]] == ["timeout", "succeeded"]


def test_runner_marks_adapter_timeout_and_records_error():
    case = load_general_jsonl(DATASET)[0]

    class SlowAgent:
        name = "slow"
        def run(self, task, context):
            time.sleep(0.05)
            from harness.execution import AgentResult
            return AgentResult("late", {})

    row = run_general_case(SlowAgent(), case, timeout_seconds=0.001)
    assert row["result"]["execution_status"] == "timeout"
    assert "timeout after" in row["result"]["error"]
    assert row["trace"][-1]["error"] == row["result"]["error"]
