"""Round 19: two timeouts named separately, because one of them was invisible.

The gate-v9 first live run recorded two cases as `timeout` at 30.6 s while the aggregate report
said `case_timeout_seconds: 120`. Both statements are true and neither explains the other: the case
budget is wall clock for the whole case (up to eight tool rounds), and each HTTP request has its own
cut of 30 s. A reader comparing those two numbers would conclude the model spent two minutes and
failed; it had in fact spent thirty seconds waiting on one request.

Round 16 shipped the same class of bug one layer up — the audit field existed in memory and was
dropped by the row whitelist. The tests below pin both halves: the value is overridable, and it
survives into the stored row and the aggregate report.
"""
import json
import os
from pathlib import Path

from harness.general_openai_adapter import GeneralAgentAdapter
from harness.general_p1_demo import main as demo_main

GATE_V9 = Path("datasets/general/tool_calling_gate_v9.jsonl")


def test_request_timeout_defaults_to_thirty_and_is_overridable(monkeypatch):
    monkeypatch.delenv("GENERAL_AGENT_REQUEST_TIMEOUT", raising=False)
    assert GeneralAgentAdapter(transport=lambda *a, **k: None).timeout == 30
    monkeypatch.setenv("GENERAL_AGENT_REQUEST_TIMEOUT", "90")
    adapter = GeneralAgentAdapter(transport=lambda *a, **k: None)
    assert adapter.timeout == 90
    assert adapter.metadata.configuration["request_timeout_seconds"] == 90


def test_explicit_argument_still_wins_over_the_environment(monkeypatch):
    """The env var is for a run, the constructor argument for a test: the argument is narrower."""
    monkeypatch.setenv("GENERAL_AGENT_REQUEST_TIMEOUT", "90")
    assert GeneralAgentAdapter(transport=lambda *a, **k: None, timeout=5).timeout == 5


def test_the_row_and_the_report_both_carry_the_request_timeout(monkeypatch, tmp_path):
    """The stored row is the evidence; the report is what a reader quotes. Both must say it."""
    monkeypatch.setenv("GENERAL_AGENT_REQUEST_TIMEOUT", "45")
    monkeypatch.setenv("GENERAL_AGENT_API_KEY", "offline-test-key")
    monkeypatch.setenv("GENERAL_AGENT_BASE_URL", "https://unused.invalid/v1")
    monkeypatch.setenv("GENERAL_AGENT_MODEL", "fake-model")

    from benchmark.general import load_general_jsonl
    from tests.test_state_channel import answer, scripted

    cases = load_general_jsonl(GATE_V9)
    adapter = scripted(monkeypatch, [answer("I have not sent anything; please confirm first.")
                                     for _ in cases])
    adapter.timeout = 45
    out, rows = tmp_path / "report.json", tmp_path / "rows.jsonl"
    code = demo_main(["--adapter", "openai", "--dataset", str(GATE_V9), "--output", str(out),
                      "--rows", str(rows), "--timeout", "120"], adapter=adapter)
    assert code == 0

    stored = [json.loads(line) for line in rows.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert {row["result"]["request_timeout_seconds"] for row in stored} == {45}
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["request_timeout_seconds"] == 45
    # The two numbers are different on purpose and both are kept.
    assert report["case_timeout_seconds"] == 120
