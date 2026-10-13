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
  -> Feature discovery (optional; saved evidence, advisory only)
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
| `features` | Versioned advisory recommendations plus explicit train-fitted transformation specs, execution and lineage; generated-training integration is deferred |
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

### Local CLI coordination and recovery

Resource-intensive or shared-state CLI commands (`ingest`, `profile`, `derive`,
`plan`, plan validation/approval/override, `eda`, and `run`) acquire an exclusive
OS-backed lock at `$GLASSBOX_HOME/.coordination/operation.lock`. Windows uses a
byte-range lock through `msvcrt`; POSIX uses `flock`. The lock file is stable
and is never removed. The adjacent `operation.json` is diagnostic metadata
(owner PID, operation ID/type, acquisition time, and admission measurements);
the kernel lock is authoritative, so a stale or corrupt PID record cannot
grant ownership or block a new owner. CLI acquisition rejects immediately on
contention with the diagnostic owner and a retry instruction.

The owning Glassbox process retains the lock while its generated training or
search subprocesses run. Those children do not acquire a second lock. The
existing runner watchdog remains active for children. Independently launched
generated artifacts do not participate in per-home serialization and retain
their package-level resource configuration; standalone invocation is not
claimed to reserve host resources.

Admission validates the configured budget against 70% of physical memory,
checks the thread count and current available host memory, then relies on the
existing planner estimates and 85% watchdog for workload enforcement. The
generic admission floor and planner estimate checks are not reservations;
other applications may consume memory after the check. Available memory
already excludes the resident CLI process. For in-process EDA estimates, that
resident RSS is subtracted before applying headroom, avoiding baseline
double-counting.

Ingestion, dataset storage, and package publication use recognizable
`.glassbox-stage-<id>-<kind>-<random>` sibling directories with an atomically
written `.owner.json` sidecar. At the start of a coordinated CLI operation,
recovery scans only the fixed Glassbox `tmp`, `datasets`, and `experiments`
staging locations while holding the home lock. It removes a stage only when
the sidecar is complete and consistent, the intended destination is within
the allowed boundary and absent, and no reparse point occurs in the path or
stage tree. Ambiguous, active, malformed, missing-metadata, or destination-
conflicting stages are preserved and reported. A sidecar left after a rename
is removed only after the published destination is verified. Recovery actions
are appended to `.coordination/events.jsonl`; the log contains operation and
filesystem diagnostics, not dataset rows.

The lock policy coordinates processes that use the same resolved
`GLASSBOX_HOME`; it is not a distributed lock for network filesystems. POSIX
locking is implemented but was not exercised by the Windows local test run.

## Feature selection boundary (M3 Part 3)

The `features` layer consumes an explicit transformed matrix, fixed output
names, Part 2 lineage, train labels, and dataset/state/partition identities.
It produces versioned advisory evidence and Ledger decisions. It has no
training orchestration and no test-partition interface. Optional permutation
importance accepts a caller-supplied fitted estimator and labels an explicit
training or validation diagnostic; validation results are not fed back into
recommendations. Selection artifacts are JSON with a canonical content hash,
not fitted models or executable plans.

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
