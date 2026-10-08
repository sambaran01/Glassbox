# Requirements

## Functional requirements

| ID | Requirement |
|---|---|
| F1 | Ingest CSV and Parquet; stream CSV to Parquet without loading it fully |
| F2 | Register datasets with `dataset_hash`, `schema_hash`, version and metadata |
| F3 | Profile dataset and columns (types, nulls, uniques, quantiles, duplicates) |
| F4 | Classify columns into roles with confidence and reasons |
| F5 | Plan analyses with a cost model (EXACT / STREAMING / SAMPLED / SKIP) |
| F6 | Run numerical, categorical, datetime, correlation, target, outlier and quality analyses |
| F7 | Detect leakage in tiers; never delete suspicious features automatically |
| F8 | Detect problem type (binary, multiclass, regression) with reasons |
| F9 | Clean data non-destructively and export a cleaned dataset |
| F10 | Apply opt-in, ledgered feature engineering; export a model-ready dataset |
| F11 | Choose split strategy (temporal, group, stratified, random) |
| F12 | Plan experiments with explained model eligibility |
| F13 | Train in memory, on samples, or out-of-core |
| F14 | Run successive halving across data fractions |
| F15 | Evaluate with problem-appropriate metrics and bootstrap CIs; test set used once |
| F16 | Compare experiments by a user-chosen primary metric |
| F17 | Generate `training.py`, `preprocessing.py`, `evaluation.py`, `predict.py`, config, metadata, reports |
| F18 | Execute the generated `training.py` as the experiment |
| F19 | Package artifacts with a manifest; verify reproducibility with tiers |
| F20 | Record every automatic decision in the Decision Ledger; allow overrides via `plan.yaml` |
| F21 | Isolate analysis failures with statuses SUCCESS, WARNING, FAILED, SKIPPED |
| F22 | Run long jobs asynchronously in subprocesses (later: queue and workers) |
| F23 | Expose a CLI (M1+) and an HTTP API and UI (M6) |

## Non-functional requirements

| ID | Requirement |
|---|---|
| N1 | Handle 1M-2M rows x ~50 columns; benchmark 100K, 500K, 1M, 2M |
| N2 | Bounded memory via `ResourceBudget`; spill to disk rather than crash |
| N3 | Reproducibility tiers T1/T2/T3, verified by `glassbox verify` |
| N4 | Explainability: no silent decisions |
| N5 | Modularity: plugins for analyzers, trainers, storage, jobs, reports |
| N6 | Portability: local-first, cloud adapters behind interfaces |
| N7 | Observability: structured logs, resource sampling, job metrics |
| N8 | Security: validated uploads, quoted SQL identifiers, escaped HTML, artifact manifests |
| N9 | Testability: unit, integration, round-trip, fault-injection, scale benchmarks |
| N10 | Zero required services for local development (SQLite, subprocess runner) |
