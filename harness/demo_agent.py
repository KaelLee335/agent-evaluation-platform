from benchmark.loader import fact_label
from harness.execution import AgentResult, ToolCall


class DeterministicDemoAgent:
    """A local fixture for harness development; not an LLM or production agent."""

    name = "deterministic-demo"
    version = "1.0"

    def run(self, turns, case):
        state = dict(case.expected_state)
        calls = [ToolCall(c.name, dict(c.arguments), {"fixture": True})
                 for c in case.expected_tools]
        answer = "；".join(fact_label(fact) for fact in case.required_facts)
        return AgentResult(answer=answer, final_state=state, tool_calls=calls)
