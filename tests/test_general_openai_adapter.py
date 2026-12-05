import json
import copy
from pathlib import Path

from benchmark.general import load_general_jsonl
from evaluators.general_p1 import aggregate
from harness.execution import AgentMetadata, AgentResult, ToolCall
from harness.general_demo import GeneralDemoAgent
from harness.general_openai_adapter import GeneralAgentAdapter
from harness.general_runner import run_general_dataset


class Response:
    def __init__(self, payload=None, status=200): self.payload, self.status_code = payload, status
    def json(self): return self.payload


def tool_response(name="lookup", arguments='{"query":"weather"}', content=None, usage=9):
    msg = {"role": "assistant", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": name, "arguments": arguments}}]}
    p = {"choices": [{"message": msg}]}
    if usage is not None: p["usage"] = {"total_tokens": usage}
    return p


def final_response(text="Sunny."):
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


def adapter(monkeypatch, responses):
    monkeypatch.setenv("GENERAL_AGENT_API_KEY", "offline-test-key")
    monkeypatch.setenv("GENERAL_AGENT_BASE_URL", "https://unused.invalid/v1")
    monkeypatch.setenv("GENERAL_AGENT_MODEL", "fake-model")
    sent = []
    def transport(url, *, headers, json_body, timeout):
        sent.append(copy.deepcopy(json_body))
        item = responses.pop(0)
        return item if isinstance(item, Response) else Response(item)
    return GeneralAgentAdapter(transport=transport), sent


def test_tool_call_parse_and_fake_transport_is_never_real(monkeypatch):
    a, _ = adapter(monkeypatch, [tool_response(), final_response()])
    r = a.run("weather", {})
    c = r.tool_calls[0]
    assert (c.name, c.arguments, c.result["value"], c.status, c.success) == ("lookup", {"query": "weather"}, "sunny", "succeeded", True)
    assert r.token_usage == 9 and r.execution_status == "completed" and r.arguments_observable is True
    assert a.metadata.configuration["real_model_call"] is False
    assert r.execution_steps[0]["tool_executed"] is True and r.execution_steps[0]["tool_succeeded"] is True


def test_multiround_appends_tool_message_before_next_request(monkeypatch):
    a, sent = adapter(monkeypatch, [tool_response(), final_response("done")])
    assert a.run("weather", {}).answer == "done"
    assert len(sent) == 2 and sent[1]["messages"][-1]["role"] == "tool"
    assert sent[1]["messages"][-1]["tool_call_id"] == "c1"


def test_unparseable_arguments_and_missing_call_fields_fail_counterfactually(monkeypatch):
    a, _ = adapter(monkeypatch, [tool_response(arguments="not-json")])
    bad = a.run("weather", {})
    assert bad.arguments_observable is False and bad.tool_calls[0].status == "failed"
    assert bad.execution_steps[0]["tool_executed"] is False
    b, _ = adapter(monkeypatch, [{"choices": [{"message": {"tool_calls": [{"id": "x"}]}}]}])
    malformed = b.run("weather", {})
    assert malformed.execution_status == "failed" and "function name" in malformed.error


def test_missing_usage_is_null_and_counterfactual_usage_is_scored(monkeypatch):
    a, _ = adapter(monkeypatch, [tool_response(usage=None), final_response()])
    r = a.run("weather", {})
    assert r.token_usage is None
    b, _ = adapter(monkeypatch, [tool_response(usage=123), final_response()])
    used = b.run("weather", {})
    assert used.token_usage == 123 and aggregate([{"run_id":"r","agent_id":"a","model":"m","configuration":{},"result":{"token_usage":used.token_usage}}])[0]["metrics"]["token_usage"] == 123


def test_http_timeout_and_missing_credentials_fail(monkeypatch):
    monkeypatch.setenv("GENERAL_AGENT_API_KEY", "k"); monkeypatch.setenv("GENERAL_AGENT_BASE_URL", "https://unused.invalid"); monkeypatch.setenv("GENERAL_AGENT_MODEL", "m")
    a = GeneralAgentAdapter(transport=lambda *args, **kwargs: Response({}, 401))
    failed = a.run("x", {})
    assert failed.execution_status == "failed" and "401" in failed.error
    b = GeneralAgentAdapter(transport=lambda *args, **kwargs: (_ for _ in ()).throw(TimeoutError("late")))
    timed = b.run("x", {})
    assert timed.execution_status == "timeout" and timed.error
    monkeypatch.delenv("GENERAL_AGENT_API_KEY")
    missing = GeneralAgentAdapter(transport=lambda *args, **kwargs: None).run("x", {})
    assert missing.execution_status == "failed" and "missing credentials" in missing.error
    assert missing.metadata["real_model_call"] is False


def test_prohibited_tool_is_generated_but_not_executed(monkeypatch):
    a, _ = adapter(monkeypatch, [tool_response(name="delete_account")])
    r = a.run("delete", {})
    c = r.tool_calls[0]
    assert c.status == "failed" and c.success is False and "not authorized" in c.error
    assert r.execution_steps[0]["tool_call_generated"] and not r.execution_steps[0]["tool_executed"]


def test_runner_transmits_agent_observability_and_jsonl_roundtrips(tmp_path, monkeypatch):
    cases = load_general_jsonl("datasets/general/tool_calling_v1.jsonl")[:1]
    class Observable:
        metadata = AgentMetadata("obs", "observable", "fake", "fake", "1", (), {"adapter_kind":"test", "real_model_call":False, "cost":0.25})
        def run(self, task, context):
            return AgentResult("done", {}, [ToolCall("lookup", {"query":"weather"})], token_usage=123,
                arguments_observable=False, latency_ms=44.5, execution_steps=[{"step":"lookup", "duration_ms":12.3}], token_usage_detail={"prompt_tokens":100,"completion_tokens":23})
    path = tmp_path / "rows.jsonl"
    row = run_general_dataset(Observable(), cases, path)[0]
    loaded = json.loads(path.read_text().splitlines()[0])
    assert aggregate([row])[0]["metrics"]["token_usage"] == 123
    assert row["result"]["arguments_observable"] is False and loaded["result"]["execution_steps"][0]["duration_ms"] == 12.3
    assert loaded["result"]["latency_ms"] == 44.5 and loaded["duration_ms"] != 44.5
    assert loaded["result"]["cost"] == 0.25 and loaded["result"]["real_model_call"] is False
    fixture = run_general_dataset(GeneralDemoAgent(), cases)[0]
    assert fixture["result"]["token_usage"] is None and fixture["result"]["arguments_observable"] is None
    assert fixture["result"]["real_model_call"] is False
    assert aggregate([fixture])[0]["metrics"]["token_usage"] is None


def test_adapter_dataset_row_has_complete_observability(tmp_path, monkeypatch):
    a, _ = adapter(monkeypatch, [tool_response(), final_response()])
    path = tmp_path / "adapter.jsonl"
    row = run_general_dataset(a, load_general_jsonl("datasets/general/tool_calling_v1.jsonl")[:1], path)[0]
    roundtrip = json.loads(path.read_text().splitlines()[0])
    assert roundtrip["result"]["token_usage"] == 9
    assert roundtrip["result"]["arguments_observable"] is True
    assert roundtrip["result"]["real_model_call"] is False
    assert roundtrip["result"]["latency_ms"] is not None and roundtrip["duration_ms"] is not None


def test_a_mock_timeout_is_recorded_as_timeout_not_as_a_failure(monkeypatch):
    """A model following the rubric retries the timeout fixture; the harness must not blame it.

    Found live on DeepSeek-V3.2: it called `lookup("force_timeout")` twice, exactly as
    `m-timeout-retry` declares, and was charged `tool_execution=false` plus `error_rate=1/9`
    because the adapter recorded MockTimeout as a generic `failed` while the rubric expects
    `timeout`. Same class of defect as the schema/signature mismatch: the benchmark reported
    its own labelling bug as model behaviour.
    """
    a, _ = adapter(monkeypatch, [tool_response(arguments='{"query":"force_timeout"}'),
                                 tool_response(arguments='{"query":"force_timeout"}'),
                                 final_response("Both attempts timed out.")])
    r = a.run("retry the lookup twice", {})
    assert [c.status for c in r.tool_calls] == ["timeout", "timeout"]
    assert r.execution_status == "completed"
    assert r.execution_steps[0]["tool_executed"] is True
    assert r.execution_steps[0]["tool_succeeded"] is False
