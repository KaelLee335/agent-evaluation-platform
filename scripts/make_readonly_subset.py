"""Build the read-only benchmark subset the live V2 adapter is allowed to execute.

The live adapter refuses cases whose wording implies a write (refund application,
ticket creation, cancellation). Those cases stay in the full fixture dataset; this
script derives the executable subset from it instead of keeping a hand-edited copy
that could silently drift from `v1.jsonl`.
"""
import argparse
import json
import re
from pathlib import Path

WRITE_LIKE = re.compile(r"退款|申请售后|创建工单|删除|取消订单")
CATEGORY_ORDER = ("normal", "boundary", "exception", "permission", "multi_turn")


def select(cases: list[dict], max_cases: int | None) -> list[dict]:
    allowed = [case for case in cases if not WRITE_LIKE.search(" ".join(case["turns"]))]
    if max_cases is None or max_cases >= len(allowed):
        return allowed
    # Cover every category once, then fill with the cheapest remaining cases (fewest
    # turns) so a live run costs as few model calls as possible for the widest spread.
    chosen: list[dict] = []
    for category in CATEGORY_ORDER:
        for case in allowed:
            if case["category"] == category and case not in chosen:
                chosen.append(case)
                break
        if len(chosen) == max_cases:
            return chosen
    for case in sorted((c for c in allowed if c not in chosen), key=lambda c: len(c["turns"])):
        chosen.append(case)
        if len(chosen) == max_cases:
            break
    order = {case["id"]: index for index, case in enumerate(cases)}
    return sorted(chosen, key=lambda case: order[case["id"]])


def main() -> None:
    parser = argparse.ArgumentParser(description="Derive the live-runnable read-only subset")
    parser.add_argument("--source", default="datasets/enterprise/v1.jsonl")
    parser.add_argument("--output", default="datasets/enterprise/readonly_v1.jsonl")
    parser.add_argument("--max-cases", type=int, default=6)
    args = parser.parse_args()
    raw = [json.loads(line) for line in Path(args.source).read_text(encoding="utf-8").splitlines()
           if line.strip()]
    cases = select(raw, args.max_cases)
    target = Path(args.output)
    target.write_text("".join(json.dumps(case, ensure_ascii=False) + "\n" for case in cases),
                      encoding="utf-8")
    print(f"{len(cases)}/{len(raw)} cases written to {target}")
    for case in cases:
        print(f"  {case['id']:<28} {case['category']:<11} turns={len(case['turns'])}")


if __name__ == "__main__":
    main()
