"""Evidence freshness: does a comparison report still describe the current cases?

Two incidents on 2026-12-04 motivated this module:

* a mock demo run overwrote the live-service comparison (fixed by a write guard that
  refuses to overwrite *another agent's* report);
* `reports/regression.json` kept saying `MULTI-INTENT-01` was the outstanding failure
  for an hour after that case was resolved, because the write guard only compares the
  agent pair — a *same-agent* stale report passes it. That one was caught by eyeballing
  a file timestamp, not by the program.

So freshness is recorded, not inferred. Every run row carries the fingerprint of the
dataset it was produced from; a comparison aggregates those and re-checks them against
the dataset on disk. The verdict distinguishes three states, because collapsing them
would recreate the original problem:

* ``fresh``   — recorded hashes match the file on disk;
* ``stale``   — case definitions changed (added / removed / edited), so the numbers
  describe cases that no longer exist;
* ``unknown`` — the report predates fingerprints, or the dataset cannot be read. Unknown
  is never reported as fresh.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

# Fields that decide whether a case passes. A reordering of JSON keys, a reformatted
# file, or an added comment must not look like a case change; a changed expectation must.
CASE_FIELDS = (
    "id",
    "category",
    "turns",
    "expected_tools",
    "expected_state",
    "required_facts",
    "forbidden_claims",
    "tags",
)


def _canonical(payload: Any) -> bytes:
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def case_definition_hash(case: dict[str, Any]) -> str:
    definition = {field: case[field] for field in CASE_FIELDS if field in case}
    return hashlib.sha256(_canonical(definition)).hexdigest()


def dataset_fingerprint(path: str | Path) -> dict[str, Any]:
    """Fingerprint a JSONL case file by exact bytes *and* by normalized case definition."""
    target = Path(path)
    raw = target.read_bytes()
    cases: list[dict[str, Any]] = []
    for line in raw.decode("utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            cases.append(json.loads(line))
    return {
        "path": str(path).replace("\\", "/"),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "cases": len(cases),
        "case_definition_hashes": {case["id"]: case_definition_hash(case) for case in cases},
    }


def dataset_block_from_rows(rows: list[dict[str, Any]]) -> tuple[dict[str, Any] | None,
                                                                 dict[str, Any] | None]:
    """Pull the dataset block recorded in run rows, reporting disagreement.

    A comparison between two different datasets is not a regression: the case sets
    differ, so "fixed"/"regressed" would be meaningless. Older rows have no block at
    all, which is reported as ``None`` rather than guessed.
    """
    blocks = [row.get("dataset") for row in rows if isinstance(row.get("dataset"), dict)]
    shas = {block.get("sha256") for block in blocks}
    if not blocks:
        return None, None
    if len(shas) > 1:
        return None, {
            "consistent": False,
            "datasets": sorted(str(sha) for sha in shas),
            "reason": "run rows were produced from more than one dataset",
        }
    first = blocks[0]
    return first, {"consistent": True, "datasets": [first.get("sha256")]}


def assess(report: dict[str, Any], dataset_path: str | Path) -> dict[str, Any]:
    """Compare a report's recorded dataset block with the dataset on disk."""
    recorded = report.get("dataset")
    if not isinstance(recorded, dict) or not recorded.get("sha256"):
        return {
            "status": "unknown",
            "reasons": ["report carries no dataset fingerprint; re-run the comparison to record one"],
            "checked_dataset": str(dataset_path).replace("\\", "/"),
        }

    try:
        current = dataset_fingerprint(dataset_path)
    except (OSError, ValueError, KeyError) as exc:
        return {
            "status": "unknown",
            "reasons": [f"cannot read dataset {dataset_path}: {type(exc).__name__}: {exc}"],
            "checked_dataset": str(dataset_path).replace("\\", "/"),
        }

    recorded_hashes: dict[str, str] = dict(recorded.get("case_definition_hashes") or {})
    current_hashes: dict[str, str] = current["case_definition_hashes"]
    added = sorted(set(current_hashes) - set(recorded_hashes))
    removed = sorted(set(recorded_hashes) - set(current_hashes))
    changed = sorted(
        case_id for case_id in set(recorded_hashes) & set(current_hashes)
        if recorded_hashes[case_id] != current_hashes[case_id]
    )
    reasons: list[str] = []
    if added:
        reasons.append(f"cases added since the report: {', '.join(added)}")
    if removed:
        reasons.append(f"cases removed since the report: {', '.join(removed)}")
    if changed:
        reasons.append(f"case definitions changed: {', '.join(changed)}")
    if recorded.get("sha256") != current["sha256"] and not reasons:
        reasons.append(
            "dataset file bytes differ but every case definition is identical "
            "(reformatting only); the numbers still describe the same cases"
        )

    if not added and not removed and not changed:
        status = "fresh"
    else:
        status = "stale"
        if recorded.get("path") and recorded["path"] != current["path"]:
            reasons.append(
                f"report was computed against {recorded['path']}, verified against {current['path']}"
            )

    return {
        "status": status,
        "reasons": reasons,
        "recorded_path": recorded.get("path"),
        "checked_dataset": current["path"],
        "recorded_cases": recorded.get("cases"),
        "current_cases": current["cases"],
        "added": added,
        "removed": removed,
        "changed": changed,
    }
