# Glossary

| Term | Meaning |
|---|---|
| Artifact | Packaged output of an experiment: model, generated code, config, metadata, reports, manifest |
| BatchSource | Interface yielding model-ready batches from Parquet shards in fixed order |
| Cost model | Analyzer and trainer memory/time estimates the planner uses to choose a mode |
| Dataset hash | Hash of a dataset's logical content, independent of filename or Parquet writer |
| Decision Ledger | Log of every automatic decision with reasons, evidence, confidence and alternatives |
| EXACT / STREAMING / SAMPLED | Classes of operation by data access pattern |
| Generate-then-execute | The platform generates `training.py` and runs that file as the experiment |
| IN_MEMORY / SAMPLED / OUT_OF_CORE | Training modes |
| Leakage | Information in features that would not be available at prediction time |
| Manifest | `manifest.json` with SHA-256 of every artifact file |
| Model-ready dataset | Engineered and encoded features ready for training |
| plan.yaml | Editable plan: column roles, exclusions, split, models, limits |
| ResourceBudget | Memory, threads and time limits passed to every component |
| Successive halving | Train many models on small data, promote the best to larger fractions |
| Tier (T1/T2/T3) | Level of reproducibility guarantee |
