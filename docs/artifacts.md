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

The package README warns that joblib uses pickle and can execute code when
loaded. Only load packages from trusted sources. Cross-machine reproducibility
tier verification is deferred to M5.
