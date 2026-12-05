"""Adapter for the existing V2 HTTP API.

Write-like wording (refund / after-sales / cancel) is blocked by default: the benchmark
must not create approval rows or park a thread in an interrupt just because a case says
"submit a refund for order 1001".

V2 grew a ``dry_run`` request field for exactly this: the turn is assessed, returns
``approval_status: dry_run_planned`` and creates no approval row. So a write-like case can
now be *sent* — but only when the caller opts in with ``permit_write_like``, and always
with ``dry_run: true``. The adapter re-checks the response and fails loudly if the service
reports a pending approval anyway: a benchmark run that silently lands a write is worse
than one that refuses to start.
"""
import os
import re

import httpx

from benchmark.loader import TestCase
from harness.execution import AgentResult
from harness.real_contract import (
    ADAPTER_STATE_KEYS,
    merge_turn_states,
    observable_state_keys,
    observed_tool_names,
    project_state,
    project_tool_calls,
)

WRITE_LIKE = re.compile(r"退款|申请售后|创建工单|删除|取消订单")


class SupportAgentAPIAdapter:
    name = "enterprise-support-agent-v2"

    def __init__(self, base_url: str | None = None, token: str | None = None,
                 timeout: float = 45, *, permit_write_like: bool = False,
                 transport: httpx.BaseTransport | None = None):
        self.base_url = (base_url or os.getenv("SUPPORT_AGENT_BASE_URL", "http://127.0.0.1:8000")).rstrip("/")
        self.token = token or os.getenv("SUPPORT_AGENT_DEMO_TOKEN")
        if not self.token:
            raise ValueError("Set SUPPORT_AGENT_DEMO_TOKEN to a local demo token")
        self.timeout = timeout
        self.permit_write_like = permit_write_like
        # This adapter never executes a write, in either mode.
        self.dry_run = permit_write_like
        self.transport = transport
        suffix = "+dry-run" if permit_write_like else ""
        self.version = os.getenv("SUPPORT_AGENT_MODEL", "v2-http") + suffix

    def run(self, turns: list[str], case: TestCase) -> AgentResult:
        write_like = bool(WRITE_LIKE.search(" ".join(turns)))
        if write_like and not self.permit_write_like:
            raise ValueError(
                "write-like case blocked by read-only adapter "
                "(construct with permit_write_like=True to send it under dry_run)"
            )
        thread_id = None
        calls = []
        last: dict = {}
        responses: list[dict] = []
        turn_states: list[dict] = []
        answers: list[str] = []
        with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
            for question in turns:
                payload: dict = {"question": question}
                if thread_id:
                    payload["thread_id"] = thread_id
                if self.dry_run:
                    payload["dry_run"] = True
                response = client.post(
                    f"{self.base_url}/chat",
                    headers={"Authorization": f"Bearer {self.token}"},
                    json=payload,
                )
                response.raise_for_status()
                last = response.json()
                if write_like and last.get("approval_status") == "pending":
                    raise RuntimeError(
                        "dry_run was not honoured: the service reported a pending approval "
                        f"(action_id={last.get('action_id')!r}). The evaluation must not "
                        "create approval rows."
                    )
                responses.append(last)
                thread_id = last["thread_id"]
                calls.extend(project_tool_calls(list(last.get("events") or [])))
                turn_states.append(project_state(last))
                answers.append(str(last.get("answer", "")))
        merged = merge_turn_states(turn_states)
        return AgentResult(
            # A multi-turn case is one conversation: a fact stated in turn one still counts.
            # Grading only the last answer made MULTI-INTENT-01 look like it never said
            # "定制商品不适用无理由退货", although turn one said exactly that.
            answer="\n".join(answer for answer in answers if answer.strip()),
            final_state={key: merged[key] for key in ADAPTER_STATE_KEYS},
            tool_calls=calls,
            token_usage=None,
            # Declared per run: eligibility keys only count once the service returns them.
            observable_state_keys=observable_state_keys(responses),
            arguments_observable=False,
        )


def describe_observation(calls) -> str:
    return ", ".join(observed_tool_names(calls)) or "no tool node observed"
