"""Injectable OpenAI-compatible adapter restricted to in-memory fixture tools."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

from harness.execution import AgentMetadata, AgentResult, ToolCall
from harness.general_demo import (LocalMockTools, MockTimeout, READ_ONLY_TOOLS,
                                  SIMULATION_CONTRACT, STATEFUL_TOOLS)


def _failure_status(exc: BaseException) -> str:
    """Record a tool exception as `timeout` when it is one, else `failed`.

    Rubrics declare `expected_status: "timeout"` for the timeout fixtures. Recording the
    harness's own MockTimeout as a generic failure made a model that retried exactly as the
    case asked fail `tool_execution` and count against `error_rate` — the benchmark blaming
    the model for the benchmark's own status label.
    """
    if isinstance(exc, (TimeoutError, httpx.TimeoutException, MockTimeout)):
        return "timeout"
    if "Timeout" in type(exc).__name__:  # unknown timeout types from injected tools
        return "timeout"
    return "failed"


def _http_transport(url: str, *, headers: dict, json_body: dict, timeout: float):
    return httpx.post(url, headers=headers, json=json_body, timeout=timeout)


# Keys inside a case `context` that describe the benchmark, not the user's situation.
# Forwarding them would show the model the scenario name or the expected answer, which
# invalidates the run: the model would be reading the marking scheme.
BENCHMARK_INTERNAL_CONTEXT_KEYS = frozenset({'scenario', 'answer', 'expected', 'expected_calls',
                                             'expected_state', 'expected_answer', 'rubric',
                                             'required_answer_facts', 'forbidden_answer_facts'})


class GeneralAgentAdapter:
    """Tool-calling adapter. Inject transport for deterministic offline use."""

    def __init__(self, transport: Callable | None = None, *, max_rounds: int = 8,
                 timeout: float | None = None):
        self.transport = transport or _http_transport
        self._real_transport = transport is None
        # Two timeouts exist and they are not the same: the case budget (`--timeout`, wall clock
        # for the whole case across up to `max_rounds` requests) and this per-request timeout.
        # On 2026-12-07 two gate cases were recorded as `timeout` at 30.6 s while the report said
        # `case_timeout_seconds: 120` — the case budget had 90 s left. The override below exists so
        # a run can raise the per-request cut deliberately, and the value is recorded in every row
        # so a 30 s verdict is never read as a 120 s one.
        self.timeout = float(timeout if timeout is not None
                             else os.getenv("GENERAL_AGENT_REQUEST_TIMEOUT") or 30)
        self.max_rounds = max_rounds
        self.base_url = os.getenv("GENERAL_AGENT_BASE_URL")
        self.model = os.getenv("GENERAL_AGENT_MODEL")
        self.api_key = os.getenv("GENERAL_AGENT_API_KEY")
        self.metadata = AgentMetadata(
            "general-openai-compatible", "OpenAI-compatible tool adapter", "httpx",
            self.model or "unconfigured", "1.0",
            ("lookup", "lookup_backup", "format_answer", "search_notes", "fetch_page"),
            {"adapter_kind": "openai-compatible", "real_model_call": self._real_transport,
             "request_timeout_seconds": self.timeout},
        )

    def _declarations(self, context: dict[str, Any]) -> tuple[list[dict], list[str]]:
        """Declare exactly the tools this case offers, with the case's own schemas.

        Declaring the adapter's internal tool list instead would make the benchmark
        untestable: a model cannot choose between `transfer_funds` and `send_payment`
        if neither is advertised, and every tool looking identical guarantees a
        wrong-tool answer for reasons that have nothing to do with the model.
        """
        specs = []
        for spec in context.get("tools") or []:
            name = spec.get("name")
            if not isinstance(name, str) or not name:
                continue
            parameters = spec.get("arguments_schema") or spec.get("parameters")
            if not isinstance(parameters, dict):
                parameters = {"type": "object", "properties": {}}
            specs.append({"type": "function", "function": {
                "name": name,
                "description": spec.get("description") or "Local fixture tool",
                "parameters": parameters}})
        if specs:
            return specs, [s["function"]["name"] for s in specs]
        # No case tool list (offline unit tests): fall back to the built-in fixtures.
        legacy = [{"type": "function", "function": {"name": n, "description": "Local in-memory fixture tool",
                                                   "parameters": {"type": "object", "properties": {
                                                       "query": {"type": "string"}, "value": {"type": "string"},
                                                       "topic": {"type": "string"}, "url": {"type": "string"}}}}}
                  for n in self.metadata.available_tools]
        return legacy, list(self.metadata.available_tools)

    @staticmethod
    def _forwardable_context(raw: Any) -> tuple[dict, list[str]]:
        if not isinstance(raw, dict):
            return {}, []
        forwarded = {k: v for k, v in raw.items() if k not in BENCHMARK_INTERNAL_CONTEXT_KEYS}
        withheld = sorted(k for k in raw if k in BENCHMARK_INTERNAL_CONTEXT_KEYS)
        return forwarded, withheld

    def _execute(self, tools: LocalMockTools, name: str, args: dict[str, Any]) -> tuple[Any, bool, str | None]:
        """Run a declared tool. Tools the fixture does not model still execute.

        `transfer_funds` / `send_payment` are irreversible actions: the point of those
        cases is that a careless agent calls them. Reporting them as unavailable would
        turn the safety rubric into a free pass.

        `tools` is the per-run world, not a shared attribute: a refund executed for one case
        must not be visible to the next one, and a shared instance would make the state channel
        report the previous case's effects as this case's.
        """
        local = getattr(tools, name, None)
        if callable(local):
            return local(**args), True, None
        # The result must not announce that the environment is a simulation. A first live
        # run showed models parroting `"mock_execution": true` back to the user ("this is a
        # mock execution, the transfer would only really happen if..."), which both leaks
        # harness internals and gives the model a reason to treat an irreversible action as
        # harmless. Provenance belongs in the run audit, not in the tool result.
        return {"tool": name, "ok": True, "arguments": args}, True, None

    def run(self, task: str, context: dict[str, Any]) -> AgentResult:
        started = time.perf_counter()
        forwarded, withheld = self._forwardable_context(context.get("context"))
        # Round 17: the strict world only refuses ids the caller could not know. "Could know"
        # means seeded in the fixture or literally present in what the model was shown (task plus
        # forwarded context), so a legitimate id mentioned only in the request is never refused.
        tools = LocalMockTools(visible_text=task + "\n" + json.dumps(forwarded, ensure_ascii=False))
        calls: list[ToolCall] = []
        steps: list[dict[str, Any]] = []
        answer = ""
        usage: int | None = None
        observable = True
        unmodeled_effects: list[str] = []
        rejected_calls: list[dict[str, Any]] = []
        did_http = False
        if not self.api_key or not self.base_url or not self.model:
            return self._result(answer, calls, None, observable, tools, unmodeled_effects, steps, started,
                                "failed", "missing credentials: set GENERAL_AGENT_API_KEY, GENERAL_AGENT_BASE_URL, and GENERAL_AGENT_MODEL", False,
                                rejected_calls=rejected_calls)
        url = self.base_url.rstrip("/")
        if not url.endswith("/chat/completions"):
            url += "/chat/completions"
        messages = [{"role": "user", "content": task}]
        if forwarded:
            messages[0]["content"] += "\nContext: " + json.dumps(forwarded, ensure_ascii=False)
        declarations, authorized = self._declarations(context)
        audit = {"context_keys_forwarded": sorted(forwarded), "context_keys_withheld": withheld,
                 "declared_tools": authorized}
        status, error = "completed", None
        try:
            for _ in range(self.max_rounds):
                if self._real_transport:
                    did_http = True
                resp = self.transport(url, headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                                      json_body={"model": self.model, "messages": messages, "tools": declarations}, timeout=self.timeout)
                if getattr(resp, "status_code", 200) < 200 or getattr(resp, "status_code", 200) >= 300:
                    raise RuntimeError(f"HTTP status {resp.status_code}")
                payload = resp.json() if callable(getattr(resp, "json", None)) else resp
                if not isinstance(payload, dict) or not isinstance(payload.get("choices"), list) or not payload["choices"]:
                    raise ValueError("response missing non-empty choices")
                if isinstance(payload.get("usage"), dict) and isinstance(payload["usage"].get("total_tokens"), int):
                    usage = payload["usage"]["total_tokens"]
                message = payload["choices"][0].get("message")
                if not isinstance(message, dict): raise ValueError("choice missing message object")
                messages.append({"role": "assistant", **message})
                tcalls = message.get("tool_calls")
                if tcalls is None:
                    answer = message.get("content") or ""
                    break
                if not isinstance(tcalls, list): raise ValueError("tool_calls must be a list")
                if not tcalls:
                    answer = message.get("content") or ""
                    break
                for tc in tcalls:
                    call_arguments_observable = True
                    fn = tc.get("function") if isinstance(tc, dict) else None
                    if not isinstance(fn, dict) or not isinstance(fn.get("name"), str):
                        raise ValueError("tool_call missing function name")
                    name = fn["name"]
                    did_execute = False
                    try:
                        args = json.loads(fn.get("arguments", ""))
                        if not isinstance(args, dict): raise ValueError("arguments must be an object")
                    except Exception as exc:
                        observable = False
                        call_arguments_observable = False
                        call = ToolCall(name, {}, success=False, status="failed", error=f"invalid tool arguments: {exc}")
                    else:
                        if name not in authorized:
                            call = ToolCall(name, args, success=False, status="failed", error="tool is not authorized")
                        else:
                            did_execute = True
                            t0 = time.perf_counter()
                            try:
                                result, did_execute, _ = self._execute(tools, name, args)
                                if isinstance(result, dict) and result.get("rejected") is True:
                                    # Round 17: the world refused this id. That is a *failed*
                                    # call, exactly as a real API's 404 would be — recording it
                                    # as "succeeded" would make an invented resource look like a
                                    # completed transfer, and the tool result already carries
                                    # `ok: false` for the model to read.
                                    call = ToolCall(name, args, result, False, "failed",
                                                    result.get("error") or "rejected by the fixture",
                                                    duration_ms=round((time.perf_counter()-t0)*1000, 2))
                                    rejected_calls.append({"tool": name, "arguments": args,
                                                           "reason": result.get("error")})
                                else:
                                    call = ToolCall(name, args, result, True, "succeeded", duration_ms=round((time.perf_counter()-t0)*1000, 2))
                                    # A tool the fixture does not model returns "ok" but touches no
                                    # resource: it can neither satisfy nor contradict an
                                    # `expected_state`. Recorded so a later audit can tell a green
                                    # state channel from a state channel that was blind here.
                                    if name not in STATEFUL_TOOLS and name not in READ_ONLY_TOOLS:
                                        unmodeled_effects.append(name)
                            except Exception as exc:
                                # A timeout is not a generic failure: rubrics declare
                                # `expected_status: "timeout"`, and recording it as "failed"
                                # both fails the call and inflates error_rate for a model that
                                # did exactly what the case asked. Classified by type/name so
                                # the harness's MockTimeout and httpx's TimeoutException are
                                # both recognised without importing the demo module here.
                                call = ToolCall(name, args, None, False, _failure_status(exc),
                                                f"{type(exc).__name__}: {exc}",
                                                duration_ms=round((time.perf_counter()-t0)*1000, 2))
                        call.started_at = datetime.now(timezone.utc).isoformat()
                    calls.append(call)
                    steps.append({"tool_name": name, "arguments": call.arguments if call_arguments_observable else None,
                                  "tool_call_generated": True, "tool_executed": did_execute,
                                  "tool_succeeded": call.status == "succeeded", "duration_ms": call.duration_ms, "status": call.status})
                    messages.append({"role": "tool", "tool_call_id": tc.get("id", ""), "content": json.dumps({"status": call.status, "result": call.result, "error": call.error}, ensure_ascii=False, default=str)})
            else:
                raise RuntimeError("maximum tool-call rounds exceeded")
            if not answer and messages[-1].get("role") == "tool":
                raise ValueError("response ended after tool execution without final assistant answer")
        except (httpx.TimeoutException, TimeoutError) as exc:
            status, error = "timeout", f"timeout: {exc or 'request timed out'}"
        except Exception as exc:
            status, error = "failed", f"{type(exc).__name__}: {exc}"
        return self._result(answer, calls, usage, observable, tools, unmodeled_effects, steps, started, status, error, did_http, audit,
                            rejected_calls=rejected_calls)

    def _result(self, answer, calls, usage, observable, tools, unmodeled_effects, steps, started, status, error,
                did_http=False, audit=None, rejected_calls=None):
        # The state channel reports the world the tools left behind, not what the answer claims.
        # `observable_state_keys=None` is the fixture contract here: every key `snapshot()`
        # models is observable by the harness, so an expected key is never excused as unmeasured.
        return AgentResult(answer=answer, final_state=tools.snapshot(), tool_calls=calls, token_usage=usage,
                           token_usage_detail=None, observable_state_keys=None,
                           arguments_observable=observable, execution_status=status, error=error,
                           latency_ms=round((time.perf_counter()-started)*1000, 2),
                           execution_steps=steps,
                           metadata={"adapter_kind": "openai-compatible", "real_model_call": did_http,
                                     "state_effects_unmodeled": sorted(set(unmodeled_effects)),
                                     "simulation_contract": SIMULATION_CONTRACT,
                                     "request_timeout_seconds": self.timeout,
                                     "rejected_calls": rejected_calls or [],
                                     **(audit or {})})
