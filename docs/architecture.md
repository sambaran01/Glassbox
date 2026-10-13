# Architecture

## Three layers

```text
LAYER 3  EXPERIENCE (built last)
  React UI | FastAPI | Docker Compose | AWS + Terraform
------------------------------------------------------------
LAYER 2  ORCHESTRATION
  JobQueue (SQLite -> Redis/SQS) | Subprocess runner
  MetadataStore (SQLite -> PostgreSQL) | Storage (Local -> S3)
------------------------------------------------------------
LAYER 1  CORE ENGINE (library + CLI, no servers)
  Ingest -> Registry -> Profiler -> Classifier -> Planner
  -> Analyzers -> Ledger -> Leakage -> Clean -> Features
  -> Split -> Preprocess -> Experiments -> Evaluation -> Artifacts
```

## End-to-end flow

```text
CSV/Parquet
  -> Ingest (stream to Parquet, ZSTD)
  -> Register (dataset_hash, schema_hash, version)
  -> Profile (batched DuckDB aggregates)
  -> Classify columns (role + confidence + reasons)
  -> Plan analyses (EXACT / STREAMING / SAMPLED / SKIP)
  -> Resolve optional versioned EDA preset
  -> Run analyzers (isolated, DAG-scheduled) + leakage probes
  -> Clean (optional) -> cleaned dataset
  -> Feature engineering (opt-in) -> model-ready dataset
  -> plan.yaml review gate
  -> Split (temporal / group / stratified / random)
  -> Train: IN_MEMORY | SAMPLED | OUT_OF_CORE
  -> Evaluate (validation for selection, test once, bootstrap CIs)
  -> Compare and select
  -> Package artifact (manifest, hashes)
  -> Offline HTML report (recorded evidence only)
```

Every arrow writes to the Decision Ledger.

EDA presets are configuration inputs to the existing planner/scheduler, not a
parallel analysis pipeline. The resolved preset identity and explicit CLI
overrides are attached to the AnalysisBundle and Ledger; the resource planner
continues to select execution modes or skip work under the active budget.

## Module layering (import rules)

```text
core -> engine, storage -> ledger -> ingest, profiling
     -> eda, leakage, cleaning, features, modeling
     -> experiments, artifacts -> orchestration -> cli, api
```

A module imports only from modules to its left. `core` imports no third-party service SDKs. Cloud SDKs appear only in storage and queue adapters.

| Package (`src/glassbox/...`) | Responsibility |
|---|---|
| `core` | `ResourceBudget`, config (Pydantic), errors, logging, ids, shared types |
| `engine` | `DataEngine` protocol, DuckDB implementation, deterministic sampling |
| `storage` | `DatasetStorage`, `ArtifactStorage` (local, S3) |
| `ledger` | Ledger models, store, renderers |
| `ingest` | Readers, CSV-to-Parquet conversion, hashing, registry |
| `profiling` | Profiler, column classifier |
| `eda` | Planner (cost model), analyzers, typed analysis results |
| `leakage` | Tiered leakage detectors and probes |
| `cleaning` | Non-destructive cleaning, cleaning log |
| `features` | Feature engineering steps, selection |
| `modeling` | Problem and split specs, preprocessing, frozen experiment config, trainers and registry, evaluation |
| `experiments` | Successive halving, runner, tracking |
| `artifacts` | Templates, code generator, manifest, verify |
| `reporting` | Evidence loading/validation, view-model adapters, offline HTML rendering |
| `orchestration` | `JobQueue`, subprocess runner, watchdog, `MetadataStore` |
| `cli` | Typer commands |
| `api` | FastAPI app (M6) |

The M1 modeling package separates target rules (`modeling/problem.py`), the
copyable deterministic split core (`modeling/split.py`), and preprocessing
specification, planning, portable transformers, sklearn builder and projected
feature loader under `modeling/preprocessing/`. Specs contain only JSON-safe
choices; fitted transformer state is learned from training rows at runtime.
The CLI composes these library operations but does not generate or execute a
training artifact in M1 part 4.

## Key interfaces

| Interface | Methods (sketch) |
|---|---|
| `DataEngine` | `scan`, `aggregate`, `sample`, `to_arrow` |
| `Analyzer` | `name`, `requires`, `estimate(profile, budget)`, `run(ctx)` |
| `Trainer` | `name`, `task`, `eligible`, `default_params`, `render_code`, `supports_out_of_core` |
| `BatchSource` | yields model-ready batches from Parquet shards in fixed order |
| `DatasetStorage` / `ArtifactStorage` | `put`, `get`, `exists`, `list`, `uri` |
| `MetadataStore` | CRUD for datasets, runs, ledger, experiments, artifacts, jobs |
| `JobQueue` | `submit`, `claim`, `heartbeat`, `complete`, `fail`, `cancel` |

## Process model

The API or CLI creates a job. A runner starts `python -m glassbox.worker <job>` as a subprocess with memory and time limits. A watchdog samples RSS and kills the job at 85% of its limit with failure reason `MEMORY_LIMIT`. See [jobs.md](jobs.md).

## Principles

Separation of concerns, dependency inversion, explicit configuration, no global state, reproducibility, observability, resource awareness, portability.
## Generated artifact boundary

`artifacts` owns portable templates, source validation and package assembly.
`experiments.run_experiment` builds frozen specs and orchestrates generated code
through `orchestration.runner`; generated Python is the only production training
path. `cli` remains a thin adapter over those APIs.

The optional approval path exports those same canonical experiment
configurations to a strict versioned YAML plan. Its deterministic identity binds
the registered dataset/schema fingerprints and all executable candidate
settings. Approval and user edits are review metadata with Ledger references.
`run --plan` resolves only approved configurations and rejects changed data,
configuration, or resource eligibility before training. The older
`run DATASET --target ...` interface remains a legacy ungated path; the gate is
not claimed for workflows that bypass `--plan`.
