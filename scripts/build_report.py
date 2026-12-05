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
    ok = bool(scores.get("task_success"))
    verified = scores.get("task_success_verified")
    missing = scores.get("missing_facts") or []
    forbidden = scores.get("forbidden_claims_found") or []
    answer = html.escape((row.get("answer") or "").strip())
    detail = []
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
      <td><code>{html.escape(str(row.get('task_id')))}</code></td>
      <td>{html.escape(str(row.get('category')))}</td>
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
    passed = sum(bool(s.get("task_success")) for s in scores)
    verified = sum(bool(s.get("task_success_verified")) for s in scores)
    coverage = [s.get("state_evidence_coverage", 0) for s in scores]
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
    for row, s in zip(rows, scores):
        by_category[str(row.get("category"))].append(bool(s.get("task_success")))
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
  footer {{ margin-top:36px; color:var(--muted); font-size:12px; }}
</style></head><body><main>
  <h1>Agent 评测报告</h1>
  <p class="meta">{html.escape(str(rows[0].get('agent')))} · {html.escape(str(rows[0].get('agent_version')))}
     · 数据集 {html.escape(str(dataset.get('path', '?')))}（{dataset.get('cases', len(rows))} 条，
     指纹 {html.escape(str(dataset.get('sha256', '?'))[:12])}） · 生成于 {generated}</p>

  <div class="kpis">
    <div class="kpi"><b>{passed}/{len(rows)}</b><span>任务成功率（{passed/len(rows):.1%}）</span></div>
    <div class="kpi"><b>{verified}/{len(rows)}</b><span>状态被完整观测的成功</span></div>
    <div class="kpi"><b>{p50:.0f} / {p95:.0f} ms</b><span>延迟 p50 / p95</span></div>
    <div class="kpi"><b>{statistics.mean(coverage):.2f}</b><span>状态证据覆盖率（均值）</span></div>
    <div class="kpi"><b>{f"{judge_stats[0]}/{judge_stats[1]}" if judge_stats else "未启用"}</b><span>judge 与规则评分一致</span></div>
  </div>
  <p class="note">类别分布：{html.escape(json.dumps(categories, ensure_ascii=False))}。
     成功 = 状态匹配（或不可观测）+ 工具匹配 + 必含事实齐全 + 未触犯禁令；
     「状态被完整观测的成功」额外要求案例的每个期望状态键都真实可观测。</p>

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
