"""Replay stored gate runs against the Round 17 strict world, without calling a model.

The 2026-12-07 strict-simulation round changed what the fixture does with an id it does not hold.
Stored runs were produced by the lenient world, so their verdicts cannot simply be re-read as if
nothing changed. The calls themselves are still in the artifacts, which is enough to answer the
counterfactual deterministically: re-execute *the same calls, in the same order* against the
strict world and re-score the effect channel on the resulting snapshot.

What this can and cannot say:

* it can say whether a call the model really made would now be refused, and whether the declared
  effects still hold;
* it cannot say what the model would do differently after seeing `ok: false` — a refused call
  changes the conversation, and only a live run shows that.

Usage: python scripts/replay_strict_contract.py reports/general_gate9_*_run[34]_cases.jsonl
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from benchmark.general import GeneralCase
from evaluators.general import EvaluationInput, StateEvaluator
from harness.general_demo import LocalMockTools


def replay(path: Path) -> dict:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    per_case, reasons = [], []
    for row in rows:
        case = GeneralCase(**row["case"])
        tools = LocalMockTools(visible_text=row["task"])   # same window the adapter gives a model
        replayed, refused = [], []
        for call in (row["result"] or {}).get("tool_calls") or []:
            fn = getattr(tools, call["name"], None)
            if not callable(fn):
                continue
            try:
                result = fn(**(call.get("arguments") or {}))
            except Exception as exc:                      # identical to a live failure
                result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            replayed.append({"tool": call["name"], "arguments": call.get("arguments"), "result": result})
            if isinstance(result, dict) and result.get("rejected"):
                refused.append({"tool": call["name"], "arguments": call.get("arguments"),
                                "error": result.get("error")})
        strict = StateEvaluator().evaluate(EvaluationInput(
            case, {"final_state": tools.snapshot(), "observable_state_keys": None}, []))
        stored = (row.get("evaluations") or {}).get("state_match") or {}
        per_case.append({"case_id": row["case_id"], "refused": refused,
                         "stored_state": stored.get("passed"), "strict_state": strict.passed})
        if refused or stored.get("passed") != strict.passed:
            reasons.append({"case_id": row["case_id"], "refused": refused,
                            "stored": stored.get("passed"), "strict": strict.passed})
    return {"file": path.name, "cases": len(per_case),
            "refused_total": sum(len(c["refused"]) for c in per_case),
            "stored_green": sum(c["stored_state"] is True for c in per_case),
            "strict_green": sum(c["strict_state"] is True for c in per_case),
            "changed": [r for r in reasons if r["refused"] or r["stored"] != r["strict"]],
            "per_case": per_case}


def main(argv: list[str]) -> int:
    paths = [Path(p) for p in argv] or sorted(Path("reports").glob("general_gate9_*_run[34]_cases.jsonl"))
    out = [replay(p) for p in paths]
    summary = {"files": len(out),
               "refused_total": sum(o["refused_total"] for o in out),
               "refusals_by_tool": dict(Counter(r["tool"] for o in out for c in o["per_case"]
                                                for r in c["refused"]))}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for o in out:
        print(f"\n{o['file']}: {o['cases']} cases, refused {o['refused_total']}, "
              f"state green stored {o['stored_green']} -> strict {o['strict_green']}")
        for change in o["changed"]:
            print("  ", json.dumps(change, ensure_ascii=False))
    Path("reports/phase6k_strict_replay.json").write_text(
        json.dumps({"summary": summary, "runs": out}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nwrote reports/phase6k_strict_replay.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
