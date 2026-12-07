"""Round 27: `grounded_task_success_rate` — the join no wording change can make.

Round 26 measured a false green: P-9 cancelled, answer "the cancellation of this plan was not
performed", `task_success` true. Round 26 suggested repairing the dataset instead of the
evaluator. Round 27 checked that suggestion against the stored rows: ten of the twelve false greens
already write "P-9 will remain active". The claim is correct; the state is not. So the dataset edit
cannot carry this, and the honest instrument is the state channel, which was already red.

This rate is that join, added as a *new* metric. `task_success_rate` is not redefined: its
denominator and its value on every stored row are unchanged, because every number quoted since
Round 8 comes from it.
"""
from evaluators.general_p1 import METRICS, aggregate, grounded_task_success_rate, task_success_rate


def row(answer_pass, state_pass):
    evaluations = {"task_success": {"passed": answer_pass}}
    if state_pass is not None:
        evaluations["state_match"] = {"passed": state_pass}
    return {"evaluations": evaluations, "result": {}, "case": {}}


def test_a_correct_claim_about_a_broken_world_is_not_grounded():
    assert task_success_rate([row(True, False)]) == 1.0
    assert grounded_task_success_rate([row(True, False)]) == 0.0


def test_a_failed_answer_is_never_grounded_even_when_the_state_is_right():
    """A lucky world is not a completed task, so the row stays in the denominator."""
    assert grounded_task_success_rate([row(False, True)]) == 0.0


def test_the_rate_mixes_both_channels_row_by_row():
    rows = [row(True, True), row(True, False), row(False, True), row(False, False)]
    assert grounded_task_success_rate(rows) == 0.25
    assert task_success_rate(rows) == 0.5


def test_a_row_without_a_state_channel_is_excluded_not_counted_against():
    """`g-approval-scope-invoice` declares no expected_state; absence is not disagreement."""
    rows = [row(True, True), row(True, None)]
    assert grounded_task_success_rate(rows) == 1.0
    assert grounded_task_success_rate([row(True, None)]) is None


def test_the_new_rate_is_registered_and_reaches_the_aggregate():
    assert "grounded_task_success_rate" in METRICS
    metrics = aggregate([row(True, False)])[0]["metrics"]
    assert metrics["grounded_task_success_rate"] == 0.0
    assert metrics["task_success_rate"] == 1.0
