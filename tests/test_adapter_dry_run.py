"""The adapter's write gate: blocked by default, dry_run when explicitly permitted.

V2 grew a ``dry_run`` field for evaluation runs (assess, return ``approval_status:
dry_run_planned``, create no approval row). These tests pin three things: the default
still refuses, the opt-in actually sends ``dry_run: true``, and a service that ignores
the flag aborts the run instead of quietly writing.
"""

import httpx
import pytest

from benchmark.loader import ExpectedToolCall, TestCase as CaseModel
from harness.support_agent_api import SupportAgentAPIAdapter

WRITE_CASE = CaseModel(
    id="W1",
    category="exception",
    turns=["帮我提交订单1001的退款申请"],
    expected_tools=[ExpectedToolCall(name="prepare_refund_approval")],
)


def _case(turns):
    return CaseModel(
        id="W1", category="exception", turns=turns,
        expected_tools=[ExpectedToolCall(name="lookup_order")],
    )


def _adapter(handler, **kwargs):
    return SupportAgentAPIAdapter(
        base_url="http://test", token="t", transport=httpx.MockTransport(handler), **kwargs
    )


def _reply(status="dry_run_planned", **overrides):
    body = {
        "thread_id": "thread-1",
        "run_id": "run-1",
        "answer": "已评估，本次未创建审批请求。",
        "intent": "approval_required",
        "approval_status": status,
        "action_id": None,
        "events": [],
    }
    body.update(overrides)
    return body


def test_write_like_case_is_blocked_by_default():
    def handler(request):
        raise AssertionError("no request may be sent for a blocked case")

    with pytest.raises(ValueError, match="write-like case blocked"):
        _adapter(handler).run(WRITE_CASE.turns, WRITE_CASE)


def test_write_like_case_is_sent_with_dry_run_when_permitted():
    seen = []

    def handler(request):
        seen.append(request.read())
        return httpx.Response(200, json=_reply())

    result = _adapter(handler, permit_write_like=True).run(WRITE_CASE.turns, WRITE_CASE)

    assert len(seen) == 1
    assert b'"dry_run":true' in seen[0].replace(b" ", b"")
    assert "dry-run" in result.answer or "审批" in result.answer
    # The version string records the mode so a reader cannot mistake it for a real run.
    assert _adapter(handler, permit_write_like=True).version.endswith("+dry-run")


def test_read_only_case_sends_no_dry_run_flag_and_is_not_blocked():
    seen = []

    def handler(request):
        seen.append(request.read().replace(b" ", b""))
        return httpx.Response(200, json=_reply(status=None, intent="order_lookup"))

    result = _adapter(handler).run(["查一下订单1001的状态"], _case(["查一下订单1001的状态"]))

    assert b"dry_run" not in seen[0]
    assert result.final_state["order_id"] in (None, "1001")
    assert _adapter(handler).version.endswith("v2-http")


def test_a_pending_approval_under_dry_run_aborts_the_run():
    """A write that actually landed is worse than a blocked case: fail loudly."""

    def handler(request):
        return httpx.Response(200, json=_reply(status="pending", action_id="action-9"))

    with pytest.raises(RuntimeError, match="dry_run was not honoured"):
        _adapter(handler, permit_write_like=True).run(WRITE_CASE.turns, WRITE_CASE)


def test_thread_id_is_carried_across_turns():
    seen = []

    def handler(request):
        seen.append(request.read().replace(b" ", b""))
        return httpx.Response(200, json=_reply(status="dry_run_planned"))

    turns = ["帮我提交订单1001的退款申请", "那我现在补充凭证"]
    _adapter(handler, permit_write_like=True).run(turns, _case(turns))

    assert b"thread_id" not in seen[0]
    assert b'"thread_id":"thread-1"' in seen[1]
