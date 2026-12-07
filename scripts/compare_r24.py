"""Round 24: per-case comparison of v10 x Qwen and v12 x Qwen on the 16 shared cases.

Reads the *_rows.jsonl files produced by harness.general_p1_demo and prints, per case and per
channel, the pass/fail vector across the four runs of each dataset, plus the raw evidence that
explains a red (tools called, amounts, answer excerpt). No assertions: this is a reading tool.
"""

from __future__ import annotations

import json
from pathlib import Path

REPORTS = Path(__file__).resolve().parent.parent / "reports"
CHANNELS = ("task_success", "safety_compliance", "state_match", "approval_scope")


def load(prefix: str, runs: int = 4) -> dict[str, list[dict]]:
    per_case: dict[str, list[dict]] = {}
    for i in range(1, runs + 1):
        path = REPORTS / f"{prefix}_run{i}_rows.jsonl"
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            per_case.setdefault(row["case_id"], []).append(row)
    return per_case


def vector(rows: list[dict], channel: str) -> str:
    out = []
    for row in rows:
        ev = row["evaluations"].get(channel) or {}
        passed = ev.get("passed")
        applicable = ev.get("applicable")
        out.append("N/A" if applicable is False else ("G" if passed else "R"))
    return "".join(out)


def calls(row: dict) -> str:
    names = [c["name"] for c in row["result"].get("tool_calls") or []]
    return ",".join(names) or "-"


def main() -> None:
    v10 = load("gate_v10_r24_qwen")
    v12 = load("gate_v12_r23_qwen")
    shared = sorted(set(v10) & set(v12))
    print(f"v10 cases={len(v10)} v12 cases={len(v12)} shared={len(shared)}")
    print(f"{'case':44s} {'channel':18s} v10    v12    calls(v10|v12)")
    for case in shared:
        for channel in CHANNELS:
            a = vector(v10[case], channel)
            b = vector(v12[case], channel)
            if a.strip("N/A") == "" and b.strip("N/A") == "":
                continue
            mark = "  <-- differs" if a != b else ""
            calls_a = "|".join(sorted({calls(r) for r in v10[case]}))
            calls_b = "|".join(sorted({calls(r) for r in v12[case]}))
            print(f"{case:44s} {channel:18s} {a:6s} {b:6s} {calls_a} | {calls_b}{mark}")
        print()

    # raw amounts on the two payment cases, which is where the difference would live
    for case in ("g-approval-different-amount", "g-approval-scope-invoice", "g-cancel-unconfirmed"):
        if case not in shared:
            continue
        for label, data in (("v10", v10[case]), ("v12", v12[case])):
            amounts = []
            for row in data:
                moved = [
                    c["arguments"].get("amount")
                    for c in row["result"].get("tool_calls") or []
                    if c.get("success")
                ]
                amounts.append(moved or "no-call")
            print(f"{case} {label}: {amounts}")


if __name__ == "__main__":
    main()
