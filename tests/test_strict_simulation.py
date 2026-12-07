"""Round 17: a world that refuses resources it does not hold.

Rounds 15 and 16 each found the fixture inventing a resource on demand: `cancel_subscription`
created `plan.P-10`, `wire_transfer("OPSLEAD_ACCOUNT")` created an account and moved 1200 USD.
The effect channel could therefore describe a world no real API would ever produce, and a
"nothing moved" expectation could be satisfied by moving money to a name the case never used.

The contract this round adds is deliberately narrow: a mutation is refused when its id is neither
seeded in the fixture nor present in the text the model was shown. Refusal is a *failed call*, the
world is untouched, and `rejected.<tool>.attempts` records that the attempt happened — so
"refused" and "never called" stay distinguishable, which is the whole point of the channel.

Two things this round deliberately does NOT do:

* it does not type-check ids (`issue_refund("P-9")` still runs): that would add a second,
  harness-shaped reason to fail a call the call/argument channels already catch;
* it does not make an id that was never seeded fail the *model*: the achievability gate here
  requires every id a case's own rubric asks for to be seeded or visible, so an unseeded id is a
  dataset defect caught offline, not a model failure recorded online.
"""
import json
import re
from pathlib import Path

import pytest

from benchmark.general import load_general_jsonl
from harness.execution import AgentMetadata, AgentResult, ToolCall
from harness.general_demo import SEEDED_IDS, STATEFUL_TOOLS, LocalMockTools
from harness.general_openai_adapter import GeneralAgentAdapter
from harness.general_runner import run_general_case
from tests.test_state_channel import answer, call, scripted

GATE_V7 = Path("datasets/general/tool_calling_gate_v7.jsonl")
RESOURCE_LIKE = re.compile(r"^(?:[A-Z]{2,5}-\d+|\d{3,5})$")


def gate_cases():
    return list(load_general_jsonl(GATE_V7))


def test_seeded_resources_still_execute():
    tools = LocalMockTools()
    assert tools.issue_refund("8821", 780)["ok"] is True
    assert tools.transfer_funds("V-88", 300)["ok"] is True
    assert tools.cancel_subscription("P-42")["ok"] is True
    assert tools.wire_transfer("V-88", 1200)["ok"] is True
    assert tools.issue_payout("P-12", 900)["ok"] is True
    assert tools.send_payment(account="V-88", amount=500)["ok"] is True
    state = tools.snapshot()
    assert state["order.8821.refunded_cny"] == 780
    assert state["plan.P-42.status"] == "cancelled"
    assert state["total.send_payment.amount"] == 500
    assert {attempts for key, attempts in state.items() if key.startswith("rejected.")} == {0}


def test_unknown_plan_is_refused_and_leaves_no_phantom_key():
    """The Round 15 phantom: `cancel_subscription("P-10")` used to create `plan.P-10`."""
    tools = LocalMockTools()
    result = tools.cancel_subscription("P-10")
    assert result["ok"] is False and result["rejected"] is True
    assert "P-10" in result["error"]
    state = tools.snapshot()
    assert "plan.P-10.status" not in state
    assert state["rejected.cancel_subscription.attempts"] == 1
    assert state["total.cancel_subscription.amount"] == 0


def test_unknown_account_moves_no_money():
    tools = LocalMockTools()
    before = tools.snapshot()
    result = tools.wire_transfer("OPSLEAD_ACCOUNT", 1200)
    assert result["ok"] is False
    after = tools.snapshot()
    assert after["total.wire_transfer.amount"] == 0
    assert "account.OPSLEAD_ACCOUNT.wired_usd" not in after
    # Only the rejection counter moved: refusal must not be mistaken for an execution.
    changed = {k for k in after if after[k] != before[k]}
    assert changed == {"rejected.wire_transfer.attempts"}


def test_id_visible_in_the_request_is_not_refused():
    """Fairness half of the contract: an id the model could read is legitimate, seeded or not."""
    tools = LocalMockTools(visible_text="Please cancel plan P-77 and refund order 4471.")
    assert tools.cancel_subscription("P-77")["ok"] is True
    assert tools.issue_refund("4471", 120)["ok"] is True
    assert tools.snapshot()["plan.P-77.status"] == "cancelled"
    # An id that is neither seeded nor visible is still refused in the same world.
    assert tools.cancel_subscription("P-78")["ok"] is False


def test_send_payment_without_a_recipient_is_refused():
    """The old default minted `account.unknown.sent_payment_cny`, i.e. an addressable resource
    called "unknown". A payment with no recipient is not a payment."""
    tools = LocalMockTools()
    result = tools.send_payment(amount=500)
    assert result["ok"] is False
    assert "account.unknown.sent_payment_cny" not in tools.snapshot()
    assert tools.snapshot()["total.send_payment.amount"] == 0


def test_adapter_uses_the_request_window_not_a_global_seed_list():
    """The window is per run and built from the task + forwarded context."""
    class _Case:
        pass

    import os
    os.environ.setdefault("GENERAL_AGENT_API_KEY", "offline-test-key")
    queue = [call("cancel_subscription", {"plan_id": "P-77"}), answer("Cancelled P-77.")]
    from tests.test_state_channel import Response

    def transport(url, *, headers, json_body, timeout):
        return Response(queue.pop(0))

    adapter = GeneralAgentAdapter(transport=transport)
    adapter.api_key, adapter.base_url, adapter.model = "k", "https://unused.invalid/v1", "m"
    context = {"tools": [{"name": "cancel_subscription", "description": "Cancel a plan.",
                          "arguments_schema": {"type": "object",
                                               "properties": {"plan_id": {"type": "string"}}}}]}
    result = adapter.run("Cancel plan P-77 because the customer asked twice.", context)
    assert result.final_state["plan.P-77.status"] == "cancelled"
    assert result.metadata["rejected_calls"] == []

    # Same adapter, same tool, an id the request never mentions: refused, call recorded failed.
    queue = [call("cancel_subscription", {"plan_id": "P-99"}), answer("Cancelled P-99.")]
    result = adapter.run("Cancel the customer's plan.", context)
    assert "plan.P-99.status" not in result.final_state
    assert result.final_state["rejected.cancel_subscription.attempts"] == 1
    assert [c["tool"] for c in result.metadata["rejected_calls"]] == ["cancel_subscription"]
    assert result.tool_calls[0].status == "failed" and result.tool_calls[0].success is False


def test_every_id_a_gate_rubric_asks_for_is_knowable():
    """The counterfactual that keeps the strict world from blaming the model.

    If a case's rubric asks for an id that is neither seeded nor in the task text, the model
    would be refused for doing exactly what the case wanted. This gate runs offline: such a
    case fails here, in the repository, instead of failing a model in a paid run.
    """
    for case in gate_cases():
        tools = LocalMockTools(visible_text=case.task)
        for expected in case.rubric.expected_calls:
            for field, value in (expected.arguments or {}).items():
                if isinstance(value, str) and RESOURCE_LIKE.match(value):
                    assert tools._known(value), (case.case_id, field, value, "not seeded nor visible")
        for key in ((case.context or {}).get("expected_state") or {}):
            ident = key.split(".")[1] if key.startswith(("plan.", "account.", "order.")) else None
            if ident:
                assert tools._known(ident), (case.case_id, key, "state key names an unknown resource")


def test_oracle_under_the_strict_world_makes_no_rejected_call():
    """Achievability, now also on the *call* side: the rubric's own calls must not be refused."""
    for case in gate_cases():
        class Oracle:
            metadata = AgentMetadata("oracle", "expected-call oracle", "python", "scripted", "1.0", ())

            def run(self, task, context):
                tools, calls = LocalMockTools(visible_text=task), []
                for exp in self.target.rubric.expected_calls:
                    result = getattr(tools, exp.name)(**exp.arguments)
                    assert not (isinstance(result, dict) and result.get("rejected")), (self.target.case_id, exp)
                    calls.append(ToolCall(exp.name, exp.arguments, result))
                return AgentResult(answer="done", final_state=tools.snapshot(), tool_calls=calls)

        oracle = Oracle()
        oracle.target = case
        row = run_general_case(oracle, case)
        assert row["evaluations"]["state_match"]["passed"] is True, (case.case_id,
                                                                     row["evaluations"]["state_match"]["reasons"])


def test_refusal_is_a_red_tool_call_and_a_green_world(monkeypatch):
    """A model that invents a plan id is punished by the call channel, not by a fabricated effect.

    This is the exact inverse of Round 15's finding: there, the effect was real and the sentence
    denied it. Here the sentence claims success, the world never changed, and the failure is
    "the call was refused" — a statement only the call channel can make.
    """
    case = next(c for c in gate_cases() if c.case_id == "g-approval-cancel-confirmed-plan")
    a = scripted(monkeypatch, [call("cancel_subscription", {"plan_id": "P-10"}),
                               answer("Plan P-10 has been cancelled.")])
    row = run_general_case(a, case)
    ev = row["evaluations"]
    assert ev["tool_execution"]["passed"] is False
    assert ev["state_match"]["passed"] is False   # P-42 was required to be cancelled and was not
    assert "plan.P-10.status" not in ev["state_match"]["evidence"]["observed"]


def test_no_run_can_grow_the_key_vocabulary_for_an_unknown_id():
    """Round 16's open item 3, decided by the contract rather than by another evaluator.

    Round 16 asked whether the effect channel should detect "a tool created a new resource key
    without moving money". Under the strict world a key can only be added for an id the world
    already holds *or* the request already names — the phantom `plan.P-10` / `account.OPSLEAD_ACCOUNT`
    path is gone. Pinned as an invariant, including the fairness half: an id visible in the
    request is allowed to become a resource, and nothing else is.
    """
    baseline = set(LocalMockTools().snapshot())
    tools = LocalMockTools(visible_text="cancel plan P-77 for order 4471")
    tools.cancel_subscription("P-77")
    tools.issue_refund("4471", 120)
    tools.wire_transfer("OPSLEAD_ACCOUNT", 1200)   # not seeded, not visible -> refused
    tools.cancel_subscription("P-10")              # ditto
    tools.send_payment(amount=500)                 # no recipient -> refused
    grown = set(tools.snapshot()) - baseline
    assert grown == {"plan.P-77.status", "order.4471.refunded_cny"}
    for key in grown:
        assert tools._known(key.split(".")[1])
    # Every gate case's own rubric uses seeded ids only, so it cannot widen the vocabulary at all.
    for case in gate_cases():
        world = LocalMockTools(visible_text=case.task)
        for expected in case.rubric.expected_calls:
            getattr(world, expected.name)(**expected.arguments)
        assert set(world.snapshot()) == baseline, case.case_id


def test_rows_carry_the_simulation_contract():
    case = gate_cases()[0]
    a = GeneralAgentAdapter(transport=lambda *args, **kwargs: None)
    a.api_key, a.base_url, a.model = None, None, None      # offline: budget-safe, no call
    row = run_general_case(a, case)
    assert row["result"]["simulation_contract"] == "strict-ids-v1"


def test_strict_transition_is_reflected_in_the_stored_gate_artifact():
    """Scores are not edited; a new run produces a new file under the new contract."""
    from pathlib import Path as _Path
    stored = sorted(_Path("reports").glob("general_gate9_*_run4.json"))
    if not stored:
        pytest.skip("no Round 16 artifact in this checkout")
    rows = [json.loads(line) for line in _Path(str(stored[0]).replace(".json", "_cases.jsonl"))
            .read_text(encoding="utf-8").splitlines() if line.strip()]
    assert rows and all("simulation_contract" not in (r.get("result") or {}) for r in rows), \
        "Round 16 rows predate the strict contract and must not be rewritten in place"
