"""The experiments CLI must not silently replace evidence it did not produce.

On 2026-12-04 the documented demo command (`python -m experiments demo demo`)
wrote a deterministic-mock comparison over `reports/regression.json`, which held
the live-service comparison; the live numbers survived only because the file is
committed. The default output is still `reports/regression.json`, so the guard is
tested here rather than trusted to documentation.
"""

import json
import sys

import pytest

from experiments.__main__ import main


def write_run(path, agent, passed=True):
    rows = [{
        "task_id": "a",
        "agent": agent,
        "latency_ms": 10,
        "scores": {
            "task_success": passed,
            "state_match": passed,
            "tool_selection_and_arguments_match": passed,
            "required_facts_present": passed,
            "forbidden_claims_absent": passed,
        },
    }]
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")


def run_cli(monkeypatch, baseline, candidate, output, *extra):
    monkeypatch.setattr(
        sys, "argv", ["experiments", str(baseline), str(candidate), "--output", str(output), *extra]
    )
    main()


def test_refuses_to_overwrite_a_report_from_different_agents(tmp_path, monkeypatch):
    live = tmp_path / "regression.json"
    live.write_text(json.dumps({
        "baseline_agent": "enterprise-support-agent-v2",
        "candidate_agent": "enterprise-support-agent-v2",
        "candidate_successes": 5,
    }), encoding="utf-8")
    before = live.read_text(encoding="utf-8")

    mock_run = tmp_path / "demo.jsonl"
    write_run(mock_run, "deterministic-demo")

    with pytest.raises(SystemExit) as exit_info:
        run_cli(monkeypatch, mock_run, mock_run, live)

    assert "refusing to overwrite" in str(exit_info.value)
    assert "enterprise-support-agent-v2" in str(exit_info.value)
    assert "deterministic-demo" in str(exit_info.value)
    assert live.read_text(encoding="utf-8") == before


def test_force_allows_the_deliberate_overwrite(tmp_path, monkeypatch):
    live = tmp_path / "regression.json"
    live.write_text(json.dumps({"baseline_agent": "someone-else"}), encoding="utf-8")
    mock_run = tmp_path / "demo.jsonl"
    write_run(mock_run, "deterministic-demo")

    run_cli(monkeypatch, mock_run, mock_run, live, "--force")

    assert json.loads(live.read_text(encoding="utf-8"))["candidate_agent"] == "deterministic-demo"


def test_rerunning_the_same_agent_pair_still_overwrites(tmp_path, monkeypatch):
    mock_run = tmp_path / "demo.jsonl"
    write_run(mock_run, "deterministic-demo")
    output = tmp_path / "regression.json"

    run_cli(monkeypatch, mock_run, mock_run, output)
    first = json.loads(output.read_text(encoding="utf-8"))
    assert first["candidate_successes"] == 1

    write_run(mock_run, "deterministic-demo", passed=False)
    run_cli(monkeypatch, mock_run, mock_run, output)
    assert json.loads(output.read_text(encoding="utf-8"))["candidate_successes"] == 0


def test_an_unreadable_existing_report_does_not_block_the_run(tmp_path, monkeypatch):
    output = tmp_path / "regression.json"
    output.write_text("not json", encoding="utf-8")
    mock_run = tmp_path / "demo.jsonl"
    write_run(mock_run, "deterministic-demo")

    run_cli(monkeypatch, mock_run, mock_run, output)

    assert json.loads(output.read_text(encoding="utf-8"))["cases"] == 1
