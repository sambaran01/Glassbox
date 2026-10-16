# CLI

Built with Typer + Rich. Commands appear as milestones land (see [ROADMAP.md](../ROADMAP.md)).
The currently implemented M1 commands are:

```text
glassbox version
glassbox ingest PATH [--footer auto|off] [--null-token X]... [--no-default-null-tokens] [--lenient] [--quiet]
glassbox derive DATASET_PREFIX [--where EXPR]... [--keep-columns a,b] [--drop-columns a,b] [--drop-pattern GLOB]... [--protect-column NAME]... [--name TEXT] [--dry-run] [--format text|json]
glassbox datasets list [--limit N] [--format text|json] [--quiet]
glassbox profile PATH_OR_PREFIX [--target TARGET] [--force] [--limit N] [--only-flagged] [--format text|json] [--quiet]
glassbox plan DATASET_PREFIX --target TARGET [--family linear|gbdt] [--model MODEL] [--training-mode auto|in_memory|out_of_core] [--out-of-core] [--search] [--search-max-candidates 1..4] [--search-max-rounds 1..8] [--memory-gb GB] [--threads N] [--time-minutes N] [--exclude COLUMN] [--exclude-pattern GLOB]... [--exclude-file PATH] [--include COLUMN] [--explain-memory] [--output-yaml PATH] [--limit N] [--format text|json] [--quiet]
glassbox plan-validate PLAN.yaml [--quiet]
glassbox plan-approve PLAN.yaml [--actor user] [--quiet]
glassbox plan-override PLAN.yaml --field FIELD --value JSON --reason TEXT [--quiet]
glassbox ledger show DATASET_PREFIX [--stage STAGE] [--run RUN_ID] [--all] [--limit N] [--format text|json|markdown] [--quiet]
glassbox models list [--quiet]
glassbox experiments list [DATASET_PREFIX] [--quiet]
glassbox experiments show EXP_ID [--quiet]
glassbox run PATH_OR_PREFIX --target T [--exclude C]... [--exclude-pattern GLOB]... [--exclude-file PATH] [--include C]... [--models dummy,logistic,lightgbm] [--memory-gb N] [--threads N] [--time-minutes N] [--seed N] [--out DIR] [--yes] [--quiet]
glassbox run --plan PLAN.yaml [--yes] [--quiet]
glassbox predict PACKAGE_DIR --input FILE --output FILE [--quiet]
glassbox verify PACKAGE_PATH [--tier T1|T2|T3] [--dataset PREFIX] [--output REPORT.json]
glassbox features discover DATASET_PREFIX --evidence EDA.json --output recommendations.json [--memory-gb N] [--max-recommendations N] [--max-interactions N]
glassbox features recommendations list --recommendations FILE --evidence EDA.json --plan PLAN.yaml [--parameters-json FILE]
glassbox features recommendations import --recommendations FILE --evidence EDA.json --plan PLAN.yaml --select ID[,ID...] --output DRAFT.yaml [--parameters-json FILE]
glassbox data shard DATASET_PREFIX --output DIR [--rows-per-shard N] [--batch-rows N] [--max-batch-mb MB] [--memory-gb GB] [--threads N]
glassbox data verify-shards SHARD_DIR [--dataset-fingerprint SHA256] [--split-identity ID]
glassbox plugins list [--format text|json]
glassbox plugins inspect PLUGIN_ID
glassbox plugins validate PLUGIN_ID
glassbox jobs submit KIND --payload PAYLOAD.json [--idempotency-key KEY]
glassbox jobs list [--limit N]
glassbox jobs show JOB_ID
glassbox jobs cancel JOB_ID
glassbox worker once [--worker-id ID]
glassbox worker run [--worker-id ID]
glassbox serve [--host 127.0.0.1] [--port 8000]
```

Jobs use strict version-1 JSON payloads for ingestion, EDA, approved training,
verification, prediction, plan generation, plan validation, and plan approval.
`worker once` is useful for scripts and
deterministic integration tests; `worker run` polls until interrupted. Set
`GLASSBOX_JOB_BACKEND=postgresql` and `GLASSBOX_DATABASE_URL` to select the
optional PostgreSQL queue, after installing `.[service]`. The default SQLite
queue remains local and service-free. Payload contracts, leases, retry policy,
cancellation, and backend limits are documented in [Job Execution](jobs.md).
Install the optional `.[service]` extra to use `glassbox serve`; it starts only
the HTTP API. Start `glassbox worker run` separately. API configuration,
routes, upload behavior, plan approval and SSE snapshot reconnection are in
[HTTP API](api.md).

The React browser workspace and local Compose profiles are documented in
[Frontend and Compose setup](frontend-and-compose.md). The frontend talks to
the API; it does not run the worker or core workflow in the browser.

### Trainer and analyzer plugins (M5 Part 2)

`glassbox plugins list` inspects installed entry-point metadata without
importing third-party modules. `inspect` and `validate` import the named plugin
and execute package initialization code. To plan a supported trainer, use the
ordinary approval lifecycle with `--model PLUGIN_ID`, for example
`glassbox plan DATASET_PREFIX --target y --model example_tree --output-yaml
PLAN.yaml`, followed by `plan-validate`, `plan-approve`, and `run --plan`.
Select analyzers using their namespaced EDA ID, such as
`glassbox eda DATASET_PREFIX --analyzers plugin.example_numeric_summary`.

Plugin IDs, config, distribution/version, API and implementation versions,
capabilities, dependencies, resource declarations, and execution mode are
bound to the approved plan or EDA evidence. Installed plugins are trusted
Python code; subprocess monitoring is not sandboxing. The M5 Part 2 runtime
currently supports CPU in-memory trainer plugins without search. Out-of-core,
GPU, and unsupported capability claims are rejected. See the
[plugin development guide](plugins.md).

`--limit` bounds text tables (default 40 rows); `--limit 0` shows all text
rows. Profile text supports `--only-flagged` for review/exclusion/unknown
columns. JSON output is always complete and ASCII-escaped. `--quiet` suppresses
human-readable progress/output. Ingest accepts repeatable `--null-token`,
`--no-default-null-tokens`, `--footer auto|off` (default `auto`) and
`--lenient`. Long ingest/profile/plan/run stages report start and elapsed time
to stderr. Ctrl-C cleans staging/processes, marks active work cancelled, and
returns exit code 130.

### Training mode planning (M4 Part 6)

For a new mode-aware plan, select one registered model and request a mode:

```text
glassbox plan DATASET_PREFIX --target TARGET --model lightgbm \
  --training-mode auto --memory-gb 2 --threads 1 --output-yaml plan.yaml
glassbox plan-validate plan.yaml
glassbox plan-approve plan.yaml
glassbox run --plan plan.yaml
```

`auto` resolves before approval. The planner prefers `IN_MEMORY` if the fixed
model and its in-memory route are admitted; otherwise it may resolve to a
compatible `OUT_OF_CORE` route. `in_memory` and `out_of_core` are explicit
requests and fail if unsupported or inadmissible. Planning output shows the
request, resolution, reason, estimates, budget, host-memory snapshot, and
rejected alternatives. The saved plan includes the complete decision evidence.
Generated execution uses the frozen resolution and fails runtime admission if
conditions changed; it never falls back to another mode. The approval identity
covers the planner decision. Existing plans without this field keep legacy
semantics. `--out-of-core` remains supported for its existing explicit
LightGBM/XGBoost route; it conflicts with `--training-mode auto` and
`in_memory`. `--training-mode` requires `--model`. See
[M4 Part 6](milestones/M4.md#part-6-resource-aware-training-mode-selection).

`ingest` stores the normalized dataset, registers its metadata version, creates
an ingestion run, and persists ingestion decisions to that run's ledger. Ledger
prefixes are hexadecimal, at least eight characters, and must resolve to
exactly one dataset version. `profile` ingests and registers a path before
profiling, or profiles an existing registered dataset prefix; `--force` skips
the profile cache. Ledger display defaults to the latest run for the dataset;
`--all` selects every run, while `--run` selects one run explicitly.

`data shard` writes the full registered dataset as an `all` partition into a
new sibling-staged shard directory, verifies it, then publishes without
overwriting an existing destination. `data verify-shards` checks manifest,
schema, counts, file set, and SHA-256 values. The CLI does not create a new
train/validation/test split. Existing split callers use the Python writer API
with their existing split identity and row indices; partition rows are stored
in ascending source-row order, matching the current indexed training loader.
See [M4 Part 1](milestones/M4.md) for memory and recovery limitations.

For the explicitly out-of-core binary SGD path, create a reviewable plan with
`glassbox plan DATASET_PREFIX --target TARGET --model sgd_classifier
--output-yaml PLAN.yaml` (or `sgd_regressor`), then validate, approve, and run
that plan. The generated training script performs fitting over approved train
shards and batch-evaluates validation. Unsupported preprocessing and search
combinations fail explicitly; the ordinary in-memory workflow does not switch
to SGD implicitly. The explicit OOC plan contains only that SGD candidate and
reports that no in-memory dummy baseline was run. See [M4 Part 2](milestones/M4.md).

The explicitly selected LightGBM Sequence path uses the same approval flow:

```text
glassbox plan DATASET_PREFIX --target TARGET --model lightgbm --out-of-core \\
  --memory-gb 2 --threads 1 --output-yaml PLAN.yaml
glassbox plan-validate PLAN.yaml
glassbox plan-approve PLAN.yaml
glassbox run --plan PLAN.yaml
```

It accepts binary classification or regression over numeric/boolean columns
with the supported train-only incremental preprocessing subset. Unsupported
features, parameters, M3 transforms, and search are rejected; there is no
silent in-memory fallback. The Sequence adapter bounds Python shard reads,
but LightGBM constructs native binned Dataset and histogram storage, so this
path is not a strict memory-bounded trainer. See
[M4 Part 3](milestones/M4.md) for behavior and measured limits.

The optional XGBoost external-memory route uses the same explicit approval
workflow:

```text
pip install -r requirements-extras.txt
glassbox plan DATASET_PREFIX --target TARGET --model xgboost --out-of-core \\
  --memory-gb 2 --threads 1 --output-yaml PLAN.yaml
glassbox plan-validate PLAN.yaml
glassbox plan-approve PLAN.yaml
glassbox run --plan PLAN.yaml
```

This requires the verified XGBoost 3.1.1 API. It supports binary
classification and regression on numeric/boolean inputs with incremental
mean-imputation, optional standard scaling, and missingness indicators.
Generated execution uses `DataIter` and `ExtMemQuantileDMatrix` with CPU
histograms; package inference loads the bundled UBJ model and frozen
preprocessing state. Unsupported operations, multiclass, GPU, custom
objectives fail explicitly. Out-of-core successive-halving search is available
with `--search` for supported SGD/LightGBM/XGBoost plans; unsupported
model/mode/task combinations fail validation. External memory does not
guarantee bounded native RAM use; admission and the existing watchdog continue
to govern the run. See [M4 Part 4](milestones/M4.md).

For example, create a bounded XGBoost regression search plan with:

```text
glassbox plan DATASET_PREFIX --target TARGET --model xgboost \\
  --training-mode out_of_core --search --search-max-candidates 4 \\
  --search-max-rounds 3 --memory-gb 2 --threads 1 --output-yaml PLAN.yaml
glassbox plan-validate PLAN.yaml
glassbox plan-approve PLAN.yaml
glassbox run --plan PLAN.yaml
```

Search is sequential and uses a fixed model/task-specific versioned grid. Each
rung is freshly trained from scratch with the rung's approved epoch/boosting
round budget; promotions do not reuse native checkpoints. Search accesses
validation only for ranking; the test partition is held until the winner is
selected. See [the out-of-core search contract](training-engine.md#approval-bound-out-of-core-successive-halving-m4-part-7).

`plan` resolves a registered dataset, reuses profiling and classification
evidence, freezes the selected split, features, preprocessing, model candidates
and resource settings, and writes its legacy `spec.json` preview. With
`--output-yaml PATH`, it also writes a versioned pending plan built from the
existing `ExperimentConfig` models. `plan-validate`, `plan-override`, and
`plan-approve` validate the registered dataset and persist review/override/
approval evidence to the Decision Ledger. `run --plan PATH` accepts no other
execution settings: it verifies approval and dataset identity, rechecks current
resource eligibility, and generates/executes scripts from those exact frozen
candidate configurations. An edited executable field or changed dataset
fingerprint makes approval stale. The SHA-256 approval identity is a local
integrity binding, not an authenticated digital signature.

`models list` reports baseline, in-memory and incremental SGD trainers.
`experiments
list` displays tracked experiment records, optionally restricted to a dataset
prefix. `experiments show EXP_ID` prints its frozen config, model-run metrics,
and ledgered model selection. The generated scripts remain the only production
training path; use `run --plan` when execution must be approval-gated.

```text
glassbox profile data.csv
glassbox plan <dataset-prefix> --target churn --family linear --memory-gb 3 --threads 4 --time-minutes 60
glassbox clean data.csv --out cleaned.parquet
glassbox features plan.yaml --out model_ready.parquet
glassbox train plan.yaml --mode auto               # auto | in_memory | sampled | out_of_core
glassbox compare EXP-2026-00042 EXP-2026-00043 --metric f1
glassbox verify exp_2026_00042/package/ --output integrity-report.json
glassbox verify exp_2026_00042/package/ --tier T2 --dataset abcdef012345 \
  --output reproduction-report.json
glassbox profile-diff <dataset_v1> <dataset_v2>
```

The M1 planning preview accepts repeatable `--exclude COLUMN` and
`--include COLUMN` overrides. Each explicit inclusion or exclusion is recorded
as a user ledger override. Budget defaults come from `GLASSBOX_MEMORY_GB`,
`GLASSBOX_THREADS` and `GLASSBOX_TIME_MINUTES`; memory below the supported
2 GB minimum is rejected. `--output-yaml` additionally exports the reviewable
plan; omitting it preserves the preview-only behavior. Existing
`glassbox run PATH --target TARGET` calls without `--plan` remain a legacy
ungated workflow and are not protected by human approval.

`verify` defaults to offline integrity-only mode. Its report is written
atomically when `--output` is supplied, and its process exit code reflects the
structured result. `--tier` explicitly opts into executing the generated
training script; include the exact registered `--dataset` prefix. T1/T2/T3
semantics, fixed tolerances, exit codes, and evidence limitations are specified
in [Reproducibility](reproducibility.md). Reproduction runs obey approved
resource limits, admission and watchdog handling. The subprocess is not a
security sandbox; only reproduce trusted or independently reviewed packages.

`glassbox eda DATASET_PREFIX --preset quick|thorough|PATH.yaml` resolves a
version-1 reusable analyzer configuration. Explicit `--analyzers`, resource,
sentinel, and leakage options take precedence and are included in the resolved
configuration metadata. Example:

```text
glassbox eda DATASET_PREFIX --preset thorough --target loan_status --memory-gb 2
glassbox eda DATASET_PREFIX --preset custom-eda.yaml --analyzers quality,leakage
```

Preset YAML is size-bounded, safely parsed, rejects duplicate keys and unknown
fields, and never changes training-plan approval state. See [EDA presets](eda.md#running-analyzers).

Experiment presets feed the normal `plan` command and require the same
validation and approval lifecycle. Resolution precedence is defaults, preset,
explicit CLI overrides, then planner capability/resource resolution:

```text
glassbox presets list --format json
glassbox presets show fast-classification
glassbox presets validate baseline.yaml --kind experiment
glassbox plan DATASET --target churn --preset fast-classification \
  --memory-gb 3 --threads 1 --output-yaml plan.yaml
glassbox plan-validate plan.yaml
glassbox plan-approve plan.yaml
glassbox run --plan plan.yaml
```

Built-in experiment presets include fast classification/regression and
resource-bounded out-of-core SGD classification/regression/search. The resolved
preset hash, values, and explicit overrides bind into approval; generated
training uses the frozen plan and does not reread a mutable preset. EDA presets
retain their existing behavior. Strict version-1 schema and limitations are in
[experiment presets](presets-and-pickle.md#experiment-presets).

Pickle export is explicit and separate from canonical package verification:

```text
glassbox export-pkl PATH/TO/package --output model.pkl
glassbox verify-pkl model.pkl
```

`verify-pkl` checks its JSON sidecar and artifact hash without deserializing.
Export fails on unsupported backends and refuses an existing file unless
`--overwrite` is supplied. Pickle loading can execute code; only load trusted
exports. Backend support and prediction tolerances are documented in
[pickle exports](presets-and-pickle.md#optional-pkl-export).

`glassbox features discover DATASET_PREFIX --evidence EDA.json --output
feature_recommendations.json` consumes a prior `glassbox eda --save-evidence`
export. EDA must have been run with the intended `--target`; evidence is checked
against the registered data/schema identity. Discovery appends decisions to the
Ledger and refuses to overwrite an existing output file. It performs no scans,
training, transform fitting, or plan mutation. See
[feature discovery](feature-engineering.md#feature-discovery-glassbox-features-discover).

Recommendation import uses a separate review step. `features recommendations
list` validates the saved recommendation artifact, its original EDA evidence,
and the registered plan dataset, then classifies every recommendation. Import
requires explicit selected IDs and writes a new pending plan file without
changing the source plan. Unsupported and rejected candidates remain in the
review summary; parameterized candidates require an explicit JSON parameter
file. The imported plan must pass `plan-validate` and `plan-approve` before
`run --plan`. Generated scripts read the approved plan configuration only;
they do not load advisory recommendation artifacts. Full mapping and integrity
details are in [feature engineering](feature-engineering.md#importing-discovery-recommendations-into-a-plan).

## plan.yaml (human approval gate)

```text
glassbox plan <dataset-prefix> --target churn --family linear --output-yaml plan.yaml
glassbox plan-validate plan.yaml
glassbox plan-override plan.yaml --field split.strategy --value '"random"' --reason "Reviewed split choice"
glassbox plan-approve plan.yaml
glassbox run --plan plan.yaml
```

The YAML schema is versioned and rejects unknown fields, duplicate keys, aliases,
unsafe tags, non-finite values, unknown columns, and unsupported configurations.
See [training-engine.md](training-engine.md#reviewable-plans-and-approval) for
schema and canonical identity details.

## Configuration

Environment variables use the `GLASSBOX_` prefix (for example `GLASSBOX_HOME`, `GLASSBOX_MEMORY_GB`, `GLASSBOX_THREADS`). Defaults live in `configs/`.

Resource-intensive and shared-state CLI commands acquire an exclusive lock in
the resolved `GLASSBOX_HOME`. A concurrent command for the same home fails
immediately with the current diagnostic owner and a retry instruction; a
different home has an independent lock. Available host memory is checked
before work and again against EDA/training planner estimates where available.
The check does not reserve physical RAM. `run` keeps the lock while its
generated `training.py`/`search.py` children execute; those children do not
reacquire it. Directly running a generated package is outside this CLI lock
policy. Startup recovery reports and conservatively removes only verified
Glassbox staging artifacts; ambiguous staging is left in place for manual
review. Coordination diagnostics are stored in
`$GLASSBOX_HOME/.coordination/events.jsonl`.
## Run and prediction commands

`glassbox run PATH_OR_PREFIX --target T` ingests a file when given a path,
profiles and plans it, executes selected generated trainers in monitored
subprocesses, compares validation results, evaluates the winner on the test set
once, then writes a package. Useful options include repeatable `--exclude` and
`--exclude-pattern`, UTF-8 `--exclude-file`, `--include`, comma-separated
`--models`, `--memory-gb`, `--threads`, `--time-minutes`, `--seed`, `--out`,
and `--yes`. Leakage analysis is available through `glassbox eda`; findings
remain advisory and are not automatically applied to training.

Plan and run exclusion files contain one name or glob per line; blank lines and
`#` comments are ignored. Patterns expand against the schema, and an explicit
`--include COLUMN` wins over an exclusion. The target cannot be excluded. Each
expanded user choice is recorded as a ledger override. `plan --explain-memory`
prints estimated widths for numeric, boolean, one-hot, frequency, datetime and
indicator groups, raw frame size, largest column contributions, and the 70%
budget limit.

`glassbox derive DATASET_PREFIX` accepts repeatable `--where EXPR` filters using
`=`, `!=`, `in`, `not in`, `is null`, `is not null`, `<`, `<=`, `>` and `>=`.
String values must be quoted; `in` accepts comma-separated values. Multiple
filters are ANDed. `--keep-columns`, `--drop-columns`, `--drop-pattern` and
`--protect-column` shape the result. `--dry-run` reports row and column counts
without writing a dataset. Derivation streams through DuckDB COPY and stores
the normalized spec and parent version as lineage.

`glassbox predict PACKAGE_DIR --input FILE --output FILE` runs the generated
chunked prediction script through the process runner. `glassbox experiments show
EXP_ID` includes the experiment configuration, run results, selected model and
final test result.

## Exploratory analysis

`glassbox eda DATASET_PREFIX [--target T] [--analyzers numerical,categorical]`
runs the cache-aware profile and classifier, emits a budget-aware analysis plan,
and executes the numerical and categorical analyzers. `--memory-gb`, `--threads`
and `--time-minutes` override settings; `--force` bypasses the analyzer-result
cache. `--format json` emits the complete AnalysisBundle on stdout. Text output
shows analyzer mode/status/column counts and the ten highest-severity findings.
Findings recommend investigation and never alter source data.

## Explicit feature transformations (M3 Part 2)

Execute a reviewed JSON transformation spec only against explicitly supplied
Parquet partitions:

```text
glassbox features transform --spec transforms.json --train train.parquet \
  --validation validation.parquet --test test.parquet --output transformed/
```

`--test` is optional. The command projects only declared feature sources,
fits the pipeline on `--train`, then applies the immutable state to validation
and test. It does not create or alter splits. Existing output directories are
protected from overwrite. Sparse output is written as NPZ, dense output as
Parquet, and the portable state/lineage document is `fitted_state.json`.
Approved `glassbox run --plan` also executes transformations included in the
plan; see [recommendation review/import](feature-engineering.md#importing-discovery-recommendations-into-a-plan).

## Advisory feature selection (M3 Part 3)

`glassbox features select` restores Part 2's integrity-checked fitted state and
evaluates only the explicitly supplied training Parquet partition. That file
must include the fitted transform sources and the target column. The supplied
dataset fingerprint and partition identity must agree with fitted-state
provenance when those identities are present in the state. No validation or
test file is accepted by this command, and no selection recommendation is
applied to an experiment plan.

```text
glassbox features select --train train.parquet --state fitted_state.json \
  --config selection.json --target churn \
  --dataset-fingerprint SHA256 --partition-identity SPLIT_ID \
  --problem-type binary_classification --output feature_selection.json
```

The version-1 JSON config is strict and rejects unknown keys. Output paths are
not overwritten. The artifact contains the recommendation evidence, lineage,
sampling/cap metadata, Ledger run ID and SHA-256 content identity. Validation
permutation diagnostics are available through the Python API only and are
isolated from recommendations. See
[feature selection](feature-engineering.md#advisory-feature-selection-m3-part-3).

## Approved feature engineering (M3 Part 4)

Feature execution is opt-in through the existing plan workflow. Set an entire
`configurations.MODEL.feature_engineering` JSON object with `plan-override`,
then validate and reapprove. The transform spec and explicit selected output
list become part of the canonical plan identity.

```text
glassbox plan-override plan.yaml \
  --field configurations.logistic.feature_engineering \
  --value '{"schema_version":1,"transformations":{"schema_version":1,"target":"churn","operations":[{"operation_id":"income_scale","type":"standard_scale","sources":["income"]}]},"selection":{"mode":"explicit","retained_features":["income__standard_scale"]}}' \
  --reason "Reviewed explicit scaling and output selection"
glassbox plan-validate plan.yaml
glassbox plan-approve plan.yaml
glassbox run --plan plan.yaml
```

The generated training script fits transformations on its training subset;
successive-halving candidates refit separately on each rung subset. Prediction
uses raw columns and the packaged frozen state. Mode A explicit selection is
supported; Part 3 advisory rankings are never applied automatically. Existing
`glassbox run DATASET --target ...` remains legacy ungated execution and does
not accept this approved feature configuration. See
[approved feature engineering](feature-engineering.md#approved-generated-feature-engineering-m3-part-4).

## Cleaning, export and feature utility (M3 Part 5)

Cleaning is configured through an approved `plan.yaml` override and changes
the executable plan hash. It is never enabled by default. See the strict
cleaning policy and supported operations in
[feature engineering documentation](feature-engineering.md#approved-cleaning-frozen-export-and-utility-comparison-m3-part-5).

### Partition contamination audit (M3 Part 5.1)

Audit exact predictor-value repeats in already-created train, validation and
test Parquet partitions. The command requires the existing split and partition
identities; it never computes a split, reads the target column, removes rows,
or declares predictor equality to prove record overlap.

```text
glassbox features audit-partitions \
  --train partitions/train.parquet \
  --validation partitions/validation.parquet \
  --test partitions/test.parquet \
  --columns-json predictor-columns.json \
  --partition-identities-json partition-identities.json \
  --target churn \
  --dataset-fingerprint <sha256> \
  --split-identity <sha256> \
  --output partition_contamination.json
```

`predictor-columns.json` is a JSON array of unique column names and must omit
the target. `partition-identities.json` is an object with `train`,
`validation`, and `test` identity strings. Optional `--config` accepts the
strict version-1 JSON caps. Defaults cap the audit at 100,000 total rows, 200
columns, and 256 MiB of canonical fingerprints. Exceeding a cap records a
skipped audit rather than partial duplicate counts. The artifact is hash
checked and the aggregate result is recorded in the Decision Ledger. Raw row
values and labels are not written. Full-record comparison is intentionally
skipped because this audit does not request lockbox labels.

Export applies only the verified package's frozen state to Parquet input:

```text
glassbox features export --package package/ --input raw.parquet \
  --output transformed/ --chunk-rows 10000 --max-output-mb 512
```

Use the approved plan for a validation-only baseline-versus-engineered
comparison. This command runs the same generated model twice and does not
evaluate the test lockbox:

```text
glassbox features evaluate --plan approved-plan.yaml \
  --dataset registered.parquet --model logistic \
  --output feature_utility_comparison.json
```

Reports can attach matching, integrity-verified evidence without rerunning
training or transformations:

```text
glassbox report --experiment EXP-2026-00001 \
  --utility-comparison feature_utility_comparison.json \
  --feature-export transformed/ --output report.html
```

An interrupted `features export` may leave an owned staging directory beside
the requested output. The next coordinated CLI operation that uses that output
root checks for abandoned Glassbox stages while holding the per-home lock and
recovers only entries with valid ownership and destination-boundary metadata.
Ambiguous directories are left for review. Export refuses to overwrite an
existing valid destination; recovery is not an overwrite mechanism.
