import argparse
import json
import os
from collections import Counter

from benchmark.loader import load_jsonl
from harness.demo_agent import DeterministicDemoAgent
from harness.runner import run_dataset
from app.storage.sqlite_store import RunStore
from experiments.freshness import dataset_fingerprint


def main():
    parser = argparse.ArgumentParser(description="Run the local Agent evaluation harness")
    parser.add_argument("--dataset", default="datasets/enterprise/v1.jsonl")
    parser.add_argument("--output", default="reports/demo_run.jsonl")
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--db", default="reports/evaluations.sqlite")
    parser.add_argument(
        "--permit-write",
        action="store_true",
        help="Send write-like cases as dry_run:true instead of blocking them. "
             "Only meaningful with SUPPORT_AGENT_USE_REAL_API=1.",
    )
    parser.add_argument(
        "--label",
        default="",
        help="Attribution tag recorded in agent_version, e.g. the service build (build-8e33164). "
             "Two runs are only comparable as a build change when their labels differ.",
    )
    parser.add_argument(
        "--judge",
        action="store_true",
        help="Add an opt-in LLM judge score to each trace. It never changes task_success; "
             "it is stored under `judge` and reported as agreement with the deterministic scorer.",
    )
    parser.add_argument(
        "--judge-model",
        default=os.getenv("JUDGE_MODEL", "deepseek-ai/DeepSeek-V3.2"),
        help="SiliconFlow model id used as the judge (only with --judge).",
    )
    args = parser.parse_args()
    cases = load_jsonl(args.dataset)
    if os.getenv("SUPPORT_AGENT_USE_REAL_API") == "1":
        from harness.support_agent_api import SupportAgentAPIAdapter
        agent = SupportAgentAPIAdapter(permit_write_like=args.permit_write)
        if args.label:
            # The trace is what a later comparison reads; without a build tag, two runs of
            # different service builds are indistinguishable from two samples of one.
            agent.version = f"{agent.version}+{args.label}"
        mode = f"live V2 HTTP agent at {agent.base_url} (model: {agent.version})"
        if args.permit_write:
            mode += " — write-like cases sent with dry_run=true"
    else:
        agent = DeterministicDemoAgent()
        mode = "deterministic fixture (answers are derived from the case expectations)"
    fingerprint = dataset_fingerprint(args.dataset)
    rows = run_dataset(agent, cases, args.output, timeout_seconds=args.timeout,
                       concurrency=args.concurrency, store=RunStore(args.db),
                       dataset=fingerprint)
    passed = sum(row["scores"]["task_success"] for row in rows)
    print(f"Agent: {agent.name} | Mode: {mode}")
    verified = sum(row["scores"].get("task_success_verified", False) for row in rows)
    unscored = sum(not row["scores"].get("state_scored", True) for row in rows)
    print(f"Cases: {len(rows)} | Task success: {passed}/{len(rows)} ({passed/len(rows):.1%})")
    print(f"Verified success (state fully observed): {verified}/{len(rows)} | "
          f"cases with no observable state: {unscored}")
    replayed = [row for row in rows if "replay_consistent" in row]
    print(f"Trace/replay scorer consistency: {sum(row['replay_consistent'] for row in replayed)}/{len(replayed)} "
          f"({sum(row['replay_consistent'] for row in replayed)/len(replayed):.1%})" if replayed else
          "Trace/replay scorer consistency: not checked (no SQLite store)")
    print(f"Categories: {dict(Counter(case.category for case in cases))}")
    coverage = [row["scores"]["state_evidence_coverage"] for row in rows]
    print(f"State evidence coverage: min {min(coverage):.2f} / mean {sum(coverage)/len(coverage):.2f}")
    if args.judge:
        # Judging happens after scoring, on the finished trace, so the judge cannot see or
        # influence the deterministic verdict. The rewritten file is the evidence.
        from evaluators.judge import agreement
        from harness.runner import apply_judge

        apply_judge(rows, cases, model=args.judge_model)
        with open(args.output, "w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        stats = agreement(rows)
        print(f"Judge ({args.judge_model}): agreed {stats['agreed']}/{stats['judged']} "
              f"({(stats['agreement_rate'] or 0):.1%}) | errors {stats['errors']} | "
              f"mean score on passed {stats['mean_score_on_passed']} / "
              f"on failed {stats['mean_score_on_failed']}")
    print(f"Dataset: {fingerprint['path']} sha256:{fingerprint['sha256'][:12]} "
          f"({fingerprint['cases']} cases)")
    print(f"Results: {args.output}")


if __name__ == "__main__":
    main()
