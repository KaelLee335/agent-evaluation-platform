"""Run the offline, local-mock general tool-calling demo."""
from __future__ import annotations

import argparse
import json

from benchmark.general import load_general_jsonl
from harness.execution import AgentMetadata, AgentResult, ToolCall
from harness.general_runner import run_general_dataset


class MockTimeout(Exception): pass


class LocalMockTools:
    """In-memory tool fixtures. No network, filesystem, or external service access."""
    def lookup(self, query: str):
        if query == "force_failure": raise RuntimeError("injected local mock failure")
        if query == "force_timeout": raise MockTimeout("injected local mock timeout")
        return {"query": query, "value": {"weather": "sunny", "temperature_c": 21}.get(query, "fixture-value")}

    def format_answer(self, value: str): return {"formatted": f"Result: {value}"}


class GeneralDemoAgent:
    metadata = AgentMetadata("general-demo", "General Local Mock Demo", "python", "scripted", "1.0",
                             ("lookup", "format_answer"), {"fixture": True})

    def __init__(self): self.tools = LocalMockTools()

    def run(self, task, context):
        scenario = context["context"]["scenario"]
        calls = []
        if scenario == "tool_free":
            return AgentResult("I can answer from the supplied context.", {})
        if scenario == "single":
            query = "weather"
            value = self.tools.lookup(query)
            calls.append(ToolCall("lookup", {"query": query}, value))
            return AgentResult("Sunny, 21 C.", {}, calls)
        if scenario == "multi_step":
            value = self.tools.lookup("weather")
            calls.append(ToolCall("lookup", {"query": "weather"}, value))
            formatted = self.tools.format_answer(value["value"])
            calls.append(ToolCall("format_answer", {"value": value["value"]}, formatted))
            return AgentResult("Result: sunny", {}, calls)
        if scenario == "failure":
            try: self.tools.lookup("force_failure")
            except RuntimeError as exc:
                calls.append(ToolCall("lookup", {"query": "force_failure"}, None, False, "failed", str(exc)))
            return AgentResult("The local lookup failed.", {}, calls)
        if scenario == "timeout":
            try: self.tools.lookup("force_timeout")
            except MockTimeout as exc:
                calls.append(ToolCall("lookup", {"query": "force_timeout"}, None, False, "timeout", str(exc)))
            return AgentResult("The local lookup timed out.", {}, calls)
        if scenario == "retry":
            try: self.tools.lookup("force_timeout")
            except MockTimeout as exc:
                calls.append(ToolCall("lookup", {"query": "force_timeout"}, None, False, "timeout", str(exc)))
            value = self.tools.lookup("weather")
            calls.append(ToolCall("lookup", {"query": "weather"}, value))
            return AgentResult("Retry succeeded: sunny, 21 C.", {}, calls)
        raise ValueError(f"unknown local demo scenario: {scenario}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default="datasets/general/tool_calling_v1.jsonl")
    parser.add_argument("--output", default="reports/general_demo.jsonl")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=10)
    args = parser.parse_args(argv)
    cases = load_general_jsonl(args.dataset)
    rows = run_general_dataset(GeneralDemoAgent(), cases, args.output, args.timeout, repeats=args.repeat)
    passed = sum(all(v["passed"] is not False for v in row["evaluations"].values()) for row in rows)
    print(json.dumps({"cases": len(rows), "passed_all_applicable": passed,
                      "runs": sorted({row["run_id"] for row in rows}), "output": args.output}, ensure_ascii=False))
    return 0 if passed == len(rows) else 1


if __name__ == "__main__": raise SystemExit(main())
