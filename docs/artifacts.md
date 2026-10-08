# Artifacts

## Generate-then-execute

```text
ExperimentConfig
 -> Jinja2 templates -> training.py, preprocessing.py, evaluation.py, predict.py
 -> ruff format + ast.parse validation
 -> runner executes training.py in a subprocess (limits applied)
 -> outputs: model.joblib, metrics.json, predictions sample
 -> manifest.json (SHA-256 of every file)
```

See [ADR-0003](adr/0003-generate-then-execute.md).

## Package layout

```text
exp_2026_00042/
  model/model.joblib              (optional model.pkl export; skops optional)
  source/training.py  preprocessing.py  evaluation.py  predict.py
  config/config.json
  data/cleaned_schema.json
  metadata/dataset.json experiment.json model.json features.json ledger.json
  reports/eda.html evaluation.html comparison.html
  metrics.json  requirements.txt  environment.json  manifest.json  README.md
```

The `requirements.txt` inside an artifact lists the exact packages used by that experiment. It is separate from the repository's own `requirements.txt`.

## Rules

- The saved model always includes its preprocessing (sklearn `Pipeline` + `ColumnTransformer`, or generated equivalent for out-of-core).
- `predict.py` scores Parquet or CSV in chunks.
- A CI round-trip test reruns `training.py` from a package and compares metrics within the declared tier.
- Pickle/joblib load executes code; the artifact README says so.
