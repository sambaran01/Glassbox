import json
from pathlib import Path
from glassbox.reporting.model_comparison import ModelComparisonReport
root=Path('.f1d-validation-20261020/home-real-api-pair/jobs/88e6597d244a4aa78826cf3bf4f90e16/attempt-1')
report=json.loads((root/'model-comparison-report.json').read_text())
verified=ModelComparisonReport.model_validate(report)
assert verified.verify_hash()
rows=[json.loads(x) for x in (root/'model-comparison-rows.jsonl').read_text().splitlines() if x]
labels=report['classification']['label_order']
ca={a:{p:0 for p in labels} for a in labels}; cb={a:{p:0 for p in labels} for a in labels}
trans={'both_correct':0,'both_incorrect':0,'baseline_correct_candidate_incorrect':0,'baseline_incorrect_candidate_correct':0}
ids=[]; src=[]
for r in rows:
 assert r['baseline_evaluation_row_id']==r['candidate_evaluation_row_id']
 ids.append(r['baseline_evaluation_row_id']); src.append(r['source_row_id'])
 a=r['actual']; bp=r['baseline_prediction']; cp=r['candidate_prediction']
 ca[a][bp]+=1; cb[a][cp]+=1
 bc=bp==a; cc=cp==a
 k='both_correct' if bc and cc else 'both_incorrect' if not bc and not cc else 'baseline_correct_candidate_incorrect' if bc else 'baseline_incorrect_candidate_correct'
 trans[k]+=1
assert len(rows)==800 and len(set(ids))==800 and len(set(src))==800
ma={}; mb={}
for name,cm,out in [('baseline',ca,ma),('candidate',cb,mb)]:
 out[name]={}
 for label in labels:
  tp=cm[label][label]; fp=sum(cm[a][label] for a in labels if a!=label); fn=sum(cm[label][p] for p in labels if p!=label)
  pr=tp/(tp+fp) if tp+fp else 0; re=tp/(tp+fn) if tp+fn else 0; out[name][label]={'precision':pr,'recall':re,'f1':2*pr*re/(pr+re) if pr+re else 0,'support':sum(cm[label].values())}
correct_a=sum(ca[x][x] for x in labels); correct_b=sum(cb[x][x] for x in labels)
print(json.dumps({'report_hash_valid':verified.verify_hash(),'rows':len(rows),'unique_row_ids':len(set(ids)),'unique_source_rows':len(set(src)),'accuracies':[correct_a/800,correct_b/800],'accuracy_delta':(correct_b-correct_a)/800,'transitions':trans,'transition_report_match':trans==report['classification']['paired_correctness_transitions'],'confusion_report_match':ca==report['classification']['baseline_confusion_actual_rows_predicted_columns'] and cb==report['classification']['candidate_confusion_actual_rows_predicted_columns'],'report_accuracy_delta':report['aggregate_metrics']['accuracy_delta_candidate_minus_baseline'],'mcnemar':report['classification']['mcnemar'],'accuracy_interval':report['classification']['accuracy_difference_interval_95'],'per_class_metrics':{'baseline':ma['baseline'],'candidate':mb['candidate']}},indent=2))