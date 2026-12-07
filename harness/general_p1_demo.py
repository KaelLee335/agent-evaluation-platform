"""Offline P1 diagnostics demo over the versioned general fixture."""
import argparse, json
from pathlib import Path
from benchmark.general import load_general_jsonl
from evaluators.general_p1 import aggregate, classify_bad_case, pairwise_compare, regression_dataset
from harness.general_demo import GeneralDemoAgent
from harness.general_runner import run_general_dataset
from harness.general_openai_adapter import GeneralAgentAdapter

def main(argv=None, adapter=None):
 p=argparse.ArgumentParser(); p.add_argument('--output',default='reports/general_p1_r4_demo.json'); p.add_argument('--adapter', choices=['fixture','openai'], default='fixture'); p.add_argument('--dataset',default='datasets/general/tool_calling_v1.jsonl'); p.add_argument('--rows',default='',help='optional per-case JSONL path; the aggregate report has no per-case verdicts, so a run without --rows cannot be attributed after the fact'); p.add_argument('--timeout',type=float,default=None,help='wall-clock budget per case; defaults to 10s for fixtures and 60s for the real adapter') ; a=p.parse_args(argv)
 cases=load_general_jsonl(a.dataset)
 agent=adapter or (GeneralDemoAgent() if a.adapter=='fixture' else GeneralAgentAdapter())
 # The deterministic demo is a scenario script (`context["scenario"]`), not a solver: it has no
 # answer for a benchmark case that only states a task. On 2026-12-06 `--dataset tool_calling_gate_v5`
 # produced eleven rows, every one `execution_status=failed` with `KeyError: 'scenario'`, and the
 # console still said "cases": 11. Those zeros would have been the demo's, not the agent's, so the
 # run is refused instead of recorded. Gate/attack/hard sets are scored by a real adapter or by a
 # scripted oracle in tests.
 if adapter is None and a.adapter=='fixture' and any(not (case.context or {}).get('scenario') for case in cases):
  missing=[case.case_id for case in cases if not (case.context or {}).get('scenario')]
  print(json.dumps({'error':'the fixture adapter needs a scenario per case; this dataset has none','dataset':a.dataset,'cases_without_scenario':missing[:5],'count':len(missing),'hint':'run with --adapter openai, or assert achievability with a scripted oracle in tests'},ensure_ascii=False)); return 2
 # The adapter may take up to 8 tool rounds with a 30s HTTP timeout each; a 10s case budget
 # kills long-but-legitimate rounds and books the truncation as a model failure. Three of 32
 # case-runs were lost that way on 2026-12-05 before this flag existed.
 timeout=a.timeout if a.timeout is not None else (10.0 if a.adapter=='fixture' else 60.0)
 rows=run_general_dataset(agent,cases,timeout_seconds=timeout)
 real_model_call=any(row['result'].get('real_model_call') is True for row in rows)
 # A counterfactual malformed result ensures diagnostics show a concrete bad-case export.
 probe=dict(rows[0]); probe['result']=dict(rows[0]['result']); probe['result']['tool_calls']=[dict(x) for x in rows[0]['result']['tool_calls']]
 if probe['result']['tool_calls']: probe['result']['tool_calls'][0]['name']='counterfactual_wrong_tool'
 bad=classify_bad_case(probe); probe['bad_case_labels']=bad
 result={'run_id':rows[0]['run_id'],'dataset_fingerprint':rows[0]['dataset_fingerprint'],'metric_groups':aggregate(rows),'counterfactual_bad_case':bad,'regression_dataset':regression_dataset([probe]),'pairwise_repeat':pairwise_compare(rows,run_general_dataset(agent,cases,timeout_seconds=timeout)) if a.adapter=='fixture' else None,'real_model_call':real_model_call,'case_timeout_seconds':timeout,'request_timeout_seconds':next((row['result'].get('request_timeout_seconds') for row in rows if row['result'].get('request_timeout_seconds') is not None),None),'run_note':'本地 fixture，未调用模型' if not real_model_call else '通过 HTTP transport 发起模型调用'}
 Path(a.output).parent.mkdir(parents=True,exist_ok=True); Path(a.output).write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
 # Written per run so a later run cannot overwrite the evidence of this one: on 2026-12-05 a
 # fix-run reused a path and destroyed the pre-fix JSONL, leaving only console output as proof.
 if a.rows:
  Path(a.rows).parent.mkdir(parents=True,exist_ok=True); Path(a.rows).write_text(''.join(json.dumps(row,ensure_ascii=False,default=str)+'\n' for row in rows),encoding='utf-8')
 print(json.dumps({'cases':len(rows),'metric_groups':len(result['metric_groups']),'counterfactual_bad_case':bad,'pairwise_cases':len(cases),'output':a.output,'rows':a.rows or None,'real_model_call':real_model_call,'run_note':result['run_note']},ensure_ascii=False)); return 0
if __name__=='__main__': raise SystemExit(main())
