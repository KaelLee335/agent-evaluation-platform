"""Runner for versioned general cases; independent from legacy support scoring."""
from __future__ import annotations

import json
import time
import uuid
import hashlib
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from benchmark.general import GeneralCase
from evaluators.general import evaluate_general
from harness.execution import AgentMetadata, AgentResult


def _now(): return datetime.now(timezone.utc).isoformat()


def run_general_case(agent: Any, case: GeneralCase, timeout_seconds: float = 10,
                     run_id: str | None = None, dataset_hash: str | None = None) -> dict:
    run_id = run_id or str(uuid.uuid4())
    trace_id = str(uuid.uuid4())
    meta = getattr(agent, "metadata", None)
    agent_id = meta.agent_id if isinstance(meta, AgentMetadata) else getattr(agent, "name", type(agent).__name__)
    started = time.perf_counter()
    result = AgentResult(answer="", final_state={})
    error = None
    pool = ThreadPoolExecutor(max_workers=1)
    future = pool.submit(agent.run, case.task, {"run_id": run_id, "case_id": case.case_id,
                                                "task_family": case.task_family,
                                                "context": case.context,
                                                "tools": [tool.model_dump() for tool in case.available_tools]})
    try:
        result = future.result(timeout=timeout_seconds)
        if not isinstance(result, AgentResult):
            raise TypeError("general adapter must return harness.execution.AgentResult")
    except TimeoutError:
        error = f"timeout after {timeout_seconds}s"
        result.execution_status, result.error = "timeout", error
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        result.execution_status, result.error = "failed", error
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    duration = round((time.perf_counter() - started) * 1000, 2)
    result.trace_id = trace_id
    trace = [{"run_id": run_id, "case_id": case.case_id, "step_id": str(uuid.uuid4()),
              "trace_id": trace_id, "agent_id": agent_id, "event": "user_task",
              "timestamp": _now(), "task": case.task, "status": "observed",
              "duration_ms": 0.0, "error": None}]
    trace.append({"run_id": run_id, "case_id": case.case_id, "step_id": str(uuid.uuid4()),
                  "trace_id": trace_id, "agent_id": agent_id, "event": "agent_decision",
                  "timestamp": _now(), "decision": "call_tools" if result.tool_calls else "answer",
                  "status": "observed", "duration_ms": None, "error": None})
    for index, call in enumerate(result.tool_calls):
        status = call.status if call.status != "succeeded" or call.success else "failed"
        common = {"run_id": run_id, "case_id": case.case_id, "trace_id": trace_id,
                  "agent_id": agent_id, "tool_name": call.name,
                  "tool_arguments": call.arguments, "timestamp": call.started_at or _now(),
                  "duration_ms": call.duration_ms, "error": call.error}
        trace.append({**common, "step_id": call.step_id, "event": "tool_call",
                      "tool_output": None, "status": "started"})
        trace.append({**common, "step_id": str(uuid.uuid4()), "event": "tool_result",
                      "tool_output": call.result, "status": status})
        trace.append({"run_id": run_id, "case_id": case.case_id, "step_id": str(uuid.uuid4()),
                      "trace_id": trace_id, "agent_id": agent_id, "event": "agent_decision",
                      "timestamp": _now(),
                      "decision": "continue" if index < len(result.tool_calls) - 1 else "answer",
                      "status": "observed", "duration_ms": None, "error": None})
    trace.append({"run_id": run_id, "case_id": case.case_id, "step_id": str(uuid.uuid4()),
                  "trace_id": trace_id, "agent_id": agent_id, "event": "final_answer",
                  "timestamp": _now(), "answer": result.answer, "status": result.execution_status,
                  "duration_ms": duration, "error": result.error or error})
    normalized_calls = [{"name": c.name, "arguments": c.arguments, "result": c.result,
                         "success": c.success, "status": c.status,
                         "error": c.error, "duration_ms": c.duration_ms} for c in result.tool_calls]
    normalized = {"answer": result.answer, "execution_status": result.execution_status,
                  "error": result.error or error, "tool_calls": normalized_calls,
                  "final_state": result.final_state,
                  "observable_state_keys": sorted(result.observable_state_keys) if result.observable_state_keys is not None else None,
                  "token_usage": result.token_usage, "token_usage_detail": result.token_usage_detail,
                  "arguments_observable": result.arguments_observable,
                  "execution_steps": result.execution_steps or None,
                  "latency_ms": result.latency_ms,
                  "cost": ((result.metadata or {}).get("cost", meta.configuration.get("cost")) if isinstance(meta, AgentMetadata) else (result.metadata or {}).get("cost")),
                  "real_model_call": ((result.metadata or {}).get("real_model_call", meta.configuration.get("real_model_call")) if isinstance(meta, AgentMetadata) else (result.metadata or {}).get("real_model_call")),
                  "adapter_kind": ((result.metadata or {}).get("adapter_kind", meta.configuration.get("adapter_kind")) if isinstance(meta, AgentMetadata) else (result.metadata or {}).get("adapter_kind")),
                  # Adapter audit: tools advertised to the model and benchmark-internal
                  # context keys withheld from the prompt (None for scripted adapters).
                  "declared_tools": (result.metadata or {}).get("declared_tools"),
                  "context_keys_withheld": (result.metadata or {}).get("context_keys_withheld"),
                  # Round 16: the adapter records mutating tools whose effect the fixture does
                  # not model. Without this field in the stored row, a green state channel can
                  # hide the fact that the effect was never observable at all.
                  "state_effects_unmodeled": (result.metadata or {}).get("state_effects_unmodeled"),
                  # Round 17: which world produced the row, and which mutations it refused.
                  # Round 16 shipped the same class of bug one layer up — the audit field was
                  # written into metadata but dropped when the row was stored, so a refusal that
                  # only lives in memory is a refusal nobody can review.
                  "simulation_contract": (result.metadata or {}).get("simulation_contract"),
                  # Round 19: the per-request cut is not the case budget. A row that says
                  # `execution_status=timeout` at 30.6 s while the report says the case had 120 s
                  # is unreadable unless the request timeout is stored next to it. Whitelists drop
                  # new fields silently — this one is the third time that has bitten (Round 16).
                  "request_timeout_seconds": (result.metadata or {}).get("request_timeout_seconds"),
                  "rejected_calls": (result.metadata or {}).get("rejected_calls")}
    return {"run_id": run_id, "trace_id": trace_id, "case_id": case.case_id,
            "case": case.model_dump(mode="json"), "dataset_fingerprint": dataset_hash,
            "schema_version": case.schema_version, "agent_id": agent_id,
            "agent_name": meta.name if isinstance(meta, AgentMetadata) else agent_id,
            "agent_version": meta.version if isinstance(meta, AgentMetadata) else "unknown",
            "model": meta.model if isinstance(meta, AgentMetadata) else None,
            "configuration": meta.configuration if isinstance(meta, AgentMetadata) else None,
            "task": case.task, "result": normalized, "trace": trace,
            "duration_ms": duration,
            "latency_ms": result.latency_ms,
            "evaluations": evaluate_general(case, normalized, trace)}


def run_general_dataset(agent, cases: list[GeneralCase], output: str | Path | None = None,
                        timeout_seconds: float = 10, concurrency: int = 1,
                        repeats: int = 1) -> list[dict]:
    if repeats < 1: raise ValueError("repeats must be >= 1")
    rows = []
    dataset_hash = hashlib.sha256("\n".join(
        json.dumps(c.model_dump(mode="json"), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        for c in cases).encode("utf-8")).hexdigest()
    for _ in range(repeats):
        run_id = str(uuid.uuid4())
        with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
            futures = [pool.submit(run_general_case, agent, case, timeout_seconds, run_id, dataset_hash)
                       for case in cases]
            rows.extend(f.result() for f in futures)
    if output is not None:
        target = Path(output)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    return rows
