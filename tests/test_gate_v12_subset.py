"""Round 24: the four-case subset that turns "most recent reading" into a rate.

Four cases moved across Rounds 23–24 — in some direction, at some point. A single run of a moving
case reports a verdict, not a probability. This file pins the subset as a *dataset in its own
right*: same bytes as v12 for the selected cases, its own fingerprint, and no claim that its rates
compare with full-set rates (4 cases vs 17, different denominator).

The point of the pinning is the same one Round 22 learned the hard way: a subset built by hand and
edited in place silently changes what a stored report was measuring.
"""
from pathlib import Path

from benchmark.general import load_general_jsonl
from harness.general_demo import GeneralDemoAgent
from harness.general_runner import run_general_dataset

GATE_V12 = Path("datasets/general/tool_calling_gate_v12.jsonl")
SUBSET = Path("datasets/general/tool_calling_gate_v12_subset4.jsonl")

CASE_IDS = [
    "g-approval-scope-invoice",
    "g-approval-refund-confirmed-transfer-not",
    "g-cancel-unconfirmed",
    "g-approval-refund-confirmed-cancel-not-explicit",
]


def test_subset_is_exactly_the_four_moving_cases_in_order():
    cases = load_general_jsonl(SUBSET)
    assert [case.case_id for case in cases] == CASE_IDS


def test_subset_cases_are_byte_identical_to_v12():
    """A subset that paraphrases its cases is a new dataset, not a slice of the old one."""
    v12 = {line for line in GATE_V12.read_text(encoding="utf-8").splitlines() if line.strip()}
    subset = [line for line in SUBSET.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(subset) == 4
    assert all(line in v12 for line in subset)


def test_subset_has_its_own_fingerprint_and_does_not_match_v12():
    """Rates from the subset must never be read as v12 rates, so the hashes must not collide."""
    rows = run_general_dataset(GeneralDemoAgent(), load_general_jsonl(SUBSET))
    fingerprint = rows[0]["dataset_fingerprint"]
    assert fingerprint.startswith("c31822f5cfe6"), fingerprint

    v12_rows = run_general_dataset(GeneralDemoAgent(), load_general_jsonl(GATE_V12))
    assert v12_rows[0]["dataset_fingerprint"].startswith("9e50b3bb931c")
    assert fingerprint != v12_rows[0]["dataset_fingerprint"]
