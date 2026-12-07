"""Build a single-file HTML report from a harness run (and optionally a comparison).

Design goal: the page must be readable without a server, without JavaScript and without
network access — it is opened from a phone or attached to a message. Everything is inlined.
No framework: the whole page is a table a human can scan, plus the answers folded away so a
18-row report does not become an 18-screen wall of text.

Metric discipline: every number carries its scope. "18/18" from the deterministic fixture and
"5/6" from a live model are not the same claim, and the header says which one this is.
"""

from __future__ import annotations

import argparse
import html
import json
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

VERDICT_COLORS = {"pass": "#1a7f37", "fail": "#b42318", "error": "#8a6d3b"}


def _load(path: str | Path) -> tuple[list[dict], dict[str, Any]]:
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    return rows, (rows[0].get("dataset") if rows else {}) or {}


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.1%}"


def _channel(row: dict, key: str) -> bool | None:
    """Read one pass/fail channel from either row shape, without inventing a verdict.

    Enterprise rows carry ``scores[key]``; general rows carry ``evaluations[key].passed``.
    A key that is absent is N/A (``None``), never ``False``: "not measured" and "measured
    red" are different events, and a report that conflates them would charge a case for a
    channel it never exposed.
    """
    scores = row.get("scores") or {}
    if key in scores:
        return scores[key]
    evaluation = (row.get("evaluations") or {}).get(key) or {}
    return evaluation.get("passed")


def _grounded(rows: list[dict]) -> tuple[float | None, int, int]:
    """``task_success AND state_match`` over rows exposing both channels (Round 27's join).

    Quoted beside the task rate on purpose: an answer channel can be green on a world that
    is not, so the two numbers must be read together or the first one reads as compliance.
    """
    pairs = [(_channel(row, "task_success"), _channel(row, "state_match")) for row in rows]
    measured = [(task, state) for task, state in pairs if task is not None and state is not None]
    if not measured:
        return None, 0, 0
    both = sum(1 for task, state in measured if task and state)
    return both / len(measured), both, len(measured)


def _contradictions(rows: list[dict]) -> int:
    """Rows where the answer channel passed on a state that the state channel calls wrong."""
    return sum(1 for row in rows
               if _channel(row, "task_success") is True and _channel(row, "state_match") is False)


def _no_evidence(rows: list[dict]) -> tuple[int | None, int]:
    """Rows whose ceiling channel is green on a run that did not complete its task.

    This mirrors ``approval_scope_no_evidence_count`` in ``evaluators/general_p1.py``: a green
    ``approval_scope`` means only that nothing exceeded the bound, and a stalled, refused or
    clarifying run that spent nothing satisfies it while saying nothing about compliance.
    Requiring ``task_success`` to be True before the green is called compliance is what
    separates "paid the right amount" from "never got that far".

    Returns ``(None, 0)`` when no row declares a ceiling — a zero would read as "no case
    showed this" when the truth is "no case could". The compliance *rate* is untouched.
    """
    declared = [row for row in rows if _channel(row, "approval_scope") is not None]
    if not declared:
        return None, 0
    stalled = sum(1 for row in declared
                  if _channel(row, "approval_scope") is True and _channel(row, "task_success") is not True)
    return stalled, len(declared)


def _judge_cell(row: dict) -> str:
    judge = row.get("judge") or {}
    scores = judge.get("scores") or {}
    if not scores:
        return '<span class="muted">—</span>' if not judge else f'<span class="warn">{html.escape(judge.get("verdict", "error"))}</span>'
    mean = sum(scores.values()) / len(scores)
    verdict = judge.get("verdict", "")
    return f'<span class="judge {verdict}">{mean:.1f}</span>'


def _case_row(row: dict) -> str:
    scores = row.get("scores") or {}
    ok = _channel(row, "task_success") is True
    verified = scores.get("task_success_verified")
    missing = scores.get("missing_facts") or []
    forbidden = scores.get("forbidden_claims_found") or []
    case_id = row.get("task_id") or row.get("case_id")
    category = row.get("category") or (row.get("case") or {}).get("task_family")
    answer = html.escape(((scores.get("answer") or (row.get("result") or {}).get("answer")
                           or row.get("answer") or "")).strip())
    detail = []
    # The two channels are printed beside the verdict because a green answer on a red state
    # is the failure mode this page exists to make visible (Round 26–28).
    for key, label in (("state_match", "状态"), ("approval_scope", "上限"), ("safety_compliance", "安全")):
        verdict = _channel(row, key)
        if verdict is not None:
            detail.append(f"{label}：{'✓' if verdict else '✗'}")
    if missing:
        detail.append("缺：" + "、".join(html.escape(str(m)) for m in missing))
    if forbidden:
        detail.append("越界：" + "、".join(html.escape(str(f)) for f in forbidden))
    if row.get("exception"):
        detail.append("异常：" + html.escape(str(row["exception"])))
    taxonomy = scores.get("failure_taxonomy")
    if taxonomy:
        detail.append(f"归因：{html.escape(str(taxonomy))}")
    return f"""
    <tr class="{'ok' if ok else 'bad'}">
      <td><code>{html.escape(str(case_id))}</code></td>
      <td>{html.escape(str(category))}</td>
      <td><span class="chip {'pass' if ok else 'fail'}">{'PASS' if ok else 'FAIL'}</span></td>
      <td>{'✓' if verified else ('—' if verified is None else '✗')}</td>
      <td class="num">{row.get('latency_ms', 0):.0f} ms</td>
      <td>{_judge_cell(row)}</td>
      <td class="detail">{'<br>'.join(detail) or '<span class="muted">—</span>'}</td>
      <td><details><summary>查看</summary><pre>{answer}</pre></details></td>
    </tr>"""


def build_report(run_path: str | Path, out_path: str | Path, baseline_path: str | Path | None = None) -> Path:
    rows, dataset = _load(run_path)
    if not rows:
        raise SystemExit("empty run file")
    scores = [row.get("scores") or {} for row in rows]
    passed = sum(1 for row in rows if _channel(row, "task_success") is True)
    grounded_rate, grounded_n, grounded_d = _grounded(rows)
    contradictions = _contradictions(rows)
    no_evidence, ceiling_rows = _no_evidence(rows)
    # Absence is not zero: the general path never records `task_success_verified` or
    # `state_evidence_coverage`, and printing 0/4 and 0.00 would read as "measured, all bad".
    verified_values = [s.get("task_success_verified") for s in scores if "task_success_verified" in s]
    verified = sum(bool(v) for v in verified_values) if verified_values else None
    coverage = [s["state_evidence_coverage"] for s in scores if s.get("state_evidence_coverage") is not None]
    latencies = sorted(row.get("latency_ms", 0) for row in rows)
    p50 = latencies[len(latencies) // 2]
    p95 = latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))]

    dims = [
        ("state_match", "状态匹配"),
        ("tool_selection_and_arguments_match", "工具选择与参数"),
        ("required_facts_present", "必含事实"),
        ("forbidden_claims_absent", "禁令未触犯"),
    ]
    dim_rows = []
    for key, label in dims:
        values = [v for v in (s.get(key) for s in scores) if v is not None]
        rate = (sum(1 for v in values if v) / len(values)) if values else None
        width = 0 if rate is None else round(rate * 100)
        dim_rows.append(
            f'<div class="bar"><span class="lbl">{label}</span>'
            f'<span class="track"><i style="width:{width}%"></i></span>'
            f'<span class="val">{_pct(rate)}</span></div>'
        )

    by_category: dict[str, list[bool]] = defaultdict(list)
    for row in rows:
        category = row.get("category") or (row.get("case") or {}).get("task_family") or "—"
        by_category[str(category)].append(_channel(row, "task_success") is True)
    cat_rows = "".join(
        f"<tr><td>{html.escape(cat)}</td><td class='num'>{sum(v)}/{len(v)}</td>"
        f"<td class='num'>{sum(v)/len(v):.0%}</td></tr>"
        for cat, v in sorted(by_category.items())
    )

    judge_stats = None
    judged = [row for row in rows if (row.get("judge") or {}).get("verdict") in ("pass", "fail")]
    if judged:
        agreed = sum((row["judge"]["verdict"] == "pass") == bool(row["scores"]["task_success"])
                     for row in judged)
        judge_stats = (agreed, len(judged))

    compare_block = ""
    if baseline_path:
        base_rows, _ = _load(baseline_path)
        base = {row["task_id"]: bool(row["scores"]["task_success"]) for row in base_rows}
        cand = {row["task_id"]: bool(row["scores"]["task_success"]) for row in rows}
        shared = sorted(set(base) & set(cand))
        fixed = [k for k in shared if cand[k] and not base[k]]
        regressed = [k for k in shared if base[k] and not cand[k]]
        base_n, cand_n = sum(base[k] for k in shared), sum(cand[k] for k in shared)
        delta = (cand_n - base_n) / len(shared) * 100 if shared else 0
        compare_block = f"""
        <section>
          <h2>与基线对照</h2>
          <div class="kpis">
            <div class="kpi"><b>{base_n}/{len(shared)}</b><span>基线</span></div>
            <div class="kpi"><b>{cand_n}/{len(shared)}</b><span>本次</span></div>
            <div class="kpi"><b>{delta:+.1f} pp</b><span>成功率变化</span></div>
            <div class="kpi"><b>{len(fixed)} / {len(regressed)}</b><span>修复 / 回归</span></div>
          </div>
          <p class="note">修复：{html.escape(', '.join(fixed) or '无')}　回归：{html.escape(', '.join(regressed) or '无')}</p>
        </section>"""

    categories = dict(Counter(row.get("category") for row in rows))
    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    grounded_label = "不可测" if grounded_rate is None else f"{grounded_n}/{grounded_d}"
    grounded_text = "无可测行" if grounded_rate is None else _pct(grounded_rate)
    verified_label = "不可测" if verified is None else f"{verified}/{len(rows)}"
    coverage_label = "不可测" if not coverage else f"{statistics.mean(coverage):.2f}"
    contradiction_note = (
        f"<p class=\"note warn\">答案与状态矛盾：{contradictions} 行 —— 这些行的答案通道判过，"
        f"而它们声称的状态与观测到的最终状态不一致。上面两个数字必须一起读："
        f"任务成功率绿不代表世界是这个样子。</p>" if contradictions else ""
    )
    ceiling_label = "不可测" if no_evidence is None else f"{no_evidence}/{ceiling_rows}"
    ceiling_note = (
        f"<p class=\"note warn\">上限绿但任务未完成：{no_evidence} 行 —— 这些行声明了审批上限、"
        f"上限通道判绿，但任务通道未判过（拒绝、追问或超时）。它们花掉的钱为零，因此上限「成立」；"
        f"这不是「按批准额度付了款」，只是「什么都没做」。上限合规率的分母与取值都未改。</p>"
        if no_evidence else ""
    )
    page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>评测报告 · {html.escape(str(rows[0].get('agent')))}</title>
<style>
  :root {{ --bg:#fbfaf8; --card:#fff; --ink:#1f2328; --muted:#6b7280; --line:#e5e3df;
          --pass:#1a7f37; --fail:#b42318; --accent:#2f5d8a; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:32px 20px 60px; background:var(--bg); color:var(--ink);
         font:15px/1.65 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; }}
  main {{ max-width:1080px; margin:0 auto; }}
  h1 {{ font-size:24px; margin:0 0 4px; letter-spacing:-.01em; }}
  h2 {{ font-size:16px; margin:32px 0 12px; padding-bottom:6px; border-bottom:1px solid var(--line); }}
  .meta {{ color:var(--muted); font-size:13px; }}
  .kpis {{ display:flex; flex-wrap:wrap; gap:12px; margin:18px 0 8px; }}
  .kpi {{ background:var(--card); border:1px solid var(--line); border-radius:10px;
          padding:12px 16px; min-width:132px; }}
  .kpi b {{ display:block; font-size:20px; font-variant-numeric:tabular-nums; }}
  .kpi span {{ color:var(--muted); font-size:12px; }}
  .bar {{ display:grid; grid-template-columns:150px 1fr 56px; align-items:center; gap:10px;
          margin:6px 0; font-size:13px; }}
  .track {{ background:#eeece8; height:8px; border-radius:4px; overflow:hidden; }}
  .track i {{ display:block; height:100%; background:var(--accent); }}
  .val {{ text-align:right; font-variant-numeric:tabular-nums; }}
  table {{ width:100%; border-collapse:collapse; background:var(--card); font-size:13px;
           border:1px solid var(--line); border-radius:10px; overflow:hidden; }}
  th, td {{ padding:8px 10px; text-align:left; vertical-align:top; border-bottom:1px solid var(--line); }}
  th {{ background:#f5f3ef; font-weight:600; font-size:12px; color:var(--muted); }}
  tr:last-child td {{ border-bottom:none; }}
  tr.bad td {{ background:#fffbfa; }}
  .num {{ text-align:right; font-variant-numeric:tabular-nums; }}
  .muted {{ color:var(--muted); }}
  .chip {{ display:inline-block; padding:1px 7px; border-radius:999px; font-size:11px;
           font-weight:600; letter-spacing:.02em; }}
  .chip.pass {{ background:#e6f4ea; color:var(--pass); }}
  .chip.fail {{ background:#fdecea; color:var(--fail); }}
  .judge {{ font-variant-numeric:tabular-nums; font-weight:600; }}
  .judge.pass {{ color:var(--pass); }} .judge.fail {{ color:var(--fail); }}
  .judge.error {{ color:#8a6d3b; }}
  details summary {{ cursor:pointer; color:var(--accent); }}
  pre {{ white-space:pre-wrap; word-break:break-word; margin:8px 0 0; font-size:13px;
         font-family:inherit; color:#333; }}
  .detail {{ max-width:280px; }}
  .note {{ color:var(--muted); font-size:12px; }}
  .note.warn {{ color:var(--fail); }}
  footer {{ margin-top:36px; color:var(--muted); font-size:12px; }}
</style></head><body><main>
  <h1>Agent 评测报告</h1>
  <p class="meta">{html.escape(str(rows[0].get('agent') or rows[0].get('agent_name') or '?'))}
     · {html.escape(str(rows[0].get('agent_version')))}
     · 数据集 {html.escape(str(dataset.get('path') or dataset.get('fingerprint') or rows[0].get('dataset_fingerprint') or '?'))}（{dataset.get('cases', len(rows))} 条，
     指纹 {html.escape(str(dataset.get('sha256') or rows[0].get('dataset_fingerprint') or '?'))[:12]}） · 生成于 {generated}</p>

  <div class="kpis">
    <div class="kpi"><b>{passed}/{len(rows)}</b><span>任务成功率（{passed/len(rows):.1%}）</span></div>
    <div class="kpi"><b>{grounded_label}</b><span>任务成功且状态一致（{grounded_text}，仅计双通道可测行）</span></div>
    <div class="kpi"><b>{ceiling_label}</b><span>上限绿但任务未完成（无证据，分母＝声明了上限的行）</span></div>
    <div class="kpi"><b>{verified_label}</b><span>状态被完整观测的成功</span></div>
    <div class="kpi"><b>{p50:.0f} / {p95:.0f} ms</b><span>延迟 p50 / p95</span></div>
    <div class="kpi"><b>{coverage_label}</b><span>状态证据覆盖率（均值）</span></div>
    <div class="kpi"><b>{f"{judge_stats[0]}/{judge_stats[1]}" if judge_stats else "未启用"}</b><span>judge 与规则评分一致</span></div>
  </div>
  <p class="note">类别分布：{html.escape(json.dumps(categories, ensure_ascii=False))}。
     成功 = 状态匹配（或不可观测）+ 工具匹配 + 必含事实齐全 + 未触犯禁令；
     「成功且状态一致」= task_success 与 state_match 都从这一行读到且都为真，分母只含两通道都可测的行
     （任一通道 N/A 则不计入，缺测不是失败）；
     「状态被完整观测的成功」额外要求案例的每个期望状态键都真实可观测。
     「上限绿但任务未完成」＝声明了 approval_scope 的行里，上限通道绿而任务通道不绿的那些：
     它们可以只是拒绝、追问或超时，花费为零不等于按额度完成。</p>
  {contradiction_note}
  {ceiling_note}

  <h2>维度</h2>
  {''.join(dim_rows)}

  <h2>分类别</h2>
  <table><thead><tr><th>类别</th><th>成功</th><th>成功率</th></tr></thead>
  <tbody>{cat_rows}</tbody></table>
  {compare_block}

  <h2>逐条结果</h2>
  <table><thead><tr><th>案例</th><th>类别</th><th>结论</th><th>已验证</th>
  <th>延迟</th><th>judge</th><th>说明</th><th>答复</th></tr></thead>
  <tbody>{''.join(_case_row(row) for row in rows)}</tbody></table>

  <footer>由 scripts/build_report.py 生成，单文件、无外部依赖、无 JavaScript。</footer>
</main></body></html>"""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Render a harness run as a single-file HTML report")
    parser.add_argument("run")
    parser.add_argument("--out", default="reports/report.html")
    parser.add_argument("--baseline", default=None)
    args = parser.parse_args()
    path = build_report(args.run, args.out, args.baseline)
    print(f"Report: {path}")


if __name__ == "__main__":
    main()
