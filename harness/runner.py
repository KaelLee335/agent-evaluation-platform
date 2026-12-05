import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from pathlib import Path

from benchmark.loader import TestCase
from harness.execution import AgentAdapter, AgentContext, AgentMetadata, AgentResult
from evaluators.rule_based import evaluate
from app.storage.sqlite_store import RunStore
from harness.replay import replay


def run_case(agent: AgentAdapter, case: TestCase, timeout_seconds: float = 30,
             run_id: str | None = None) -> dict:
    run_id = run_id or str(uuid.uuid4())
    trace_id = str(uuid.uuid4())
    started = time.perf_counter()
    error = None
    result = AgentResult(answer="", final_state={})
    try:
        pool = ThreadPoolExecutor(max_workers=1)
        if isinstance(getattr(agent, "metadata", None), AgentMetadata):
            context = AgentContext(
                run_id=run_id,
                case_id=case.id,
                task_family=case.category,
                data={"tags": list(case.tags)},
            ).as_dict()
            future = pool.submit(agent.run, "\n".join(case.turns), context)
        else:
            # Compatibility path: old domain adapters receive (turns, case).
            future = pool.submit(agent.run, case.turns, case)
        result = future.result(timeout=timeout_seconds)
    except TimeoutError:
        error = f"timeout after {timeout_seconds}s"
        result.execution_status = "timeout"
        result.error = error
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        result.execution_status = "failed"
        result.error = error
    finally:
        # Do not let ThreadPoolExecutor's context-manager shutdown block on a timed-out
        # adapter. A Python thread cannot be forcibly killed, but this call can return.
        if "pool" in locals():
            pool.shutdown(wait=False, cancel_futures=True)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    result.latency_ms = elapsed_ms
    result.trace_id = trace_id
    if error and not result.error:
        result.error = error
    scores = evaluate(case, result)
    if error:
        scores["task_success"] = False
        scores["task_success_verified"] = False
        scores["failure_taxonomy"] = "execution"
    metadata = getattr(agent, "metadata", None)
    agent_name = metadata.name if isinstance(metadata, AgentMetadata) else getattr(agent, "name", type(agent).__name__)
    agent_version = metadata.version if isinstance(metadata, AgentMetadata) else getattr(agent, "version", "unknown")
    return {
        "trace_id": trace_id, "run_id": run_id, "case_id": case.id,
        "task_id": case.id, "category": case.category,
        "agent_id": metadata.agent_id if isinstance(metadata, AgentMetadata) else agent_name,
        "agent": agent_name,
        "framework": metadata.framework if isinstance(metadata, AgentMetadata) else "legacy",
        "model": metadata.model if isinstance(metadata, AgentMetadata) else "unknown",
        "agent_version": agent_version, "answer": result.answer,
        "final_state": result.final_state,
        "tool_calls": [call.__dict__ for call in result.tool_calls],
        "execution_steps": result.execution_steps or [
            {"step_id": call.step_id, "trace_id": trace_id, "run_id": run_id,
             "case_id": case.id, "agent_id": (
                 metadata.agent_id if isinstance(metadata, AgentMetadata) else agent_name),
             "tool_name": call.name, "tool_arguments": call.arguments,
             "tool_output": call.result, "status": call.status if call.success else "failed",
             "timestamp": call.started_at, "duration_ms": call.duration_ms,
             "error": call.error}
            for call in result.tool_calls
        ],
        "execution_status": result.execution_status,
        "error": result.error or error,
        "observation": {
            "observable_state_keys": (
                sorted(result.observable_state_keys)
                if result.observable_state_keys is not None else None
            ),
            "arguments_observable": result.arguments_observable,
        },
        "token_usage": result.token_usage, "token_usage_detail": result.token_usage_detail,
        "latency_ms": elapsed_ms,
        "exception": error, "scores": scores,
    }


def run_dataset(agent: AgentAdapter, cases: list[TestCase], output: str | Path,
                timeout_seconds: float = 30, concurrency: int = 1,
                store: RunStore | None = None,
                dataset: dict | None = None) -> list[dict]:
    # Bound simultaneous executions while preserving deterministic result order.
    run_id = str(uuid.uuid4())
    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        futures = [pool.submit(run_case, agent, case, timeout_seconds, run_id) for case in cases]
        rows = [future.result() for future in futures]
    # The fingerprint travels with the evidence: a comparison written months later can
    # still say which case definitions produced these numbers.
    if dataset is not None:
        for row in rows:
            row["dataset"] = dataset
    if store:
        cases_by_id = {case.id: case for case in cases}
        for row in rows:
            store.save(row)
            replayed = replay(row["trace_id"], cases_by_id[row["task_id"]], store)
            row["replay"] = replayed
            row["replay_consistent"] = replayed["scores"] == row["scores"]
            store.save(row)
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    return rows


def apply_judge(rows: list[dict], cases: list[TestCase], *, model: str, transport=None) -> list[dict]:
    """Attach an LLM judge verdict to each trace without touching the deterministic scores.

    Kept out of `run_case` on purpose: the judge must run after scoring, on the frozen
    answer, so no ordering accident can let it influence `scores`.
    """
    from evaluators.judge import judge_answer

    questions = {case.id: " ".join(case.turns) for case in cases}
    for row in rows:
        before = dict(row["scores"])
        row["judge"] = judge_answer(
            questions.get(row["task_id"], ""), row.get("answer") or "",
            model=model, transport=transport,
        )
        assert row["scores"] == before, "judging must not modify deterministic scores"
    return rows
