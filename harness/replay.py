"""Re-score a persisted execution using its original benchmark case."""
from benchmark.loader import TestCase
from evaluators.rule_based import evaluate
from harness.execution import AgentResult, ToolCall
from app.storage.sqlite_store import RunStore


def replay(trace_id: str, case: TestCase, store: RunStore) -> dict:
    row = store.get(trace_id)
    if row["task_id"] != case.id:
        raise ValueError(f"trace task {row['task_id']} does not match case {case.id}")
    # The observation contract has to be replayed too: a live run scores only the state
    # keys its transport exposes, and name-only tool attribution. Without it the replay
    # would silently apply fixture semantics and disagree with the original score.
    observation = row.get("observation") or {}
    observable = observation.get("observable_state_keys")
    result = AgentResult(
        answer=row["answer"], final_state=row["final_state"],
        tool_calls=[ToolCall(**call) for call in row["tool_calls"]],
        token_usage=row.get("token_usage"),
        execution_status=row.get("execution_status", "completed"),
        error=row.get("error") or row.get("exception"),
        observable_state_keys=set(observable) if observable is not None else None,
        arguments_observable=observation.get("arguments_observable", True),
    )
    return {"trace_id": trace_id, "task_id": case.id, "scores": evaluate(case, result)}
