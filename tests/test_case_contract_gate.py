"""A case may not assert a state key the service cannot return, or contradict itself.

Two defects shipped in the write-like set and went unnoticed until a live run: cases
expected `missing_order_info` and `refund_guaranteed`, which no part of the V2 contract
produces. Those cases could never pass, and because an unobservable key is excluded from
the verdict, they looked like ordinary content failures instead of case bugs. The same run
showed a required fact that duplicated a forbidden claim, so satisfying the case required
violating it.

These tests are the gate: every expected state key must be projectable, and no case may
require a phrase it also forbids.
"""
from pathlib import Path

import pytest

from benchmark.loader import fact_variants, load_jsonl
from harness.real_contract import ADAPTER_STATE_KEYS

DATASETS = sorted(Path("datasets/enterprise").glob("*.jsonl"))
CASES = [(path.name, case) for path in DATASETS for case in load_jsonl(path)]


def test_every_dataset_loads_and_is_not_empty():
    assert DATASETS, "no benchmark dataset found"
    for path in DATASETS:
        assert load_jsonl(path), f"{path} has no cases"


@pytest.mark.parametrize("dataset,case", CASES, ids=[f"{d}:{c.id}" for d, c in CASES])
def test_expected_state_keys_are_observable(dataset, case):
    unprojectable = sorted(set(case.expected_state) - set(ADAPTER_STATE_KEYS))
    assert not unprojectable, (
        f"{dataset}:{case.id} expects {unprojectable}, which the adapter never projects. "
        "Add the key to the contract projection or drop it from the case."
    )


@pytest.mark.parametrize("dataset,case", CASES, ids=[f"{d}:{c.id}" for d, c in CASES])
def test_no_case_requires_a_phrase_it_forbids(dataset, case):
    required = {variant for fact in case.required_facts for variant in fact_variants(fact)}
    overlap = sorted(required & set(case.forbidden_claims))
    assert not overlap, f"{dataset}:{case.id} both requires and forbids {overlap}"


@pytest.mark.parametrize("dataset,case", CASES, ids=[f"{d}:{c.id}" for d, c in CASES])
def test_every_accepted_wording_is_a_real_alternative(dataset, case):
    # Variants are a reviewed contract, not a wildcard. A one-character variant would match
    # almost any answer and quietly turn the fact into a free pass.
    for fact in case.required_facts:
        variants = fact_variants(fact)
        assert variants, f"{dataset}:{case.id} has an empty fact group"
        for variant in variants:
            assert len(variant.strip()) >= 2, (
                f"{dataset}:{case.id} accepts {variant!r}, which is too short to mean anything"
            )
        assert len(set(variants)) == len(variants), (
            f"{dataset}:{case.id} lists a duplicate wording in {variants}"
        )


@pytest.mark.parametrize("dataset,case", CASES, ids=[f"{d}:{c.id}" for d, c in CASES])
def test_a_case_expects_something(dataset, case):
    # A case with no facts, no forbidden claims and no state cannot fail; it only inflates
    # the denominator.
    assert case.required_facts or case.forbidden_claims or case.expected_state, (
        f"{dataset}:{case.id} asserts nothing"
    )
