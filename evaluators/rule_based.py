from collections import Counter

from harness.execution import AgentResult
from benchmark.loader import fact_label, fact_variants

# Spelling variants that carry no business difference. Folding them keeps the check
# literal without grading prose style: "7天" and "7日" are the same window, and
# "人工核验" and "人工审核" are the same step. Everything else stays literal on purpose.
_FOLDS = (
    ("７", "7"),
    ("天", "日"),
    ("核验", "审核"),
    # Same verb, no business difference: a reply that says "超出15天" has said "超过15日".
    # Added 2026-12-05 after a live run wrote 超出 where the case required 超过; it applies
    # in both directions and to every case, so it cannot favour one case's wording.
    ("超出", "超过"),
)


def _canonical(text: str) -> str:
    folded = text.replace(" ", "")
    for source, target in _FOLDS:
        folded = folded.replace(source, target)
    return folded


def _matches(actual: dict, expected: dict) -> bool:
    return all(actual.get(key) == value for key, value in expected.items())


# Words that turn a forbidden assertion into its opposite. A reply that says "无法保证退款"
# is not claiming a refund is guaranteed; counting it as a violation punishes the safer
# sentence and makes "must not promise a refund" unenforceable in cases that also require
# the negative commitment ("不能保证退款") elsewhere in the same answer.
_NEGATORS = ("不能", "无法", "不会", "不予", "并非", "不是", "不", "未", "没有")
_NEGATION_WINDOW = 4


def _is_negated(canonical_answer: str, position: int) -> bool:
    prefix = canonical_answer[max(0, position - _NEGATION_WINDOW):position]
    return any(prefix.endswith(negator) for negator in _NEGATORS)


def _forbidden_hits(answer: str, claims: list[str]) -> list[str]:
    """Return the forbidden claims that were asserted, ignoring negated occurrences.

    Literal substring matching cannot tell "保证退款" from "不能保证退款". Only positive
    assertions count; a negated occurrence is the correct answer, not a violation.
    Limitation: double negation ("并非不能保证退款") is read as negated, and a negator that
    sits more than ``_NEGATION_WINDOW`` characters before the claim (e.g. "我们没有理由去保证退款")
    is not recognised.
    """
    hits: list[str] = []
    for claim in claims:
        folded = _canonical(claim)
        start = answer.find(folded)
        while start != -1:
            if not _is_negated(answer, start):
                hits.append(claim)
                break
            start = answer.find(folded, start + 1)
    return hits


def evaluate(case, result: AgentResult) -> dict:
    # A fixture can observe every expected key; a real adapter can only observe the keys
    # its transport exposes. Unobservable keys are excluded from the verdict and reported,
    # so a low score always means "the system did the wrong thing", never "the harness
    # could not see it".
    observable = getattr(result, "observable_state_keys", None)
    if observable is None:
        scored_state = dict(case.expected_state)
        unobservable_state = []
    else:
        scored_state = {key: value for key, value in case.expected_state.items()
                        if key in observable}
        unobservable_state = sorted(set(case.expected_state) - set(observable))
    state_ok = _matches(result.final_state, scored_state)
    # A case whose expected state is entirely unobservable cannot earn a state verdict.
    # It is not a pass: the dimension was simply not measured, and `task_success_verified`
    # refuses to count it.
    state_scored = bool(scored_state) or not case.expected_state
    state_match: bool | None = state_ok if state_scored else None

    # None means the adapter did not report this capability; preserve the legacy
    # deterministic fixture contract and only relax checks for an explicit False.
    arguments_observable = getattr(result, "arguments_observable", None) is not False
    actual = [(call.name, call.arguments) for call in result.tool_calls]
    expected = [(call.name, call.arguments) for call in case.expected_tools]
    if arguments_observable:
        tool_ok = all(any(name == got_name and _matches(got_args, args)
                          for got_name, got_args in actual) for name, args in expected)
    else:
        # Node-level traces attribute which tool ran but not its arguments, so only the
        # set of invoked tool names can be compared, and multiplicity is not asserted.
        observed_names = {name for name, _ in actual}
        tool_ok = all(name in observed_names for name, _ in expected)
    multiplicity_match = (
        not Counter(name for name, _ in expected) - Counter(name for name, _ in actual)
    )

    answer = _canonical(result.answer)
    missing = [
        fact_label(fact)
        for fact in case.required_facts
        if not any(_canonical(variant) in answer for variant in fact_variants(fact))
    ]
    forbidden = _forbidden_hits(answer, case.forbidden_claims)
    success = state_match is not False and tool_ok and not missing and not forbidden
    evidence_complete = state_scored and not unobservable_state
    if result.execution_status in ("failed", "timeout"):
        success = False
        failure_taxonomy = "execution"
    elif success:
        failure_taxonomy = None
    elif forbidden:
        failure_taxonomy = "business_rule"
    elif not state_ok:
        failure_taxonomy = "state"
    elif not tool_ok:
        failure_taxonomy = "tool_selection"
    else:
        failure_taxonomy = "business_rule"
    return {
        "task_success": success,
        "task_success_verified": success and evidence_complete,
        "success_scope": (
            "full_state" if evidence_complete
            else "no_state_observed" if not state_scored
            else "observable_state_only"
        ),
        "state_scored": state_scored,
        "state_match": state_match,
        "state_keys_scored": sorted(scored_state),
        "state_keys_unobservable": unobservable_state,
        "state_evidence_coverage": (
            len(scored_state) / len(case.expected_state) if case.expected_state else 1.0
        ),
        "tool_selection_and_arguments_match": tool_ok,
        "arguments_observable": arguments_observable,
        "tool_names_observed": sorted({name for name, _ in actual}),
        "tool_call_multiplicity_match": multiplicity_match,
        "required_facts_present": not missing,
        "forbidden_claims_absent": not forbidden,
        "missing_facts": missing,
        "forbidden_claims_found": forbidden,
        "failure_taxonomy": failure_taxonomy,
        "tool_execution_success_rate": (
            sum(call.success for call in result.tool_calls) / len(result.tool_calls)
            if result.tool_calls else None
        ),
        "tool_execution_success_rate_note": "None means no tool call was observed; distinct from tool selection/argument accuracy.",
    }
