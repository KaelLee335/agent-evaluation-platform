"""A comparison report must be able to say whether it is still about the current cases.

The write guard added earlier refuses to overwrite *another agent's* report. It does not
notice that a same-agent report has gone stale, which is exactly what happened on
2026-12-04: `reports/regression.json` kept naming `MULTI-INTENT-01` as the outstanding
failure for an hour after that case was resolved, and only a file timestamp gave it away.

These tests pin the three verdicts — fresh, stale, unknown — and the exit codes of
`--verify`, because "unknown" being reported as "fresh" would restore the original bug.
"""

from __future__ import annotations

import json
import sys

import pytest

from experiments.__main__ import main, verify
from experiments.freshness import (
    assess,
    case_definition_hash,
    dataset_block_from_rows,
    dataset_fingerprint,
)
from experiments.regression import compare_runs

CASES = [
    {
        "id": "CASE-1",
        "category": "normal",
        "turns": ["订单 1001 能退吗"],
        "expected_tools": [{"name": "get_order", "arguments": {"order_id": "1001"}}],
        "expected_state": {"return_window_open": False},
        "required_facts": ["已超期"],
        "forbidden_claims": [],
        "tags": ["return"],
    },
    {
        "id": "CASE-2",
        "category": "boundary",
        "turns": ["政策怎么说"],
        "expected_state": {},
        "required_facts": [],
        "forbidden_claims": ["一定可以退"],
    },
]


def write_dataset(path, cases):
    path.write_text(
        "\n".join(json.dumps(case, ensure_ascii=False) for case in cases) + "\n",
        encoding="utf-8",
    )
    return path


def make_report(path, cases):
    return {"cases": len(cases), "dataset": dataset_fingerprint(path)}


def test_unchanged_dataset_is_fresh(tmp_path):
    dataset = write_dataset(tmp_path / "v1.jsonl", CASES)
    report = make_report(dataset, CASES)

    verdict = assess(report, dataset)

    assert verdict["status"] == "fresh"
    assert verdict["added"] == verdict["removed"] == verdict["changed"] == []


def test_reformatting_the_file_is_still_fresh_but_says_why(tmp_path):
    dataset = write_dataset(tmp_path / "v1.jsonl", CASES)
    report = make_report(dataset, CASES)
    # Same cases, different bytes: reordered keys, extra blank line, a comment.
    reordered = [dict(reversed(list(case.items()))) for case in CASES]
    dataset.write_text(
        "# comment\n\n" + "\n".join(json.dumps(c, ensure_ascii=False) for c in reordered),
        encoding="utf-8",
    )

    verdict = assess(report, dataset)

    assert verdict["status"] == "fresh"
    assert any("reformatting" in reason for reason in verdict["reasons"])


def test_changed_expectation_is_stale_and_names_the_case(tmp_path):
    dataset = write_dataset(tmp_path / "v1.jsonl", CASES)
    report = make_report(dataset, CASES)

    edited = [dict(CASES[0], required_facts=["可以退"]), CASES[1]]
    write_dataset(dataset, edited)

    verdict = assess(report, dataset)

    assert verdict["status"] == "stale"
    assert verdict["changed"] == ["CASE-1"]
    assert any("CASE-1" in reason for reason in verdict["reasons"])


def test_added_and_removed_cases_are_both_stale(tmp_path):
    dataset = write_dataset(tmp_path / "v1.jsonl", CASES)
    report = make_report(dataset, CASES)

    write_dataset(dataset, [CASES[0], dict(CASES[1], id="CASE-3")])

    verdict = assess(report, dataset)

    assert verdict["status"] == "stale"
    assert verdict["added"] == ["CASE-3"]
    assert verdict["removed"] == ["CASE-2"]


def test_report_without_a_fingerprint_is_unknown_never_fresh(tmp_path):
    dataset = write_dataset(tmp_path / "v1.jsonl", CASES)

    verdict = assess({"cases": 2}, dataset)

    assert verdict["status"] == "unknown"
    assert "re-run the comparison" in verdict["reasons"][0]


def test_missing_dataset_file_is_unknown_not_stale(tmp_path):
    dataset = write_dataset(tmp_path / "v1.jsonl", CASES)
    report = make_report(dataset, CASES)
    dataset.unlink()

    verdict = assess(report, dataset)

    assert verdict["status"] == "unknown"
    assert "cannot read dataset" in verdict["reasons"][0]


def test_same_content_under_another_path_is_fresh(tmp_path):
    first = write_dataset(tmp_path / "v1.jsonl", CASES)
    report = make_report(first, CASES)
    second = write_dataset(tmp_path / "copy.jsonl", CASES)

    verdict = assess(report, second)

    assert verdict["status"] == "fresh"
    assert verdict["recorded_path"].endswith("v1.jsonl")


def test_case_hash_ignores_key_order():
    assert case_definition_hash(CASES[0]) == case_definition_hash(
        dict(reversed(list(CASES[0].items())))
    )


def test_rows_from_two_datasets_are_flagged_instead_of_compared(tmp_path):
    one = write_dataset(tmp_path / "one.jsonl", CASES)
    two = write_dataset(tmp_path / "two.jsonl", [dict(CASES[0], required_facts=["别的"])])
    rows = [
        {"task_id": "CASE-1", "dataset": dataset_fingerprint(one)},
        {"task_id": "CASE-1", "dataset": dataset_fingerprint(two)},
    ]

    block, consistency = dataset_block_from_rows(rows)

    assert block is None
    assert consistency["consistent"] is False
    assert len(consistency["datasets"]) == 2


def test_compare_runs_carries_the_dataset_block(tmp_path):
    dataset = write_dataset(tmp_path / "v1.jsonl", CASES)
    fingerprint = dataset_fingerprint(dataset)
    row = {
        "task_id": "CASE-1",
        "agent": "deterministic-demo",
        "latency_ms": 1.0,
        "dataset": fingerprint,
        "scores": {
            "task_success": True,
            "state_match": True,
            "tool_selection_and_arguments_match": True,
            "required_facts_present": True,
            "forbidden_claims_absent": True,
        },
    }
    run = tmp_path / "run.jsonl"
    run.write_text(json.dumps(row), encoding="utf-8")

    report = compare_runs(run, run)

    assert report["dataset"]["sha256"] == fingerprint["sha256"]
    assert report["dataset_consistency"]["consistent"] is True


def test_cli_records_freshness_when_writing(tmp_path, monkeypatch):
    dataset = write_dataset(tmp_path / "v1.jsonl", CASES)
    fingerprint = dataset_fingerprint(dataset)
    row = {
        "task_id": "CASE-1",
        "agent": "deterministic-demo",
        "latency_ms": 1.0,
        "dataset": fingerprint,
        "scores": {
            "task_success": True,
            "state_match": True,
            "tool_selection_and_arguments_match": True,
            "required_facts_present": True,
            "forbidden_claims_absent": True,
        },
    }
    run = tmp_path / "run.jsonl"
    run.write_text(json.dumps(row), encoding="utf-8")
    output = tmp_path / "regression.json"

    monkeypatch.setattr(sys, "argv", [
        "experiments", str(run), str(run), "--output", str(output), "--dataset", str(dataset),
    ])
    main()

    written = json.loads(output.read_text(encoding="utf-8"))
    assert written["freshness"]["status"] == "fresh"


def test_verify_exit_codes_mark_stale_and_unknown(tmp_path):
    dataset = write_dataset(tmp_path / "v1.jsonl", CASES)
    report_path = tmp_path / "regression.json"
    report_path.write_text(json.dumps(make_report(dataset, CASES)), encoding="utf-8")

    assert verify(report_path, str(dataset)) == 0

    write_dataset(dataset, [dict(CASES[0], turns=["换了问法"]), CASES[1]])
    assert verify(report_path, str(dataset)) == 1

    report_path.write_text(json.dumps({"cases": 2}), encoding="utf-8")
    assert verify(report_path, str(dataset)) == 2


def test_verify_reports_a_missing_report_as_unknown(tmp_path):
    assert verify(tmp_path / "nope.json", None) == 2


def test_verify_names_a_jsonl_run_record_instead_of_file_corruption(tmp_path, capsys):
    # A harness run record is one JSON object per line. json.loads says "Extra data:
    # line 2 column 1" for it, which reads like corruption rather than "wrong file type".
    run = tmp_path / "demo_run.jsonl"
    run.write_text(
        "\n".join(json.dumps({"case_id": f"C{i}", "task_success": True}) for i in (1, 2)),
        encoding="utf-8",
    )

    assert verify(run, None) == 2
    stderr = capsys.readouterr().err
    assert "one JSON object per line" in stderr
    assert "harness run record" in stderr


def test_verify_rejects_a_json_array_as_unknown(tmp_path, capsys):
    array = tmp_path / "list.json"
    array.write_text(json.dumps([{"case_id": "C1"}]), encoding="utf-8")

    assert verify(array, None) == 2
    assert "expected a JSON object" in capsys.readouterr().err


@pytest.mark.parametrize("case_count", [1, 2])
def test_fingerprint_case_count_matches_file(tmp_path, case_count):
    dataset = write_dataset(tmp_path / "v1.jsonl", CASES[:case_count])

    assert dataset_fingerprint(dataset)["cases"] == case_count
