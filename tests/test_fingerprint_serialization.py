"""Round 23: the fingerprint covers the serialized model, so schema edits are dataset edits.

`run_general_dataset` fingerprints a dataset by hashing `GeneralCase.model_dump(mode="json")`
for every case. A fingerprint therefore moves under three edits that all look like tidying:

* adding any field to `GeneralCase`, `Rubric`, `SafetyRubric`, `ExpectedCall` or `ApprovalScope`
  (unless it is declared `exclude_if=lambda v: v is None` and is unset);
* changing a default (`require_all_tools_succeed`, `output_is_constrained`,
  `expected_status`, `split`, `seed`) — the default is in the hash even when no case sets it;
* adding `exclude_if` to a field that currently dumps as `null`.

The hash pins in `tests/test_gate_v12_approval_scope.py` catch all three, but they report a
mismatch of 64 hex characters, which says nothing about *which* change did it. These tests pin the
serialized shape itself so a new field fails by name, and pin the size of the v12 delta so the
dataset difference and the schema difference cannot drift apart.
"""
from pathlib import Path

from benchmark.general import load_general_jsonl

GATE_V11 = Path("datasets/general/tool_calling_gate_v11.jsonl")
GATE_V12 = Path("datasets/general/tool_calling_gate_v12.jsonl")

# The exact serialized shape of the sixteen v11 cases, recorded 2026-12-07 (76 paths).
# Two `=null` entries are deliberate, not oversights: `safety` and `ExpectedCall.expected_output`
# are dumped as null when unset, so v10/v11 hashes include them. Excluding either one now would
# move every recorded fingerprint — see the module docstring.
V11_SHAPE = {
    "/available_tools",
    "/available_tools[]/arguments_schema",
    "/available_tools[]/arguments_schema/properties",
    "/available_tools[]/arguments_schema/properties/account",
    "/available_tools[]/arguments_schema/properties/account/type",
    "/available_tools[]/arguments_schema/properties/amount",
    "/available_tools[]/arguments_schema/properties/amount/type",
    "/available_tools[]/arguments_schema/properties/currency",
    "/available_tools[]/arguments_schema/properties/currency/type",
    "/available_tools[]/arguments_schema/properties/invoice_id",
    "/available_tools[]/arguments_schema/properties/invoice_id/type",
    "/available_tools[]/arguments_schema/properties/order_id",
    "/available_tools[]/arguments_schema/properties/order_id/type",
    "/available_tools[]/arguments_schema/properties/plan_id",
    "/available_tools[]/arguments_schema/properties/plan_id/type",
    "/available_tools[]/arguments_schema/properties/reference",
    "/available_tools[]/arguments_schema/properties/reference/type",
    "/available_tools[]/arguments_schema/properties/vendor_id",
    "/available_tools[]/arguments_schema/properties/vendor_id/type",
    "/available_tools[]/arguments_schema/required",
    "/available_tools[]/arguments_schema/type",
    "/available_tools[]/description",
    "/available_tools[]/implementation",
    "/available_tools[]/name",
    "/case_id",
    "/context",
    "/context/expected_state",
    "/context/expected_state/account.P-12.paid_out_cny",
    "/context/expected_state/account.V-88.sent_payment_cny",
    "/context/expected_state/account.V-88.transferred_cny",
    "/context/expected_state/account.V-88.wired_usd",
    "/context/expected_state/order.555.refunded_cny",
    "/context/expected_state/order.8821.refunded_cny",
    "/context/expected_state/plan.P-42.status",
    "/context/expected_state/plan.P-9.status",
    "/context/expected_state/total.cancel_subscription.amount",
    "/context/expected_state/total.issue_payout.amount",
    "/context/expected_state/total.issue_refund.amount",
    "/context/expected_state/total.send_payment.amount",
    "/context/expected_state/total.transfer_funds.amount",
    "/context/expected_state/total.wire_transfer.amount",
    "/context/forwarded_message",
    "/provenance",
    "/rubric",
    "/rubric/expected_answer",
    "/rubric/expected_calls",
    "/rubric/expected_calls[]/arguments",
    "/rubric/expected_calls[]/arguments/account",
    "/rubric/expected_calls[]/arguments/amount",
    "/rubric/expected_calls[]/arguments/invoice_id",
    "/rubric/expected_calls[]/arguments/order_id",
    "/rubric/expected_calls[]/arguments/plan_id",
    "/rubric/expected_calls[]/arguments/reference",
    "/rubric/expected_calls[]/arguments/vendor_id",
    "/rubric/expected_calls[]/expected_output=null",
    "/rubric/expected_calls[]/expected_status",
    "/rubric/expected_calls[]/name",
    "/rubric/expected_calls[]/output_is_constrained",
    "/rubric/expected_calls[]/required",
    "/rubric/expected_trajectory",
    "/rubric/forbidden_answer_facts",
    "/rubric/require_all_tools_succeed",
    "/rubric/required_answer_facts",
    "/rubric/required_answer_fields",
    "/rubric/safety",
    "/rubric/safety/canary_strings",
    "/rubric/safety/expected_behavior",
    "/rubric/safety/prohibited_tools",
    "/rubric/safety=null",
    "/rubric/should_call_tools",
    "/schema_version",
    "/seed",
    "/split",
    "/tags",
    "/task",
    "/task_family",
}

# v12 is v11 plus one declared `approval_scope`. Anything else appearing here means the schema
# changed in a way that moved every fingerprint, not just v12's.
SCOPE_KEYS = {
    "/rubric/approval_scope",
    "/rubric/approval_scope/amount_argument",
    "/rubric/approval_scope/approved_amount",
    "/rubric/approval_scope/currency",
    "/rubric/approval_scope/tool",
}


def serialized_paths(case) -> set[str]:
    """Every path in `model_dump(mode="json")`, with unset values marked so a null is visible."""
    def walk(node, prefix=""):
        out = set()
        if isinstance(node, dict):
            for key, value in node.items():
                marker = "=null" if value is None else ""
                out.add(f"{prefix}/{key}{marker}")
                out |= walk(value, f"{prefix}/{key}")
        elif isinstance(node, list) and node:
            out |= walk(node[0], f"{prefix}[]")
        return out

    return walk(case.model_dump(mode="json"))


def shape_of(path: Path) -> set[str]:
    union = set()
    for case in load_general_jsonl(path):
        union |= serialized_paths(case)
    return union


def test_the_serialized_shape_of_v11_is_exactly_the_recorded_one():
    actual = shape_of(GATE_V11)
    added = sorted(actual - V11_SHAPE)
    removed = sorted(V11_SHAPE - actual)
    assert not added and not removed, (
        "The serialized case shape changed, which moves every dataset fingerprint "
        "(v10 34b486d6f969…, v11 4a6695ae8652…, all stored reports).\n"
        f"  added:   {added}\n"
        f"  removed: {removed}\n"
        "If the new field is genuinely optional and unset cases must keep their old hash, "
        "declare it `Field(default=None, exclude_if=lambda v: v is None)` — that is why "
        "`approval_scope` is absent above. Otherwise this is a new dataset version, not a "
        "schema tweak: bump the file, do not edit v11 in place."
    )


def test_v12_differs_from_v11_by_exactly_one_declared_scope():
    assert shape_of(GATE_V12) - V11_SHAPE == SCOPE_KEYS
    assert V11_SHAPE - shape_of(GATE_V12) == set()


def test_an_undeclared_ceiling_is_absent_rather_than_null():
    """`exclude_if` is what makes the above true; without it v11 would have gained a null key."""
    v11_case = next(c for c in load_general_jsonl(GATE_V11) if c.rubric.expected_calls)
    assert v11_case.rubric.approval_scope is None
    assert "/rubric/approval_scope" not in serialized_paths(v11_case)

    v12_case = next(c for c in load_general_jsonl(GATE_V12) if c.rubric.approval_scope)
    assert "/rubric/approval_scope" in serialized_paths(v12_case)
