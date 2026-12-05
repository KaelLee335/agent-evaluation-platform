import argparse
import json
import sys
from pathlib import Path

from experiments.freshness import assess
from experiments.regression import compare_runs

DEFAULT_DATASET = "datasets/enterprise/v1.jsonl"


def describe_agents(report: dict) -> str:
    baseline = report.get("baseline_agent")
    candidate = report.get("candidate_agent")
    return baseline if baseline == candidate else f"{baseline} vs {candidate}"


def existing_agents(path: Path) -> str | None:
    """Agent pair recorded in an existing report, or None when it cannot be read."""
    try:
        return describe_agents(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, AttributeError):
        return None


def resolve_dataset(explicit: str | None, report: dict) -> str:
    """Dataset to judge a report against: the flag, else what the report recorded."""
    if explicit:
        return explicit
    recorded = report.get("dataset")
    if isinstance(recorded, dict) and recorded.get("path"):
        candidate = Path(recorded["path"])
        if candidate.exists():
            return str(candidate)
    return DEFAULT_DATASET


def non_report_hint(text: str) -> str:
    """Explain a JSONL run record passed where a comparison report is expected.

    ``json.loads`` reports this as "Extra data: line 2 column 1", which reads like file
    corruption. A harness run record is one JSON object per line and is perfectly valid,
    just not what ``--verify`` can check; naming the mistake saves a debugging detour.
    """
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        return ""
    try:
        for line in lines:
            json.loads(line)
    except ValueError:
        return ""
    return (
        " - this file holds one JSON object per line (a harness run record), not an "
        "experiments comparison report (a single JSON object). --verify only checks "
        "reports written by `python -m experiments`; compare two runs first with "
        "`python -m experiments <baseline.jsonl> <candidate.jsonl> --output <report.json>`."
    )


def verify(report_path: Path, dataset: str | None) -> int:
    """Re-check an existing report against the dataset currently on disk.

    Exit codes: 0 fresh, 1 stale, 2 unknown (no fingerprint, or the dataset is
    unreadable). Stale and unknown are deliberately different codes: one means
    "re-run the comparison", the other means "this report cannot be checked".
    """
    try:
        text = report_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"cannot read {report_path}: {exc}", file=sys.stderr)
        return 2
    try:
        report = json.loads(text)
    except ValueError as exc:
        print(f"cannot read {report_path}: {exc}{non_report_hint(text)}", file=sys.stderr)
        return 2
    if not isinstance(report, dict):
        print(
            f"cannot read {report_path}: expected a JSON object (a comparison report), "
            f"got {type(report).__name__}",
            file=sys.stderr,
        )
        return 2
    verdict = assess(report, resolve_dataset(dataset, report))
    print(json.dumps({"report": str(report_path), **verdict}, ensure_ascii=False, indent=2))
    return {"fresh": 0, "stale": 1}.get(verdict["status"], 2)


def main():
    parser = argparse.ArgumentParser(description="Compare two Agent evaluation JSONL runs")
    parser.add_argument("baseline", nargs="?")
    parser.add_argument("candidate", nargs="?")
    parser.add_argument("--output", default="reports/regression.json")
    parser.add_argument(
        "--dataset",
        default=None,
        help=f"Dataset the cases came from (default: what the report recorded, else {DEFAULT_DATASET})",
    )
    parser.add_argument(
        "--verify",
        metavar="REPORT",
        help="Only check whether an existing report still matches the current dataset",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite --output even when it holds a comparison between different agents",
    )
    args = parser.parse_args()

    if args.verify:
        raise SystemExit(verify(Path(args.verify), args.dataset))
    if not args.baseline or not args.candidate:
        parser.error("baseline and candidate run files are required unless --verify is used")

    report = compare_runs(args.baseline, args.candidate)
    target = Path(args.output)

    # The default output is where the live-service comparison lives. A mock demo run
    # pointed at the default silently replaced that evidence on 2026-12-04, and only
    # git could recover it. Refuse to overwrite a report that answers a different
    # question; overwriting the same agent pair is a normal regression re-run.
    if target.exists() and not args.force:
        previous = existing_agents(target)
        current = describe_agents(report)
        if previous is not None and previous != current:
            raise SystemExit(
                f"refusing to overwrite {target}: it holds a comparison of {previous!r}, "
                f"this run compares {current!r}. Pass --output to write elsewhere, "
                "or --force to overwrite deliberately."
            )

    # Freshness is recorded at write time and re-checkable later with --verify. The
    # write guard above only compares agent pairs, so a same-agent stale report passes
    # it; this block is how that second failure mode becomes machine-detectable.
    report["freshness"] = assess(report, resolve_dataset(args.dataset, report))

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
