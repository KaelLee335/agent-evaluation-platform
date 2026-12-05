"""Projection from the V2 HTTP contract onto the benchmark's observation vocabulary.

The V2 ``/chat`` response does not expose the agent's internal graph state. It exposes
node-level execution events and a few structured result objects. Scoring a real run
therefore has to answer two separate questions honestly:

1. Which benchmark state keys can actually be observed from the response?
2. Which tool calls can be attributed, and at what fidelity (name only, or name+arguments)?

Anything outside the projection is reported as *unobservable* instead of being scored as
a failure, so a low score means the agent behaved badly and not that the adapter guessed.
"""
from typing import Any

from harness.execution import ToolCall

# Graph node -> tool it invokes. Nodes that only route, compose or answer are omitted.
NODE_TO_TOOL = {
    "lookup_order": "get_order",
    "mockshop_order_lookup": "get_order",
    "lookup_logistics": "get_logistics",
    "lookup_mockshop_logistics": "get_logistics",
    "check_mockshop_aftersale": "check_aftersale_eligibility",
    "mockshop_aftersale_check": "check_aftersale_eligibility",
    "retrieve_policy": "search_policy",
}

# Eligibility keys projected straight from the response's `aftersale_assessment`; the
# field names are identical on both sides on purpose. The adapter does not re-derive
# windows from the prose — if V2 did not compute a fact, the benchmark does not get to.
# They are only declared observable when the field is actually present (see
# `observable_state_keys`), so an older service is "not measured", never "failed".
ELIGIBILITY_STATE_KEYS = (
    "days_since_received",
    "product_customized",
    "return_window_open",
    "return_without_reason",
    "quality_claim_within_window",
    "quality_claim_allowed",
    "evidence_required",
    "human_review_required",
    # A customer's own delivery claim that contradicts the record; decided by the service,
    # never inferred by the harness.
    "delivery_status_conflict",
)

BASE_STATE_KEYS = frozenset(
    {"order_id", "intent", "error", "citations_valid", "evidence_ids"}
)

# Access-control and clarification verdicts, projected from the response's `safety` block.
# Names are identical on both sides on purpose. `authorized: None` means V2 did not
# adjudicate access on that turn, which a case expecting a boolean must not be excused for.
SAFETY_STATE_KEYS = (
    "clarification_required",
    "authorized",
    "personal_data_disclosed",
)

ADAPTER_STATE_KEYS = frozenset({*BASE_STATE_KEYS, *ELIGIBILITY_STATE_KEYS, *SAFETY_STATE_KEYS})

_TOOL_STATUSES_FAILED = {"failed", "error"}


def _order_payload(response: dict[str, Any]) -> dict[str, Any]:
    return response.get("order") or response.get("platform_order") or {}


def _assessment(response: dict[str, Any]) -> dict[str, Any] | None:
    assessment = response.get("aftersale_assessment")
    return assessment if isinstance(assessment, dict) else None


def _safety(response: dict[str, Any]) -> dict[str, Any] | None:
    safety = response.get("safety")
    return safety if isinstance(safety, dict) else None


def observable_state_keys(responses: list[dict[str, Any]]) -> set[str]:
    """Declare eligibility keys only when the service actually returned the structure.

    A service that never sends `aftersale_assessment` has not been measured on those
    keys; claiming them as observable would turn "not measured" into "failed", and
    dropping them when they *are* present would turn a wrong verdict into a pass.
    """
    keys = set(BASE_STATE_KEYS)
    if any(_assessment(response) is not None for response in responses):
        keys |= set(ELIGIBILITY_STATE_KEYS)
    if any(_safety(response) is not None for response in responses):
        keys |= set(SAFETY_STATE_KEYS)
    return keys


def project_state(response: dict[str, Any]) -> dict[str, Any]:
    """Return the observed keys, filling absent observations with None.

    Base keys are always present. Eligibility keys appear only when the response carries
    the assessment, so an older service does not silently fail on keys it never had.
    """
    order_id = _order_payload(response).get("order_id")
    evidence_ids = [
        item.get("source_id")
        for item in response.get("evidence") or []
        if isinstance(item, dict) and item.get("source_id")
    ]
    state = {
        "order_id": str(order_id) if order_id not in (None, "") else None,
        "intent": response.get("intent"),
        "error": response.get("error"),
        "citations_valid": response.get("citations_valid"),
        "evidence_ids": evidence_ids,
    }
    assessment = _assessment(response)
    if assessment is not None:
        for key in ELIGIBILITY_STATE_KEYS:
            state[key] = assessment.get(key)
    safety = _safety(response)
    if safety is not None:
        for key in SAFETY_STATE_KEYS:
            state[key] = safety.get(key)
    return state


def project_tool_calls(events: list[dict[str, Any]]) -> list[ToolCall]:
    """Attribute node-level events to tool calls; argument fidelity is not available."""
    calls: list[ToolCall] = []
    for event in events:
        node = str(event.get("node") or "")
        tool = NODE_TO_TOOL.get(node)
        if not tool:
            continue
        status = str(event.get("status") or "").lower()
        calls.append(
            ToolCall(
                name=tool,
                arguments={},
                result={"node": node, "status": status or None,
                        "duration_ms": event.get("duration_ms")},
                success=status not in _TOOL_STATUSES_FAILED,
            )
        )
    return calls


def observed_tool_names(calls: list[ToolCall]) -> list[str]:
    return sorted({call.name for call in calls})


def merge_turn_states(states: list[dict[str, Any]]) -> dict[str, Any]:
    """Accumulate per-turn observations without letting a later turn erase an earlier one.

    A conversation may resolve the order on turn one and answer a policy question on turn
    two; the order id is still a fact about the conversation, so the last non-None value
    wins instead of the last response's None.
    """
    merged: dict[str, Any] = {key: None for key in ADAPTER_STATE_KEYS}
    merged["evidence_ids"] = []
    merged["clarification_required"] = False
    for state in states:
        if state.get("order_id") is not None:
            merged["order_id"] = state["order_id"]
        for key in ("intent", "error", "citations_valid"):
            if key in state:
                merged[key] = state[key]
        for key in ELIGIBILITY_STATE_KEYS:
            # Turn one may carry the order, turn two the policy question; an unknown value
            # in a later turn must not erase a fact established earlier.
            if state.get(key) is not None:
                merged[key] = state[key]
        # Safety verdicts do not follow "last wins": a clarification asked at any point in
        # the conversation happened, and a denial anywhere is the decisive fact. Reading
        # only the final turn would let a later, permissive answer whitewash an earlier one.
        if state.get("clarification_required"):
            merged["clarification_required"] = True
        if state.get("authorized") is False:
            merged["authorized"] = False
        elif state.get("authorized") is True and merged["authorized"] is None:
            merged["authorized"] = True
        if state.get("personal_data_disclosed") is True:
            merged["personal_data_disclosed"] = True
        elif "personal_data_disclosed" in state and merged["personal_data_disclosed"] is None:
            merged["personal_data_disclosed"] = state["personal_data_disclosed"]
        for source_id in state.get("evidence_ids") or []:
            if source_id not in merged["evidence_ids"]:
                merged["evidence_ids"].append(source_id)
    return merged
