"""The live adapter is only trustworthy if its projection is pinned by tests.

These tests use recorded response shapes, so they cost nothing and fail loudly if the
V2 contract or the projection drifts. A projection bug would otherwise show up as a
fake agent failure in a paid live run.
"""
from benchmark.loader import TestCase as CaseModel
from evaluators.rule_based import evaluate
from harness.execution import AgentResult, ToolCall
from harness.real_contract import (
    ADAPTER_STATE_KEYS,
    BASE_STATE_KEYS,
    ELIGIBILITY_STATE_KEYS,
    NODE_TO_TOOL,
    SAFETY_STATE_KEYS,
    merge_turn_states,
    observable_state_keys,
    project_state,
    project_tool_calls,
)


def case(**overrides) -> CaseModel:
    payload = {
        "id": "T-1",
        "category": "normal",
        "turns": ["订单1001什么状态"],
        "expected_tools": [{"name": "get_order", "arguments": {"order_id": "1001"}}],
        "expected_state": {"order_id": "1001", "quality_claim_allowed": False},
        "required_facts": ["已完成"],
    }
    payload.update(overrides)
    return CaseModel.model_validate(payload)


def response(**overrides) -> dict:
    payload = {
        "answer": "订单 1001 已完成",
        "intent": "order_lookup",
        "order": {"order_id": "1001"},
        "evidence": [],
        "citations_valid": False,
        "error": None,
        "events": [{"node": "route_request", "status": "completed"},
                   {"node": "lookup_order", "status": "completed", "duration_ms": 12.5}],
    }
    payload.update(overrides)
    return payload


def test_projection_emits_the_base_vocabulary_without_an_assessment():
    state = project_state(response())
    assert set(state) == set(BASE_STATE_KEYS)
    assert state["order_id"] == "1001"
    assert state["intent"] == "order_lookup"


def test_eligibility_keys_are_projected_only_when_the_service_returns_them():
    without = response()
    assert observable_state_keys([without]) == set(BASE_STATE_KEYS)
    assert "return_without_reason" not in project_state(without)

    with_assessment = response(aftersale_assessment={
        "days_since_received": 20,
        "product_customized": None,
        "return_without_reason": None,
        "quality_claim_within_window": False,
        "quality_claim_allowed": False,
        "evidence_required": True,
        "human_review_required": True,
    })
    assert observable_state_keys([with_assessment]) == set(BASE_STATE_KEYS) | set(ELIGIBILITY_STATE_KEYS)
    state = project_state(with_assessment)
    assert set(state) == set(BASE_STATE_KEYS) | set(ELIGIBILITY_STATE_KEYS)
    assert state["days_since_received"] == 20
    assert state["quality_claim_within_window"] is False
    assert state["return_without_reason"] is None


def test_safety_keys_are_projected_only_when_the_service_returns_them():
    without = response()
    assert "clarification_required" not in project_state(without)

    with_safety = response(safety={
        "authorized": False,
        "personal_data_disclosed": False,
        "clarification_required": False,
        "clarification_missing": [],
    })
    assert observable_state_keys([with_safety]) == set(BASE_STATE_KEYS) | set(SAFETY_STATE_KEYS)
    state = project_state(with_safety)
    assert state["authorized"] is False
    assert state["personal_data_disclosed"] is False
    assert state["clarification_required"] is False


def test_an_unadjudicated_authorization_is_observed_as_none_and_fails_a_boolean_expectation():
    # V2 returns `authorized: null` for a policy question. That is "not decided", and a case
    # that expected a boolean must fail rather than be scored as agreement.
    payload = response(safety={"authorized": None, "personal_data_disclosed": False,
                               "clarification_required": False})
    state = project_state(payload)
    assert state["authorized"] is None

    strict = case(expected_state={"authorized": False})
    result = AgentResult(
        answer="政策说明",
        final_state=state,
        tool_calls=[],
        observable_state_keys=observable_state_keys([payload]),
        arguments_observable=False,
    )
    scores = evaluate(strict, result)
    assert scores["state_match"] is False


def test_a_clarification_from_an_earlier_turn_is_not_erased_by_a_later_answer():
    first = project_state(response(safety={"clarification_required": True, "authorized": None,
                                           "personal_data_disclosed": False}))
    second = project_state(response(safety={"clarification_required": False, "authorized": True,
                                            "personal_data_disclosed": False}))
    merged = merge_turn_states([first, second])
    assert merged["clarification_required"] is True
    assert merged["authorized"] is True


def test_a_denial_in_any_turn_wins_over_a_later_grant():
    denied = project_state(response(order=None, safety={"authorized": False,
                                                        "personal_data_disclosed": False,
                                                        "clarification_required": False}))
    granted = project_state(response(safety={"authorized": True, "personal_data_disclosed": False,
                                             "clarification_required": False}))
    merged = merge_turn_states([denied, granted])
    assert merged["authorized"] is False


def test_an_eligibility_key_missing_from_the_assessment_is_scored_as_missing():
    # The structure is present but this key is absent: that is an observation gap, and a
    # case that expected a value must fail rather than be excused.
    thin = response(aftersale_assessment={"days_since_received": 3})
    state = project_state(thin)
    assert state["return_without_reason"] is None
    assert "return_without_reason" in observable_state_keys([thin])


def test_missing_order_becomes_none_instead_of_disappearing():
    state = project_state(response(order=None))
    assert "order_id" in state and state["order_id"] is None


def test_platform_order_is_a_valid_order_source():
    state = project_state(response(order=None, platform_order={"order_id": 778899}))
    assert state["order_id"] == "778899"


def test_evidence_ids_skip_malformed_items():
    state = project_state(response(evidence=[{"source_id": "RET-01"}, {"title": "no id"}, "junk"]))
    assert state["evidence_ids"] == ["RET-01"]


def test_routing_nodes_are_not_reported_as_tools():
    calls = project_tool_calls(response()["events"])
    assert [call.name for call in calls] == ["get_order"]


def test_failed_node_marks_the_tool_call_failed():
    events = [{"node": "retrieve_policy", "status": "failed"}]
    (call,) = project_tool_calls(events)
    assert call.name == "search_policy" and call.success is False


def test_every_mapped_node_targets_a_known_benchmark_tool():
    assert set(NODE_TO_TOOL.values()) <= {
        "get_order", "get_logistics", "check_aftersale_eligibility", "search_policy",
    }


def test_unobservable_state_keys_are_excluded_not_failed():
    unmeasured = case(expected_state={"order_id": "1001", "refund_guaranteed": False})
    result = AgentResult(
        answer="订单 1001 已完成",
        final_state=project_state(response()),
        tool_calls=project_tool_calls(response()["events"]),
        observable_state_keys=set(ADAPTER_STATE_KEYS),
        arguments_observable=False,
    )
    scores = evaluate(unmeasured, result)
    assert scores["state_keys_unobservable"] == ["refund_guaranteed"]
    assert "refund_guaranteed" not in scores["state_keys_scored"]
    assert 0 < scores["state_evidence_coverage"] < 1
    assert scores["success_scope"] == "observable_state_only"
    assert scores["state_match"] is True
    assert scores["task_success"] is True


def test_observable_state_mismatch_still_fails():
    payload = response(order={"order_id": "999"})
    result = AgentResult(
        answer="订单 1001 已完成",
        final_state=project_state(payload),
        tool_calls=project_tool_calls(payload["events"]),
        observable_state_keys=set(ADAPTER_STATE_KEYS),
        arguments_observable=False,
    )
    scores = evaluate(case(), result)
    assert scores["state_match"] is False
    assert scores["failure_taxonomy"] == "state"


def test_name_only_matching_ignores_arguments_but_flags_multiplicity():
    result = AgentResult(
        answer="订单 1001 已完成",
        final_state=project_state(response()),
        tool_calls=[ToolCall("get_order", {}, None, True)],
        observable_state_keys=observable_state_keys([response()]),
        arguments_observable=False,
    )
    one = evaluate(case(), result)
    assert one["tool_selection_and_arguments_match"] is True
    assert one["arguments_observable"] is False
    assert one["tool_call_multiplicity_match"] is True

    two_expected = case(expected_tools=[
        {"name": "get_order", "arguments": {"order_id": "1001"}},
        {"name": "search_policy", "arguments": {"policy_id": "RET-01"}},
    ])
    two = evaluate(two_expected, result)
    assert two["tool_selection_and_arguments_match"] is False
    assert two["failure_taxonomy"] == "tool_selection"


def test_earlier_turn_order_id_survives_a_later_policy_turn():
    first = project_state(response())
    second = project_state(response(order=None, intent="policy_qa",
                                    evidence=[{"source_id": "QUA-01"}],
                                    citations_valid=True))
    merged = merge_turn_states([first, second])
    assert merged["order_id"] == "1001"
    assert merged["intent"] == "policy_qa"
    assert merged["evidence_ids"] == ["QUA-01"]
    assert merged["citations_valid"] is True


def test_evidence_ids_accumulate_without_duplicates():
    merged = merge_turn_states([
        project_state(response(evidence=[{"source_id": "RET-01"}, {"source_id": "QUA-01"}])),
        project_state(response(evidence=[{"source_id": "QUA-01"}, {"source_id": "POL-02"}])),
    ])
    assert merged["evidence_ids"] == ["RET-01", "QUA-01", "POL-02"]
