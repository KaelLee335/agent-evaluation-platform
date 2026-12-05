import pytest
from benchmark.general import load_general_jsonl
from harness.general_demo import GeneralDemoAgent
from harness.general_runner import run_general_dataset
from evaluators.general_p1 import (METRICS, aggregate, classify_bad_case, compare_runs, pairwise_compare,
    recovery_assessment, regression_dataset, repair_classification, run_judge, task_success_rate,
    token_usage, judge_quality, BAD_CASES)

def rows():
    return run_general_dataset(GeneralDemoAgent(), load_general_jsonl('datasets/general/tool_calling_v1.jsonl'))

def test_metrics_group_and_n_a_are_honest():
    rs=rows(); metrics=aggregate(rs)
    assert len(metrics)==1 and metrics[0]['cases']==6
    m=metrics[0]['metrics']
    assert m['task_success_rate']==1.0
    assert m['token_usage'] is None and m['final_state_accuracy'] is None
    assert m['tool_execution_success_rate'] < 1.0
    assert task_success_rate([{ 'evaluations':{} }]) is None
    assert token_usage([{'result':{'token_usage':None}}]) is None

def test_bad_case_counterfactual_and_human_repair_export():
    rs=rows(); row=next(r for r in rs if r['case_id']=='weather-single')
    row['result']['tool_calls'][0]['name']='wrong'
    labels=classify_bad_case(row)
    assert 'Wrong Tool' in labels
    row['result']['tool_calls'][0]['name']='lookup'
    row['result']['tool_calls'][0]['arguments']={'query':'wrong'}
    assert 'Wrong Arguments' in classify_bad_case(row)
    fixed=repair_classification(row,['Planning Error'])
    assert fixed['classification_source']=='human'
    assert regression_dataset([fixed])[0]['bad_case_labels']==['Planning Error']
    with pytest.raises(ValueError): repair_classification(row,['made-up'])

def test_recovery_and_judge_contract_separate_evidence():
    assessed=recovery_assessment([{'name':'x','arguments':{},'status':'timeout'}, {'name':'x','arguments':{},'status':'succeeded'}], True)
    assert assessed['episodes'][0]['recovered'] is True
    assert assessed['episodes'][0]['tool_call_generated'] and assessed['episodes'][0]['tool_executed']
    assert assessed['episodes'][0]['tool_succeeded'] is False
    assert run_judge(lambda p:{'label':'pass','reason':'stub','real_model_call':False},case_id='x',task='t',answer='a')['real_model_call'] is False
    with pytest.raises(ValueError): run_judge(lambda p:{'label':'pass'},case_id='x',task='t',answer='a')

def test_judge_quality_requires_human_pairs():
    assert judge_quality([{}])['cohen_kappa'] is None
    assert judge_quality([{'human_reference':True,'judge_reference':True},{'human_reference':False,'judge_reference':False}])['cohen_kappa']==1

def test_regression_and_pairwise_refuse_mismatched_datasets():
    a=rows(); b=[dict(r) for r in a]; b[0]['dataset_fingerprint']='other'
    with pytest.raises(ValueError,match='fingerprints'): compare_runs(a,b)
    with pytest.raises(ValueError,match='fingerprints'): pairwise_compare(a,b)
    missing=[dict(r) for r in a]; missing[0]['dataset_fingerprint']=None
    with pytest.raises(ValueError,match='missing'): pairwise_compare(a,missing)
    assert pairwise_compare(a,rows())['actual_completion']['tie']==6

def test_pairwise_does_not_turn_unmeasured_completion_into_tie():
    a=rows(); b=rows(); a[0]['evaluations']['task_success']['passed']=None; b[0]['evaluations']['task_success']['passed']=None
    result=pairwise_compare(a,b)['actual_completion']
    assert result['unmeasured']==1 and result['tie']==5

def test_every_registered_metric_is_calculated_or_explicitly_na():
    result=aggregate(rows())[0]['metrics']
    assert set(result)==set(METRICS)
    assert result['average_latency_ms'] is not None
    assert result['p50_latency_ms'] is not None and result['p95_latency_ms'] is not None
    assert result['average_tool_calls'] is not None
    assert result['final_state_accuracy'] is None
    assert result['token_usage'] is None and result['cost_per_successful_task'] is None
    assert result['human_judge_agreement'] is None and result['cohen_kappa'] is None
