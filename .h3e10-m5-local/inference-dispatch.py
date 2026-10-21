import argparse, hashlib, json, os, sys
from pathlib import Path
import numpy as np, pandas as pd
from threadpoolctl import threadpool_info
import joblib
p=argparse.ArgumentParser(); p.add_argument('--package',required=True); p.add_argument('--dataset',required=True); p.add_argument('--output',required=True); a=p.parse_args()
pkg=Path(a.package).resolve(); sys.path.insert(0,str(pkg/'source'))
model=joblib.load(pkg/'model'/'model.joblib')
raw=pd.read_parquet(a.dataset)
x=raw.drop(columns=['target','row_id'])
pre=model.named_steps['preprocessor']
features=np.asarray(pre.transform(x))
score=model.predict_proba(x)[:,1]
np.save(a.output,score)
meta={'coretype_env':os.getenv('OPENBLAS_CORETYPE'),'thread_env':os.getenv('OPENBLAS_NUM_THREADS'),'threadpool':threadpool_info(),'raw_columns':list(raw.columns),'raw_dtypes':{str(k):str(v) for k,v in raw.dtypes.items()},'feature_columns':list(x.columns),'feature_dtypes':{str(k):str(v) for k,v in x.dtypes.items()},'matrix_shape':features.shape,'matrix_dtype':str(features.dtype),'matrix_sha256':hashlib.sha256(np.ascontiguousarray(features).tobytes()).hexdigest(),'score_dtype':str(score.dtype),'score_sha256':hashlib.sha256(np.ascontiguousarray(score).tobytes()).hexdigest(),'model_coef_dtype':str(model.named_steps['estimator'].coef_.dtype),'model_coef_sha256':hashlib.sha256(np.ascontiguousarray(model.named_steps['estimator'].coef_).tobytes()).hexdigest(),'score_sample':score[:10].tolist()}
Path(a.output+'.json').write_text(json.dumps(meta,indent=2),encoding='utf-8')
print(json.dumps(meta,indent=2))

