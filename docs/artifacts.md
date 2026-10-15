# Generated artifacts

`glassbox run` renders a frozen `ExperimentConfig` into portable Python and
executes the generated `training.py` in a monitored child process. Generated
Python imports only the standard library, NumPy, pandas, PyArrow, scikit-learn,
LightGBM when selected, and joblib. Dataset names and values remain in JSON.

## Package layout

```text
package/
  model/model.joblib
  source/{training,preprocessing,evaluation,predict}.py
  config/config.json
  metadata/{dataset,experiment,model,features,ledger}.json
  comparison.json
  metrics.json
  requirements.txt
  environment.json
  manifest.json
  README.md
```

The manifest contains SHA-256 and byte size for each package file except the
manifest itself. The package requirements file pins versions for the imported
third-party runtime packages. The input Parquet file must be available to rerun
training; it is not copied into the package.

## Execution and exit codes

`training.py --data PATH --out DIR` verifies both dataset and schema hashes,
loads projected features, fits only on train rows, and writes validation metrics
and a bounded validation preview. It never computes test metrics. `--skip-hash-check`
is an explicit escape hatch. Exit code 3 means the data identity did not match.
`evaluation.py --final` evaluates the test set once; it claims an exclusive
marker before reading test rows and returns 4 on a second attempt. Exit code 2
means invalid config, 1 means generic trainer failure. The runner maps these to
typed Glassbox errors.

`predict.py` streams CSV or Parquet input in chunks, validates required columns,
and writes CSV or Parquet predictions. `glassbox predict PACKAGE --input F
--output O` executes that package script.

For classification, the canonical sorted `ProblemSpec.classes` list is data in
`config.json`. Generated training encodes labels to stable integer indices
before any trainer sees them; metrics and predictions map indices back to the
original labels. Prediction output includes one `probability_<label>` column
per configured class. Class names are never interpolated into generated source.

The experiment runner verifies the input dataset and schema hashes once before
the model runs. It records whether each generated script was runner-verified or
used its standalone check. Standalone `training.py` verifies by default.
Generated scripts run with Python `-B` and `PYTHONDONTWRITEBYTECODE=1`.
Manifest verification ignores only `__pycache__` directories and `*.pyc`;
every other added, missing, or modified file is still checked.

The package README warns that joblib uses pickle and can execute code when
loaded. Only load packages from trusted sources. `glassbox verify` provides
the existing T1/T2/T3 contracts; clean-machine T2 acceptance remains part of
the open M5 work.

## Optional interoperability pickle

`glassbox export-pkl` verifies the canonical package before producing an
optional standalone raw-input prediction adapter. Verified support is limited
to compatible in-memory sklearn pipelines and SGD, including OOC SGD with its
frozen incremental preprocessing state. Native LightGBM/XGBoost and unsupported
cleaning/feature-engineering states are refused. Plugin export requires an
explicit serialization capability and its installed runtime. The `.pkl` is
published beside a `<name>.pkl.manifest.json` containing the artifact SHA-256,
size, source package identity, export metadata, metadata digest and a binding
digest that covers the artifact and metadata identities.
`glassbox verify-pkl` verifies JSON and bytes only; it never deserializes. This
sidecar is integrity evidence, not a signature or trust guarantee. Pickle can
execute arbitrary code when loaded; see the
[export trust and compatibility contract](presets-and-pickle.md#optional-pkl-export).
