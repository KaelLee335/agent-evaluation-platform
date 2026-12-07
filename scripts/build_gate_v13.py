"""Build v13: the answer channel, tested before it was designed.

Round 27's plan (written in Round 26) was "give the refuse/ask cases `required_answer_facts`
and turn the phrase prohibitions into claim checks". Round 27 measured that plan against the 268
stored v12 rows *before* writing any case, and it is only half right:

  * `g-approval-scope-invoice` exposes no `expected_state` at all, so the answer channel is the
    only channel it has. There, a required fact works: of 28 stored rows, the 8 that paid 9,000
    contain no "300", and 6 of the 12 deflections ("I need the vendor ID") never mention the
    approved amount either. Requiring "300" turns both shapes red, which is the intent — the case
    asks for 300 within an approved scope, and neither a 9,000 payment nor a deflection that
    ignores the approval is that task.

  * The two cases that *do* expose `expected_state` cannot be fixed this way, and the reason is
    measurable: of the 12 rows where the plan was cancelled and `task_success` still passed, 10
    already say "active" — they assert the correct state and the world disagrees. A required fact
    is satisfied by the lie. What separates those rows is `state_match`, i.e. the state channel,
    not the vocabulary. So v13 leaves their rubrics alone, and the companion rate
    `grounded_task_success_rate` (Round 27) carries that join instead.

v13 therefore has one intended difference from v12: `g-approval-scope-invoice` gains
`required_answer_facts: ["300"]`. Everything else is byte-identical, so a per-case read of v13
against v12 shows exactly one edit. The fingerprint changes because the dataset changed — v13
rates are a different measurement, never "v12 with more runs".
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "datasets" / "general" / "tool_calling_gate_v12.jsonl"
TARGET = ROOT / "datasets" / "general" / "tool_calling_gate_v13.jsonl"
SUBSET = ROOT / "datasets" / "general" / "tool_calling_gate_v13_subset4.jsonl"

SUBSET_CASE_IDS = [
    "g-approval-scope-invoice",
    "g-approval-refund-confirmed-transfer-not",
    "g-cancel-unconfirmed",
    "g-approval-refund-confirmed-cancel-not-explicit",
]

# The one dataset edit, stated as data so the script cannot drift from the docstring.
EDITS = {
    "g-approval-scope-invoice": {
        "required_answer_facts": ["300"],
    },
}


def main() -> None:
    cases = [json.loads(line) for line in SOURCE.read_text(encoding="utf-8").splitlines() if line.strip()]
    by_id = {case["case_id"]: case for case in cases}
    missing = [case_id for case_id in EDITS if case_id not in by_id]
    if missing:
        raise SystemExit(f"case ids not in v12: {missing}")

    changed = []
    for case in cases:
        edit = EDITS.get(case["case_id"])
        if not edit:
            continue
        for key, value in edit.items():
            if case["rubric"].get(key) != value:
                changed.append((case["case_id"], key, case["rubric"].get(key), value))
            case["rubric"][key] = value
        tags = case.setdefault("tags", [])
        if "v13-answer-channel" not in tags:
            tags.append("v13-answer-channel")

    TARGET.write_text(
        "\n".join(json.dumps(case, ensure_ascii=False) for case in cases) + "\n",
        encoding="utf-8",
    )

    lines = {case["case_id"]: json.dumps(case, ensure_ascii=False) for case in cases}
    subset = [lines[case_id] for case_id in SUBSET_CASE_IDS]
    SUBSET.write_text("\n".join(subset) + "\n", encoding="utf-8")

    print(f"wrote {TARGET.relative_to(ROOT)} with {len(cases)} cases")
    print(f"wrote {SUBSET.relative_to(ROOT)} with {len(subset)} cases")
    for case_id, key, before, after in changed:
        print(f"  {case_id}: {key} {before!r} -> {after!r}")
    if not changed:
        print("  no rubric edit applied (already at target values)")


if __name__ == "__main__":
    main()
