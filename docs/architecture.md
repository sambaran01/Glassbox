# Architecture

## Three layers

```text
LAYER 3  EXPERIENCE (built last)
  React UI | FastAPI | Docker Compose | AWS + Terraform
------------------------------------------------------------
LAYER 2  ORCHESTRATION
  JobQueue (SQLite/PostgreSQL) | Subprocess runner
  MetadataStore (SQLite -> PostgreSQL) | Storage (Local -> S3)
------------------------------------------------------------
LAYER 1  CORE ENGINE (library + CLI, no servers)
  Ingest -> Registry -> Profiler -> Classifier -> Planner
  -> Analyzers -> Ledger -> Leakage -> Clean -> Features
  -> Split -> Preprocess -> Experiments -> Evaluation -> Artifacts
```

## End-to-end flow

```text
CSV (bounded dialect detection) / Parquet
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

Experiment presets are strict, versioned inputs to the existing plan builder.
Defaults, preset values, explicit CLI overrides, and normal capability/resource
resolution produce one complete plan. Preset content hash and provenance bind
to the resolved model config and approval identity; generated execution reads
only that frozen plan. Optional pickle export verifies the canonical package,
then publishes an interoperability artifact plus an external hash sidecar. It
does not replace package manifests or tiered verification. See
[experiment presets and pickle exports](presets-and-pickle.md).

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
| `features` | Versioned advisory recommendations, train-fitted transformations, fitted-state persistence, and an inference-only adapter composed in generated execution |
| `modeling` | Problem and split specs, preprocessing, frozen experiment config, trainers and registry, evaluation |
| `experiments` | Successive halving, runner, tracking |
| `artifacts` | Templates, code generator, SHA-256 package manifest and offline integrity checks, explicit pickle export and sidecar hashing |
| `reporting` | Evidence loading/validation, view-model adapters, offline HTML rendering |
| `orchestration` | `JobQueue` protocol, SQLite and PostgreSQL adapters, lease-aware worker, subprocess runner and watchdog, `MetadataStore` |
| `cli` | Typer commands |
| `api` | Optional FastAPI app factory, queue/job resources, bounded uploads, projects, and SSE (M6 Phase 3) |

`glassbox verify` defaults to artifact integrity: strict manifest parsing, safe
relative-path checks, required package layout and SHA-256 validation without
loading model artifacts or executing code. Explicit T1/T2/T3 requests use the
existing orchestration runner and generated training source with approved
budgets, coordinator admission and process-tree watchdog handling. A monitored
subprocess is not an OS security sandbox. Reports claim only a tier whose
environment, dataset, approval and comparison evidence passed.

M5 adds lazy entry-point discovery for trainer and analyzer extensions through
`glassbox.trainers` and `glassbox.analyzers`. Metadata listing does not import
plugins; only explicit selection loads a plugin. Trainer plugins bridge into
the existing per-caller `TrainerRegistry`; approved identity is frozen in the
model configuration and generated `training.py` calls a stable runtime
adapter. Analyzer plugins use the existing `Analyzer` budget planner and
scheduler and publish namespaced result IDs. See [plugin contracts](plugins.md)
and [ADR-0010](adr/0010-entry-point-plugin-runtime.md).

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
| `BatchSource` | exposes immutable partition schema/count/identity and repeatable projected Arrow `RecordBatch` scans over verified Parquet shards |
| `DatasetStorage` / `ArtifactStorage` | `put`, `get`, `exists`, `list`, `uri` |
| `MetadataStore` | CRUD for datasets, runs, ledger, experiments, artifacts, jobs |
| `JobQueue` | `submit`, `claim`, `heartbeat`, `complete`, `fail`, `cancel`, `recover_expired` |

## Process model

M4 Parts 1–6 provide `engine.batches.BatchSource`, an atomic Parquet shard
writer, and approved generated-training routes for incremental binary SGD,
LightGBM Sequence, and XGBoost external memory. The experiment orchestrator
resolves the existing split and publishes train and validation shards; generated code
fits the supported incremental preprocessing state and executes the approved
trainer. SGD performs ordered `partial_fit` updates. LightGBM reads ordered
Parquet row groups via `engine.lightgbm_sequence.ShardSequence`, which uses a
manifest-derived random-access index and deterministic byte-bounded cache.
LightGBM's native Dataset and histogram storage is not guaranteed to be
out-of-core, so its conservative planner estimate and process-tree watchdog
remain necessary. XGBoost uses public `DataIter` and
`ExtMemQuantileDMatrix` with CPU `hist`, isolated per-run cache directories,
and a separate conservative native Dataset/bin/histogram estimate. Its cache
uses disk, but native allocations are not hard bounded by the iterator. The
existing process-tree watchdog and scratch-disk preflight remain active. Split-aware
shard callers provide existing split identity and row indices. The standalone
shard CLI publishes the explicit `all` partition because reusable split
indices are not persisted. M4 Part 6 adds pre-approval `auto`, `in_memory`,
and `out_of_core` planning for an explicitly selected trainer. The resolved
mode and estimate inputs are approval-bound; generated execution does not
recalculate the choice and may only reject at runtime. Legacy plans without a
mode decision retain their existing behavior. LightGBM/XGBoost out-of-core
M4 Part 7 reuses the existing successive-halving scheduler and generated
`search.py` for explicitly approved out-of-core SGD, LightGBM, and XGBoost
binary/regression searches. Fixed versioned spaces cap candidates at four and
rungs at eight; each rung runs sequentially in a fresh generated training
process and refits from scratch at its larger budget. Search binds shard,
split, mode, preprocessing, metric, seed, budgets, and resource limits into
approval identity. Test shards are withheld until winner selection. XGBoost
cache directories and LightGBM native Dataset lifetimes are per trial; native
GBDT memory estimates are not hard limits. See [M4](milestones/M4.md) for
identity, resource, and evaluation boundaries.

Approved generated training also writes the versioned diagnostics report from
the same fitted estimator and its existing partition evaluations. Training
visual samples are deterministic and capped; validation predictions from
out-of-core trainers are marked sampled when only a bounded sample is returned.
The generated final evaluator appends test diagnostics only during the normal
single-use test evaluation. Native learning history and native feature
importance are included only when the estimator exposes them; no second fit is
run. Reports and optional full importance listings are packaged under
`metadata/` and read only through fixed, manifest-verified job artifact IDs.
See [model diagnostics](model-diagnostics.md) and
[ADR-0011](adr/0011-versioned-training-diagnostics.md).

The API or CLI creates a job. A runner starts `python -m glassbox.worker <job>` as a subprocess with memory and time limits. A watchdog samples RSS and kills the job at 85% of its limit with failure reason `MEMORY_LIMIT`. See [jobs.md](jobs.md).

M6 Phase 1 implements the persistent local `JobQueue` seam over the existing
SQLite metadata engine. Queue claim is an atomic SQLite transaction, and
heartbeat/completion/failure require the claiming worker identity. M6 Phase 2
adds a separate PostgreSQL JSONB job table with transactional row-locked
`SKIP LOCKED` claims, worker leases, idempotency and retry metadata, plus a
worker that invokes allowlisted existing CLI workflows in the monitored
subprocess boundary. PostgreSQL selection is explicit; SQLite remains the
default and service dependencies are optional. Dataset metadata and artifacts
still use `GLASSBOX_HOME`, and the existing per-home lock is not a distributed
lock. Phase 3 adds a FastAPI factory that uses the same `JobQueue` and
`WorkerRuntime` boundary; it never starts a worker and does not execute training
in a request handler. Dataset uploads are bounded and published under the
Glassbox home before an ingestion job is submitted. Plans and approvals invoke
the existing CLI workflow as allowlisted worker jobs, and training requires
the persisted approved plan identity.

Job result summaries and artifact downloads remain separate, job-scoped reads
over the queue's persisted result and the existing `GLASSBOX_HOME`. The UI
loads summaries by job ID independently of SSE snapshots; a disabled typed
result query is not treated as loading. Successful ingestion summaries bind
to registered datasets by source SHA-256 and return bounded schema/evidence
only. Artifact identifiers resolve through a fixed allowlist, and training
files are checked against the package manifest before download. Integrity
verification is not a model trust, leakage, or quality status; no durable
package invalidation state exists yet.

SSE reads durable job snapshots from the selected queue using threadpool
offloading. Its event ID combines job ID and the persisted `updated_at`
timestamp. Since queue storage retains only the latest progress snapshot and
not historical events, reconnects can observe the latest state but may skip
intermediate updates. Terminal events close streams. Service installs use the
optional dependency extra and bind to localhost by default. There is no API
authentication or multi-user authorization; deployment is limited to trusted
local or protected networks until a later phase establishes access control.

M6 Phase 4 adds a React/TypeScript/Vite client that consumes these contracts;
the UI contains no training or EDA algorithms. Compose keeps PostgreSQL, API,
worker, and optional web processes separate. API and worker share one named
artifact-home volume at the same absolute path on a single Docker host. The
existing Glassbox home operation lock and SQLite metadata conventions apply to
that shared local volume; PostgreSQL queue support does not make artifacts or
metadata multi-host safe. The API and web ports bind to localhost, and Compose
does not enable authentication. A separate worker readiness signal is not
available, so Compose does not mark the worker healthy based only on process
existence.

The browser's Projects workspace is a thin view over the existing metadata,
job, experiment, plan, result, and manifest-checked artifact APIs. A project
row records only a name, an optional schema-validated target, and the foreign
key to one immutable registered dataset version. EDA, training, verification,
and prediction still execute through the existing queue and worker; there is
no project-specific ML engine or parallel result model. Progress and history
are limited to persisted job snapshots and existing records, so the UI does
not reconstruct missing console events or infer unrecorded decisions.

M6 Phase 5 locally exercised the full upload-to-prediction browser flow against
the same React, FastAPI, PostgreSQL 16, worker, and core paths. The test
restarted the API during training, verified EventSource reconnection from the
last event ID, and recreated the Compose containers without deleting volumes;
job records, dataset metadata, and output artifacts remained readable. Both
API and worker used the same writable `GLASSBOX_HOME=/var/lib/glassbox` volume.
This demonstrates only single-host local-volume behavior, not a distributed
filesystem or multi-host metadata safety. Hosted PostgreSQL/browser CI is still
pending for the unpushed M6 commits. See the
[M6 final acceptance specification](acceptance/m6-final-v1.md).

The real-data campaign also exercised semicolon-delimited Bank and Wine inputs.
CSV delimiter detection is bounded to a sample and its evidence participates
in the ingest cache identity. Generated prediction sources use the same
detector so installed packages can consume those raw CSVs without depending on
the Glassbox source checkout. The Compose Nginx proxy resolves the API service
name with Docker DNS and a bounded TTL, so recreating the API container does
not leave the UI proxy pinned to its former IP address.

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

The additive Stage L1 leakage and Model Failure Lab evidence contracts are
specified in [ADR-0013](adr/0013-leakage-and-failure-lab-evidence.md) and the
[staged implementation design](leakage-failure-lab-design.md). They do not
alter existing EDA findings, plan approvals, generated training, or package
diagnostics. Stage L2 adds the read-only Parquet leakage scanner described in
[the scanner guide](leakage-engine.md). Durable execution and failure analysis
remain later stages.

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

The legacy generator and plan-aware-v2 capability matrix are documented in
[training code generation](code-generation.md). Approved built-in in-memory
and sampled single-model runs compile a canonical IR, specialize the generated
source, and persist that file before invoking the existing monitored runner.
The same source bytes are checked after execution and copied into the package;
manifest-v1 records additive `metadata/generator.json` provenance. Unsupported
out-of-core, search, plugin, or model cases are explicitly marked legacy-v1.
The [package format note](package-format.md) documents historical v1
compatibility and the still-pending notebook artifacts.

The optional approval path exports those same canonical experiment
configurations to a strict versioned YAML plan. Its deterministic identity binds
the registered dataset/schema fingerprints and all executable candidate
settings. Approval and user edits are review metadata with Ledger references.
`run --plan` resolves only approved configurations and rejects changed data,
configuration, or resource eligibility before training. The older
`run DATASET --target ...` interface remains a legacy ungated path; the gate is
not claimed for workflows that bypass `--plan`.

## Generated feature engineering boundary (M3 Part 4)

An approved `feature_engineering` object references the canonical Part 2
`TransformSpec` and explicit retained output names. `ExperimentConfig` stores
the JSON-safe config; plan validation binds it into approval identity and
checks target, exclusion, included-source, dataset and schema consistency.
Plan approval never learns fitted transformation parameters.

Generated `training.py` vendors the same versioned Part 2 implementation and
fits it on the exact selected train rows. It preserves existing model-family
preprocessing for residual columns and composes both transformations with an
inference-only adapter. Generated search invokes that script independently
for each candidate/rung sample, so no fitted state from later training rows
flows to early rounds. `run_experiment` verifies generated config identity,
records fitted state and row-subset identities in the Ledger, and packages the
terminal winner's fitted JSON state and source implementation.

Package prediction accepts raw inputs and performs frozen transformations,
explicit selection, and model prediction. It verifies the feature-state hash
and approved config identity before loading the trusted joblib estimator.
Offline reports only show feature engineering as executed when run metadata
and package fitted state exist. Explicit selection Mode A is implemented;
training-only selection policies remain deferred. Memory estimates include a
bounded transform allowance but are estimates, not RAM reservations; existing
planner, home lock, and watchdog protections continue to apply.

## Cleaning, export and utility comparison (M3 Part 5)

Cleaning is an optional JSON-safe `ExperimentConfig` field and is validated
against the predictor schema, target, exclusions, and approved transform
sources. It participates in plan approval identity. Generated `training.py`
fits cleaning on training rows before fitting Part 2 transforms and the
residual legacy preprocessor. The resulting immutable cleaning state and
lineage are bundled with the feature state; package prediction applies frozen
cleaning before frozen transforms. Search candidates and rungs fit separate
states. Row membership is preserved: deletion/deduplication are unsupported.

`artifacts.feature_export` loads only a manifest-verified local model package,
applies its frozen prediction adapter to Parquet record batches, and atomically
publishes a data file plus integrity-checked export manifest. Dense output is
batched Parquet; sparse output is capped assembled CSR NPZ, not streaming.
`experiments.feature_utility` constructs a baseline from an approved model
configuration by removing only cleaning and feature engineering, then invokes
the generated training script in isolated workspaces for both arms. The
dataset/schema and partition identities must match before metric comparison.
This path consumes validation metrics only and never invokes the final test
evaluator. CLI operations write their outcomes to the existing Decision
Ledger; optional report attachments verify their content hashes and dataset
fingerprints before rendering.

The 5K Windows fixture shows functional agreement and a zero primary ROC-AUC
difference on one synthetic run; it is not evidence of statistical
significance or scale behavior. Cleaning and export memory estimates are
bounded screens, while process-tree watchdogs remain authoritative.

M3 Part 5.1 adds a bounded predictor-only audit over caller-supplied existing
partitions. The CLI projects explicitly selected columns, rejects target
inclusion, records the existing split/partition identities, applies resource
admission, and stores only aggregate counts and truncated fingerprints. Digest
collisions are resolved by canonical row-byte equality. The audit neither
reads test labels nor changes split membership; predictor-value overlap is not
reported as proof of record identity or leakage. Full-record comparison and
automatic deduplication remain unsupported.

M3 Part 5.2 additionally verifies mixed-offset datetime cleaning and package
export/replay paths. When an explicitly offset datetime format is configured,
the fitted cleaner normalizes instants to UTC; naive inputs stay naive and do
not inherit a machine timezone. Package export verifies the manifest before
loading the package's bundled preprocessing module. Export staging recovery is
performed under the existing home coordination lock and requires valid
Glassbox ownership metadata; uncertain paths are preserved. This does not
verify POSIX behavior or disk-full recovery.
