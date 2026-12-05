import json

import pytest

from experiments.regression import compare_runs


def write_run(path, outcomes):
    rows = [{"task_id": task, "latency_ms": latency,
             "scores": {
                 "task_success": passed,
                 "state_match": passed,
                 "tool_selection_and_arguments_match": passed,
                 "required_facts_present": passed,
                 "forbidden_claims_absent": passed,
             }}
            for task, passed, latency in outcomes]
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")


def test_reports_fixed_and_regressed_cases(tmp_path):
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    write_run(a, [("a", False, 10), ("b", True, 20)])
    write_run(b, [("a", True, 12), ("b", False, 30)])
    result = compare_runs(a, b)
    assert result["fixed"] == ["a"]
    assert result["regressed"] == ["b"]
    assert result["delta_percentage_points"] == 0


def test_refuses_different_case_sets(tmp_path):
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    write_run(a, [("a", True, 10)])
    write_run(b, [("b", True, 10)])
    with pytest.raises(ValueError, match="same task IDs"):
        compare_runs(a, b)


def write_identified_run(path, outcomes, *, agent="a", version="1.0"):
    rows = [
        {
            "task_id": task,
            "agent": agent,
            "agent_version": version,
            "dataset": {"path": "d.jsonl", "sha256": "same", "cases": len(outcomes),
                        "case_definition_hashes": {}},
            "latency_ms": latency,
            "scores": {
                "task_success": passed,
                "state_match": passed,
                "tool_selection_and_arguments_match": passed,
                "required_facts_present": passed,
                "forbidden_claims_absent": passed,
            },
        }
        for task, passed, latency in outcomes
    ]
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")


def test_a_repeat_of_the_same_build_reports_sampling_variance_not_regression(tmp_path):
    """2026-12-05: ORDINARY-RETURN-01 flipped without any build change.

    Two runs of one service build are two samples of a non-deterministic model. Calling
    the flip "regressed" asserts a code regression the evidence does not contain.
    """
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    write_identified_run(a, [("x", True, 10), ("y", True, 20)])
    write_identified_run(b, [("x", False, 12), ("y", True, 30)])
    result = compare_runs(a, b)
    assert result["comparison_kind"] == "repeat"
    assert result["fixed"] == [] and result["regressed"] == []
    assert result["sampling_variance"] == ["x"]
    assert "sampling variance" in result["comparison_note"]


def test_a_new_build_still_reports_fixed_and_regressed(tmp_path):
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    write_identified_run(a, [("x", False, 10), ("y", True, 20)], version="1.0")
    write_identified_run(b, [("x", True, 12), ("y", False, 30)], version="1.1")
    result = compare_runs(a, b)
    assert result["comparison_kind"] == "regression"
    assert result["fixed"] == ["x"]
    assert result["regressed"] == ["y"]
    assert result["sampling_variance"] == []
