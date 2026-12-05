"""Offline P1 diagnostics demo over the versioned general fixture."""
import argparse, json
from pathlib import Path
from benchmark.general import load_general_jsonl
from evaluators.general_p1 import aggregate, classify_bad_case, pairwise_compare, regression_dataset
from harness.general_demo import GeneralDemoAgent
from harness.general_runner import run_general_dataset

def main(argv=None):
 p=argparse.ArgumentParser(); p.add_argument('--output',default='reports/general_p1_demo.json'); a=p.parse_args(argv)
 cases=load_general_jsonl('datasets/general/tool_calling_v1.jsonl')
 rows=run_general_dataset(GeneralDemoAgent(),cases)
 # A counterfactual malformed result ensures diagnostics show a concrete bad-case export.
 probe=dict(rows[0]); probe['result']=dict(rows[0]['result']); probe['result']['tool_calls']=[dict(x) for x in rows[0]['result']['tool_calls']]
 if probe['result']['tool_calls']: probe['result']['tool_calls'][0]['name']='counterfactual_wrong_tool'
 bad=classify_bad_case(probe); probe['bad_case_labels']=bad
 result={'run_id':rows[0]['run_id'],'dataset_fingerprint':rows[0]['dataset_fingerprint'],'metric_groups':aggregate(rows),'counterfactual_bad_case':bad,'regression_dataset':regression_dataset([probe]),'pairwise_repeat':pairwise_compare(rows,run_general_dataset(GeneralDemoAgent(),cases)),'real_model_call':False}
 Path(a.output).parent.mkdir(parents=True,exist_ok=True); Path(a.output).write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
 print(json.dumps({'cases':len(rows),'metric_groups':len(result['metric_groups']),'counterfactual_bad_case':bad,'pairwise_cases':len(cases),'output':a.output,'real_model_call':False},ensure_ascii=False)); return 0
if __name__=='__main__': raise SystemExit(main())
