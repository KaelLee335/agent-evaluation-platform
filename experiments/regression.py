import json
from pathlib import Path

from experiments.freshness import dataset_block_from_rows


def read_run(path: str | Path) -> dict[str, dict]:
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    ids = [row["task_id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate task_id in run {path}")
    return {row["task_id"]: row for row in rows}


def compare_runs(baseline_path: str | Path, candidate_path: str | Path) -> dict:
    baseline, candidate = read_run(baseline_path), read_run(candidate_path)
    if baseline.keys() != candidate.keys():
        raise ValueError("runs must contain exactly the same task IDs")
    ids = sorted(baseline)
    base_pass = {key for key in ids if baseline[key]["scores"]["task_success"]}
    cand_pass = {key for key in ids if candidate[key]["scores"]["task_success"]}
    score_dimensions = (
        "state_match", "tool_selection_and_arguments_match", "required_facts_present",
        "forbidden_claims_absent",
    )
    candidate_scores = {
        name: sum(bool(candidate[key]["scores"][name]) for key in ids) / len(ids) if ids else None
        for name in score_dimensions
    }
    category_success = {}
    for key in ids:
        category = candidate[key].get("category", "unknown")
        bucket = category_success.setdefault(category, {"cases": 0, "successes": 0})
        bucket["cases"] += 1
        bucket["successes"] += int(bool(candidate[key]["scores"]["task_success"]))
    for bucket in category_success.values():
        bucket["success_rate"] = bucket["successes"] / bucket["cases"]
    replay_rows = [candidate[key] for key in ids if "replay_consistent" in candidate[key]]
    all_rows = [baseline[key] for key in ids] + [candidate[key] for key in ids]
    dataset, dataset_consistency = dataset_block_from_rows(all_rows)
    agents = {baseline[key].get("agent") for key in ids} | {candidate[key].get("agent") for key in ids}

    # Two runs of the same agent build on the same dataset are a repeat, not a regression
    # check. Calling a differing case "regressed" there asserts a code regression the
    # evidence cannot support: a live model samples differently between runs
    # (ORDINARY-RETURN-01 flipped green then red with no build change on 2026-12-05).
    # The distinction is only made when both runs actually carry identity metadata; a
    # hand-written run pair without it keeps the older, more permissive reading.
    def _identity(row: dict) -> tuple:
        return (row.get("agent"), row.get("agent_version"))

    identities = {_identity(baseline[key]) for key in ids} | {_identity(candidate[key]) for key in ids}
    dataset_consistency = dataset_consistency or {}
    dataset_identified = dataset_consistency.get("consistent") is True and len(
        dataset_consistency.get("datasets") or []
    ) == 1
    same_build_repeat = (
        len(agents) == 1
        and len(identities) == 1
        and all(part for part in next(iter(identities)))
        and dataset_identified
    )
    moved = sorted((cand_pass - base_pass) | (base_pass - cand_pass))
    kind = "repeat" if same_build_repeat else ("regression" if len(agents) == 1 else "cross_agent")
    return {
        "cases": len(ids),
        # repeat = same build, same dataset: differences are sampling variance, or a code
        # change the run does not identify. regression = same agent, different build.
        # cross_agent = two different agents, so "regressed" means "did worse than the
        # baseline", not "broke".
        "comparison_kind": kind,
        "baseline_agent": candidate and baseline[ids[0]].get("agent"),
        "candidate_agent": candidate[ids[0]].get("agent"),
        "baseline_successes": len(base_pass),
        "candidate_successes": len(cand_pass),
        "baseline_success_rate": len(base_pass) / len(ids) if ids else None,
        "candidate_success_rate": len(cand_pass) / len(ids) if ids else None,
        "delta_percentage_points": (len(cand_pass) - len(base_pass)) / len(ids) * 100 if ids else None,
        "fixed": [] if kind == "repeat" else sorted(cand_pass - base_pass),
        "regressed": [] if kind == "repeat" else sorted(base_pass - cand_pass),
        # Only meaningful for `repeat`: a case that changed verdict without a build change.
        "sampling_variance": moved if kind == "repeat" else [],
        "comparison_note": (
            "same agent version and dataset: a differing case is sampling variance or an "
            "unreported code change, so it is not reported as fixed/regressed"
            if kind == "repeat" else
            "different agent build: fixed/regressed mean the verdict changed with the build"
            if kind == "regression" else
            "different agents: regressed means the baseline passed and the candidate did not"
        ),
        "unchanged_failures": sorted(set(ids) - base_pass - cand_pass),
        "candidate_state_scored_cases": sum(
            bool(candidate[key]["scores"].get("state_scored", True)) for key in ids
        ),
        "candidate_verified_successes": sum(
            bool(candidate[key]["scores"].get("task_success_verified", False)) for key in ids
        ),
        "candidate_score_dimensions": candidate_scores,
        "candidate_success_by_category": category_success,
        "trace_replay_cases": len(replay_rows),
        "trace_replay_consistent": sum(bool(row["replay_consistent"]) for row in replay_rows),
        "trace_replay_consistency_rate": (
            sum(bool(row["replay_consistent"]) for row in replay_rows) / len(replay_rows)
            if replay_rows else None
        ),
        "latency_p50_ms": _percentile([candidate[key]["latency_ms"] for key in ids], 0.50),
        "latency_p95_ms": _percentile([candidate[key]["latency_ms"] for key in ids], 0.95),
        # Which case definitions produced these numbers. ``None`` means the runs predate
        # fingerprints, which is reported as unknown freshness rather than assumed fresh.
        "dataset": dataset,
        "dataset_consistency": dataset_consistency,
        "evidence_note": "Computed only from the two supplied run files; mock runs are not real Agent measurements.",
    }


def _percentile(values: list[float], q: float):
    if not values:
        return None
    values.sort()
    return values[min(len(values) - 1, int((len(values) - 1) * q))]
