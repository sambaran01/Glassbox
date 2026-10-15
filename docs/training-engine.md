# Training Engine

## Models

| Task | Models | Out-of-core |
|---|---|---|
| Classification | Dummy, Logistic Regression (SGD), LightGBM, HistGradientBoosting, Random Forest, XGBoost (optional) | Logistic (SGD), LightGBM Sequence (binary only), XGBoost external memory (binary only) |
| Regression | Dummy, Linear/Ridge (SGD), LightGBM, HistGradientBoosting, Random Forest, XGBoost (optional) | Linear (SGD), LightGBM Sequence, XGBoost external memory |

The in-memory trainers are Dummy, `LogisticRegression`/Ridge, LightGBM,
Random Forest and HistGradientBoosting. Random Forest and HistGradientBoosting
use bounded defaults and resource estimates; those estimates are initial
conservative estimates, not scale guarantees. In-memory XGBoost remains an
optional trainer. Its separate out-of-core backend is only available when
explicitly selected and approved.

Kernel SVM and KNN are rejected for large data, with the reason logged. New trainers register through Python entry points.

### Third-party trainer plugins (M5 Part 2)

Installed CPU in-memory trainers can register with the `glassbox.trainers`
entry-point group. The selected trainer must implement the existing
`Trainer` planning/resource seam plus structured config validation and declare
matching task/mode/capability metadata. The plan binds the installed
distribution version and implementation identity. Generated `training.py`
resolves the selected plugin through Glassbox's runtime adapter; it never embeds
plugin source. The estimator must implement `fit`/`predict` and use the
approved `threads` and `seed`. Existing process-tree admission/watchdog and
package integrity checks remain active. Plugin OOC and search modes are
currently rejected. See the [plugin guide](plugins.md).

## Trainer protocol

```python
class Trainer(Protocol):
    name: str
    tasks: tuple[str, ...]
    family: str
    supports_in_memory: bool
    supports_out_of_core: bool

    def eligible(self, profile, budget) -> Eligibility: ...
    def default_params(self, profile, budget) -> dict: ...
    def estimate_memory_bytes(self, spec, rows) -> int: ...
    def build_estimator(self, model_spec): ...
    def render_code(self, cfg) -> CodeFragment: ...
```

M1 registers `dummy`, `logistic`, and `lightgbm` explicitly in a per-caller
registry. Entry-point plugin loading is deferred to M5. The logistic trainer uses
`LogisticRegression(solver="lbfgs", C=1.0, max_iter=2000)` for classification
and `Ridge` for regression. Numeric linear-family columns are median-imputed,
then transformed to train-fitted normal scores by a deterministic quantile
transform (up to 1,000 quantiles and 100,000 training rows) before standard
scaling. This bounds the effect of heavy tails such as lognormal values and
outliers. Datetime-derived and frequency-encoded features are scaled too;
one-hot and missing-indicator values remain bounded at 0/1. Every learned step
fits on train rows only. Generated metrics include `n_iter`, `converged`, and
captured warnings; a convergence warning is preserved in the run result and
ledger instead of being suppressed.

The generated dummy baseline reads only the target and split row positions.
It fits the estimator on a one-column zero matrix because sklearn requires a
feature dimension; the estimator ignores those values. Package prediction
checks that the input has at least one row, does not require named features,
and supplies the same zero matrix. Its config and feature metadata state that
the input feature list is empty because the dummy model does not use features.

LightGBM sets deterministic row-wise mode, the budget thread count, and all
supported seed parameters from the model seed. Early stopping uses validation
callbacks with 50-round patience, using LightGBM's `eval_X` and `eval_y`
arguments. No class weighting is applied by default:
weights distort probability calibration, which matters for threshold and
probability-based metrics. Native pandas categoricals are retained for GBDT.
`build_estimator` and `render_code` consume the same frozen `ModelSpec`; parity
tests compare estimator parameters for all three trainers and all tasks.

Problem detection and generated feature loading agree on null targets: SQL null
and labels that are empty after trimming are excluded from class lists, counts,
and split indices. The exact number dropped is recorded. Every observed class
must meet the configured minimum of 10; failures list all rare class counts and
suggest a `glassbox derive --where` command for explicit filtering.

## Evaluation and selection

The `glassbox verify` command offers offline integrity by default and explicit
T1/T2/T3 generated-training reproduction. Reproduction requires the exact
registered dataset and approved configuration, runs through the existing
coordinator admission and process-tree watchdog, and compares validation
evidence only. Currently packaged validation predictions are a bounded preview;
therefore the verifier reports `missing_evidence` for T1 exact prediction
claims that require a complete reference vector. Out-of-core replay also
requires the original verified shard identities; it never recreates a split or
falls back to in-memory training. See [the reproducibility contract](reproducibility.md).

Metrics return JSON-safe finite numbers. Undefined metrics return `null` with a
`*_reason` field. Binary threshold tuning uses validation F1 and evaluates the
distinct observed scores; exact ties select the largest threshold. Predictions
can be processed in bounded batches. Model comparison reads validation metrics
only, ranks by the primary metric, breaks ties by model name, and includes the
dummy baseline. It writes a warning if the selected model does not beat dummy.
`TestSet` indices are exposed once per run through the lockbox accessor.
Bootstrap percentile intervals are available for supported classification
and regression metrics. Undefined bootstrap draws are counted and reported;
the interval is null when the metric cannot be computed. Validation intervals
can inform search decisions. Test intervals are computed only inside the
one-use final evaluation, and describe row-sampling uncertainty rather than
temporal or domain generalization.

## Training modes

M1's experiment orchestrator trains only generated `training.py` in monitored
subprocesses. Every selected model uses the same deterministic nested train
sample and the identical full validation set. The winner is chosen from
validation metrics only; the test split remains locked until one final
`evaluation.py --final` invocation. The generated training program records
per-stage durations, versions, row counts, warnings, convergence state and the
in-process peak RSS when the OS exposes it. See [generated artifacts](artifacts.md)
for the package contract.

| Mode | When | How |
|---|---|---|
| IN_MEMORY | features fit the budget | load selected columns as float32 |
| SAMPLED | model needs memory and data does not fit (Random Forest, HistGB) | deterministic stratified sample; ledger records it |
| OUT_OF_CORE | explicitly approved supported trainer, or `auto` resolves to it | generated script streams approved train/validation shards through the selected SGD, LightGBM, or XGBoost backend |

Legacy plans and planning calls without `--training-mode` keep their previous
behavior. New mode-aware plans can request `auto`, `in_memory`, or
`out_of_core` with `--training-mode` and an explicit `--model`. Planning checks
the registered trainer's task/mode capabilities, existing mode estimators, the
configured 70% admission fraction, planning-time available RAM, and scratch
disk where required. `auto` prefers in-memory when that fixed model's
in-memory route is admitted; otherwise it may choose a compatible admitted
out-of-core route. It never changes the model family, preprocessing, or
hyperparameters. The concrete mode, request, estimator inputs, resource
snapshots, policy version, capability identity, reasons, and rejected
alternatives are written into the pending plan and Decision Ledger. The
canonical approval hash covers this decision. See
[ADR-0009](adr/0009-approval-bound-training-mode-planning.md).

Generated execution uses the resolved approved mode. Existing admission and
watchdog checks run again at execution; if the approved route no longer fits,
the run fails rather than switching modes. Planning-time RAM and scratch
snapshots are evidence, not reservations, and estimates are not hard RSS
guarantees, especially for native LightGBM/XGBoost allocations. Explicit
`--out-of-core` remains supported and conflicts with `--training-mode auto` or
`in_memory`.

The existing in-memory planning path can still use `SAMPLED`; it is not a
resolution produced by the new three-mode selector. The in-memory planner uses
the largest deterministic nested train sample that the calibrated peak-RSS
estimate places below 70% of the budget, with a 50,000-row minimum. Validation
and test remain full-size and are transformed separately. If even the minimum
sample does not fit, the in-memory planner fails. A mode-aware `in_memory`
request is rejected if that legacy planner would silently change it to
`SAMPLED`.

The planner estimates process peak RSS from the imported-process baseline, raw
projected frame, float32 transformed matrix, 100,000-row transform scratch,
estimator copies/workspace, and a calibration margin. The logistic estimate
reserves float64 solver workspace; the installed scikit-learn version retains
float32 coefficients in the local dtype probe. Estimated peak RSS must fit
within 70% of the budget, and the mode choice is recorded in the ledger.
The dummy baseline's estimate also includes the measured source-hash scan cost
(300 MiB process baseline plus 100 bytes per source row); it skips feature
loading and preprocessing, but still verifies the dataset hash.

When launched by a Glassbox CLI `run`, generated training and search children
run under the parent command's per-home OS lock. Children do not acquire that
lock again, avoiding nested deadlock. The runner continues to enforce the 85%
RSS watchdog and time limit. A directly invoked generated script does not
participate in the per-home lock; its frozen budget is configuration, not a
host-memory reservation. The operating-system available-memory check is
repeated against the largest candidate's planner estimate before training, with
measured current availability recorded in the coordination event log.

## Out-of-core training (M4 in progress)

```text
cleaned Parquet
 -> fit stage: DuckDB aggregates (medians, vocabularies, frequency maps, scaler stats)
 -> transform stage: apply fitted transforms chunk by chunk
 -> model-ready Parquet shards (~100-250k rows, fixed order)
 -> BatchSource -> trainer
```

- **LightGBM (M4 Part 3)**: verified shard-backed reads use LightGBM's public `Sequence` interface. This bounds Python-side input access only: Dataset construction creates native binned storage and training allocates histogram/native workspaces, so memory may grow substantially with rows/features and is not guaranteed to remain bounded by the Sequence cache.
- **XGBoost**: `DataIter` with `ExtMemQuantileDMatrix` (histogram method, external memory).
- **Linear**: `SGDClassifier`/`SGDRegressor` with `partial_fit`, incremental scaling, hashing or frequency encoding.
- **Evaluation**: batch scoring; ROC-AUC/PR-AUC from predictions written to Parquet and computed in DuckDB, or streaming histogram estimates.
- Fixed shard order and seeds keep runs deterministic where the library allows.
- Results can differ slightly from in-memory runs; the ledger records the mode and any comparison on a held-out slice.

M4 Part 1 provides the shard writer and `BatchSource`; Part 2 adds an explicit
approved plan mode for binary `SGDClassifier(loss="log_loss")` and
`SGDRegressor(loss="squared_error")`. The CLI command
`glassbox data shard DATASET_PREFIX --output DIR` shards all rows from a
registered dataset. Split-aware callers pass existing row indices and split
identity; the writer never recomputes a split. Generated `training.py` receives
verified train/validation shard sources and performs incremental fitting itself.
It fits mean imputation, standard scaling and missingness indicators using a
training-only streaming statistics pass, then repeats deterministic ordered
`partial_fit` passes. Numeric and boolean sources are supported; categorical,
datetime, median/quantile, M3 transformations/cleaning and test-time fitting
are rejected explicitly. Validation is batched; OOC successive halving is
available only through its named approved search space below.
the current exact metric path retains bounded validation predictions/scores
after admission rather than claiming streaming ROC-AUC/AP. The approved frozen
state is packaged for raw-input inference without experiment-home access.

The initial supported planner route is selected explicitly with an approved
plan (`glassbox plan ... --model sgd_classifier|sgd_regressor --output-yaml
PATH`); an in-memory plan cannot silently switch modes. See [M4 Part 2](milestones/M4.md)
for supported configuration, metric memory estimates, and reference evidence.
The explicit OOC plan contains only the selected SGD model; Glassbox does not
add the in-memory Dummy baseline to this bounded workflow. Comparison metadata
labels the absence of a baseline rather than implying one was measured.
The byte cap is checked against decoded Arrow batches and is not a hard RSS
guarantee; the existing watchdog remains necessary. Ordered passes deliberately
do not shuffle rows, and their results need not equal ordinary sklearn `.fit()`.

### Explicit out-of-core LightGBM (M4 Part 3)

Select this backend explicitly while drafting the approved plan:

```text
glassbox plan DATASET_PREFIX --target TARGET --model lightgbm --out-of-core \\
  --memory-gb 2 --threads 1 --output-yaml PLAN.yaml
glassbox plan-validate PLAN.yaml
glassbox plan-approve PLAN.yaml
glassbox run --plan PLAN.yaml
```

The generated `training.py` uses the existing split identities to publish
verified train and validation shard collections, then constructs LightGBM
Datasets from the public `Sequence` input interface. `ShardSequence` resolves
global row positions against the ordered manifest row-group index and reads
projected Parquet row groups through a deterministic LRU with explicit cache,
batch, and row-group byte caps. LightGBM 4.7.0 was observed to require integer
rows for sampling and contiguous slice reads for construction; returned arrays
are `float64`, as its Sequence sampling implementation expects. Labels are
scanned in source order and train/validation vectors are aligned to their
corresponding manifest rows.

The approved initial subset accepts numeric and boolean predictors,
binary-classification or regression tasks, the existing training-only mean
imputation/optional standard scale/missingness indicator state, and a bounded
explicit LightGBM parameter set. It rejects multiclass, categorical/datetime
features, unsupported M3 cleaning or feature operations, early stopping,
custom objectives, GPU options, and unrecognized parameter fields. OOC
successive halving is available only through `lightgbm_v1` below. It does not
fall back to in-memory LightGBM.

Resource admission estimates cache and row-group temporaries, native training
and validation Dataset storage, histogram workspace, validation arrays, and a
native/runtime margin before fitting. Estimates are checked against 70% of the
configured budget; this does not reserve physical RAM or bound all native
LightGBM allocations. The existing process-tree watchdog remains active and
observed RSS must be reported separately. Validation predictions are batched,
while exact ROC-AUC/AP and other metrics retain bounded vectors admitted under
the plan's score-memory limit. Packages contain the LightGBM version, approved
parameters, frozen preprocessing state and generated source. Raw-input package
prediction applies frozen preprocessing and invokes the packaged model without
experiment-home access.

This path establishes deterministic small-fixture behavior, not strict
out-of-core LightGBM training or the M4 2M-row exit criterion. See
[M4 Part 3](milestones/M4.md) and the measured
[10K benchmark](benchmarks.md#m4-part-3-lightgbm-sequence).

### Approval-bound out-of-core successive halving (M4 Part 7)

The existing generated `search.py` coordinator supports explicitly approved
out-of-core SGD, LightGBM, and XGBoost searches for binary classification and
regression. Draft a search using the existing plan lifecycle:

```text
glassbox plan DATASET_PREFIX --target TARGET --model xgboost \
  --training-mode out_of_core --search --search-max-candidates 4 \
  --search-max-rounds 3 --search-initial-fraction 0.05 \
  --search-reduction-factor 4 --memory-gb 2 --threads 1 \
  --output-yaml PLAN.yaml
glassbox plan-validate PLAN.yaml
glassbox plan-approve PLAN.yaml
glassbox run --plan PLAN.yaml
```

`--search` requires one explicitly selected OOC model and `--output-yaml`.
The plan hash binds the dataset/schema, resolved split and mode, preprocessing,
fixed parameter-space ID, seed, maximum candidates and rungs, per-rung budget
schedule, memory/thread/time budget, selection metric, and lexical candidate-ID
tie policy. Candidate count is capped at four and rung count at eight. Search
does not accept arbitrary Python spaces, multiclass, GPU, custom objectives,
unsupported preprocessing, or parallel trials.

The fixed grids are: `sgd_v1` varies `alpha`, `penalty`, `learning_rate`, and
`eta0`; `lightgbm_v1` varies `num_leaves`, `learning_rate`, and
`min_child_samples`; `xgboost_v1` varies `max_depth`, `eta`, and
`min_child_weight`. The approved model config supplies the maximum SGD epochs
or boosting rounds. Successive-halving fractions allocate increasing budgets
up to those maxima. Each rung uses the complete same approved training
partition; later rungs spend more optimizer passes or boosting rounds, not more
rows. Promoted trials regenerate their scripts and fit from scratch; model
checkpoints and preprocessing state are never reused.

Each candidate/rung executes an isolated generated `training.py`, fits fresh
preprocessing on train shards only, transforms validation with that state, and
records verified shard identities, parameters, budget, config hash, runtime,
resource estimate, measured process-tree peak where available, metric, and
failure/promotion outcome. Selection supports ROC-AUC, average precision, and
log loss for binary tasks, plus RMSE, MAE, and R² for regression. Metric
direction and candidate-ID lexical tie-breaking are deterministic. The test
lockbox remains unopened until a winner has been selected. The package omits
workspace shard paths; isolated `search.py` replay accepts external verified
train and validation shard directories.

The coordinator applies the existing 70%-of-budget estimate, trial watchdog,
and total plan time limit at each rung. XGBoost also admits against its approved
cache-byte limit and current scratch availability; cache directories are
isolated and removed per trial. Resource checks can reject a trial but cannot
change the approved grid, schedule, or training mode. A resource failure is
recorded as a skip and is never ranked as a poor score. LightGBM Dataset and
XGBoost native-memory estimates remain estimates, not hard RAM guarantees.

## Successive halving

`SearchSpec` freezes the strategy and its controls in the experiment
configuration. Successive halving derives nested deterministic training
subsets from the same train partition, holds validation fixed, fits new
preprocessing independently at every candidate and rung, ranks by the
repository's task selection metric, and uses model name as the deterministic
tie-break. Search decisions, estimates, observed metrics and failures are
recorded in experiment metadata and the Decision Ledger. The dummy baseline is
retained as a reference candidate. Candidates that fail or exceed the
remaining time/resource envelope do not prevent eligible candidates from
continuing. The winner is selected on validation; only that winner's final test
evaluation claims the one-use lockbox.

The measured local benchmark used 10% initial fraction, reduction factor 2 and
3 rounds, producing nested 10%, 20% and 100% training fractions. The search
coordinator currently lives in the experiment orchestrator and launches each
candidate/rung through its generated `training.py`; the generated script is
the only code that fits and evaluates a candidate, but does not itself
coordinate all candidate processes. Full multi-candidate coordinator replay
as one standalone artifact remains an integration limitation. Search round
estimates are checked against the 70%-of-budget planner cap; process-tree
monitoring and the existing 85% watchdog remain enabled.

Random Forest and HistGradientBoosting candidates are resource bounded by
their trainer parameters and conservative memory estimates. Search does not
claim calibrated memory guarantees for these new families until larger
measurements exist. See [benchmarks](benchmarks.md) for local results and the
observed dummy-estimator overestimate.

## Split and evaluation hygiene

- Random and stratified remain the backward-compatible default. Select another
  strategy explicitly with `glassbox plan/run --split-strategy temporal
  --timestamp-column issue_d [--temporal-gap-seconds 86400]` or
  `--split-strategy group --group-column customer_id`. A date column alone does
  not establish a temporal evaluation.
- Temporal partitions sort deterministically, keep identical timestamps
  together, reject null/invalid values, normalize aware values to UTC, and
  leave naive values timezone-naive. Mixed aware/naive values are rejected. The
  optional gap is an embargo before each later partition; omitted row count is
  in run metadata. Fewer than three distinct timestamps or an empty partition
  after embargo is an explicit error.
- Group partitions deterministically keep an entity in one partition and
  approximate requested row fractions. Missing IDs and fewer than three groups
  are explicit errors. Group splitting does not promise class stratification.
  Combined temporal and group constraints are currently rejected explicitly.
- The selected `SplitSpec` is frozen into each experiment configuration.
  Generated training and final test evaluation embed the shared implementation,
  apply the same label filtering and split inputs, and record a digest of the
  dataset identity, split spec, and partition indices. The test lockbox stays
  unopened during selection and is evaluated once.
- Preprocessing is fitted on train only. Selection uses validation. The test
  set is evaluated once.
- Classification threshold is tuned on validation. Imbalanced targets default to PR-AUC and F1.
- Final report includes bootstrap confidence intervals.
- A dummy baseline and a simple linear baseline always run first.

## M1 problem detection and split implementation

`ProblemSpec` and `SplitSpec` are frozen, JSON-serializable configuration objects;
they contain choices and thresholds, never fitted values. Problem detection
requires the requested target to have the `TARGET` role, rejects all-null or
constant targets and targets with more than 50% nulls, and requires at least 10
rows in every class. Two-valued targets are binary; strings/booleans with 3-50
classes are multiclass; integer targets with 3-20 values are multiclass with a
review warning, while larger integer targets and float/decimal targets are
regression. String targets above 50 levels are unsupported. Binary problems use
average precision below a 20% minority share and ROC-AUC otherwise; multiclass
uses macro F1 and regression uses RMSE.

The split core is a pure NumPy/scikit-learn function. Classification defaults to
stratified 60/20/20; regression uses random splitting because quantile
stratification is not implemented. If a class cannot meet the minimum size in
each partition, the split falls back to random and records the reason. M2 Part 3
adds explicit temporal and group strategies; neither is a fallback from random
or stratified mode. The test indices are held by a run-scoped `TestSet`; its
accessor exposes them once, preventing repeated test evaluation.

For classification, `ProblemSpec.classes` is the sorted string form of the
observed non-null labels. Generated and in-process trainer paths encode these
classes as integer indices before splitting and fitting, and decode model
predictions to original class values for user-facing output. This keeps
LightGBM compatible with string, Unicode, boolean and non-contiguous integer
labels without embedding labels in generated Python source.

## Metrics

Classification: accuracy, precision, recall, F1, ROC-AUC, PR-AUC, confusion matrix. Regression: MAE, MSE, RMSE, R2, MAPE where appropriate. Inappropriate metrics are not reported.

## Tracking

Each run gets `EXP-YYYY-NNNNN` and records dataset id/hash, code version, config, hyperparameters, features, preprocessing, training time, CPU and memory, metrics and artifact location.

## M2 Part 4: generated successive-halving search

For a successive-halving experiment, the generated `source/search.py` is the
coordinator Glassbox executes. It reads the frozen `source/search-plan.json`,
launches each rung's generated `training.py`, ranks candidates on the same
validation partition with the task's configured selection metric, and performs
the selected candidate's one-use final test evaluation through its generated
`evaluation.py`. The package retains the candidate scripts, plan, replayed
search result, and experiment-level Decision Ledger records. No absolute
dataset path is embedded; replay requires the external Parquet file whose
dataset and schema fingerprints are in the plan.

Replay a search package with:

```text
python source/search.py --data PATH --out OUTPUT --memory-gb GB --time-minutes MINUTES --threads N
```

Candidate subsets are nested deterministic prefixes; preprocessing is fitted
independently on each candidate/rung's training rows. Candidate validation rows
remain fixed, and test rows are opened only once after a winner is selected.
Reproducibility checks compare rung decisions, subset identities, bootstrap
validation metrics, selected model, final test metrics and prediction output.
Floating-point artifacts may vary by numerical-library/platform versions; the
fixture replay currently compares exact values on the same environment.

Candidate outcomes use `FAILED`, `TIMED_OUT`, `SKIPPED_RESOURCE`, and
`CANCELLED` states. Failed candidates are excluded from promotion while other
successful candidates continue. Missing/non-finite metrics are categorized as
`CORRUPT_OUTPUT`; if all candidates fail, the coordinator writes the structured
round results before returning an actionable experiment failure. Timeout and
85%-of-budget watchdog events kill and reap the candidate process tree. The
70% estimate gate remains enabled. Hash verification is performed once per
search execution and later candidate scripts receive the verified-hash skip
flag; direct `training.py` execution still verifies by default.

The Dummy model estimate was conservatively high in the prior 10K/50K/100K
matrix (376.9–380.6 million bytes estimated versus 170.4–177.8 MiB measured
candidate-process RSS). Those runner measurements report `hash_check` as
`skipped_by_runner`, while the estimate includes generic featureless
preprocessing overhead. On the same 3K replay fixture and 900-row Dummy rung,
the standalone worker that verified the dataset peaked at 188.30 MiB; the
original run's worker, which reused the runner's verified hash, peaked at
172.25 MiB. The measured hash-phase difference was 16.05 MiB, and the
hash-verified worker still peaked 1.91x below its 359.16 MiB estimate. This
small measurement is insufficient to lower memory safety limits or extrapolate
the estimate at scale. Reports therefore mark shared-hash worker comparisons
as phase-mismatched rather than treating them as calibration passes.

## Offline experiment reports

Render an experiment report from persisted metadata and the generated package:

```text
glassbox report --experiment EXP-2026-00001 --output experiment-report.html
```

If the package directory is unavailable, the report uses metadata rows and the
Decision Ledger and marks package-only fields as unavailable. The renderer reads
metrics, comparison, configuration, environment, feature metadata, search
results, manifest entries, requirements, and Ledger JSON; it never imports
`training.py`, `search.py`, or prediction code and never opens the source
dataset. Test metrics appear only when the package recorded the one-use final
evaluation. Validation and test metrics are labeled separately, and bootstrap
intervals are displayed only when the generated evaluation recorded them.

For `--experiment`, package manifest status reflects verification performed by
the CLI; `--evidence <package-directory>` reports manifest presence without
hashing package files. A generated package is not described as replay verified
unless an actual replay result is present in evidence. `--output` refuses to
replace an existing report; pass `--force` to replace it. Report evidence and
output identities are printed as SHA-256 values. See
[eda.md](eda.md#offline-html-reports) for evidence schema, offline and security
boundaries, and measured rendering costs.

## Reviewable plans and approval

`glassbox plan ... --output-yaml PATH` exports the existing planner's frozen
candidate configurations as a versioned YAML document backed by the canonical
`ExperimentConfig` models. The document records the registered dataset
reference, data and schema fingerprints, columns, pending approval, planner
decisions with Decision Ledger references, suggested and active configurations,
features, preprocessing, split, model/search settings, seeds, and resource
budget. This does not create a parallel experiment configuration type.

At the top level, the document contains `schema_version`, `dataset`,
`configurations`, `suggested_configurations`, compact `decisions`, explicit
`overrides`, and `approval`. Each candidate configuration uses the existing
JSON-safe model field names. For example, a split decision can be reviewed in
both planned candidates with one `--field split.strategy` override.

Review the file, apply explicit edits with
`glassbox plan-override PATH --field FIELD --value JSON --reason TEXT`, run
`glassbox plan-validate PATH`, and approve with `glassbox plan-approve PATH`.
Shared execution fields such as `split.strategy`, `search.max_rounds`, and
`budget.memory_gb` update every planned candidate atomically. Candidate-specific
fields use paths such as `configurations.logistic.model.params.max_iter`.
Accepted overrides are typed by reparsing the canonical model, recorded with
previous and new values, and appended to the Decision Ledger. Any override
returns approval to `pending`. Unknown columns, target-as-feature, unsupported
models/encodings, malformed split/search/resource values, unknown fields, and
unrecorded YAML edits are rejected.

The canonical SHA-256 identity covers the schema version, registered dataset
and schema fingerprints, and every serialized candidate `ExperimentConfig`.
It excludes review text and approval state because these do not alter
execution. Approval stores the executable hash and a deterministic approval
identity. An executable edit or changed dataset identity makes the binding
stale. This is an integrity check only, not a digital signature or proof of
approver identity. Safe YAML parsing rejects duplicate keys, aliases, custom
tags, unknown fields, unsupported values, non-finite numbers, and oversized
files.

`glassbox run --plan PATH` accepts no competing execution settings. Before the
generated training subprocess starts it checks approval, resolves the
registered data reference and schema, checks the target and code revision, and
rechecks candidate/resource eligibility. It does not choose a new split, resize
the training sample, or substitute candidates. If resource feasibility changes,
execution stops and requires a revised, reapproved plan. `metadata/plan.json`
stores plan/approval identities, overrides, resolved configurations and hashes,
and the executed winner config hash; the package manifest covers this file. The
offline HTML report displays this evidence but does not enforce approval.

Existing `glassbox run DATASET --target TARGET` remains a supported legacy
ungated flow. It retains its usual resource controls and generated training
scripts, but human approval applies only when `--plan` is supplied. Example:

```text
glassbox plan <dataset-prefix> --target churn --family linear --output-yaml plan.yaml
glassbox plan-validate plan.yaml
glassbox plan-override plan.yaml --field split.strategy --value '"random"' --reason "Reviewed split choice"
glassbox plan-approve plan.yaml
glassbox run --plan plan.yaml
```

The measured 5,000-row integration/replay workflow, its process-tree RSS and
the separate search run are recorded in the ignored
`benchmarks/results/audit/m2-reliability.json` and summarized in
`docs/benchmarks.md`. This small fixture is not a large-data resource
calibration.

## Advisory feature selection (M3 Part 3)

`glassbox.features.select_features` is a diagnostics utility, not a trainer or
preprocessor. It requires the training matrix and labels explicitly, preserves
the supplied feature order/lineage, and does not access a test lockbox. It
offers variance checks, bounded Pearson redundancy, and training-only
univariate association. Optional permutation importance uses an already-fitted
estimator; validation use is marked diagnostic and never changes the automatic
recommendation field. The selection artifact is ledgered but does not alter
the approved candidate configuration or generated `training.py`/`search.py`.

This separation preserves M2 training behavior. Generated model packages do
not yet consume selection recommendations; a future plan/approval integration
must explicitly review and freeze any selected feature set before generated
preprocessing changes.

## Reusable EDA presets

`glassbox eda --preset quick|thorough|PATH.yaml` resolves analyzer settings only;
it does not train, edit an experiment plan, or approve a plan. Presets are
versioned, safely parsed configurations with strict field validation. Explicit
EDA CLI options take precedence and the resolved values and stable preset
identity are stored with analyzer evidence and a Ledger entry. Preset budgets
flow through the existing `ResourceBudget`, planner and watchdog behavior.
See [EDA presets](eda.md#running-analyzers) for supported bounds and examples.

Experiment presets are resolved by `glassbox plan` before normal capability,
preprocessing, resource, search, and mode checks. CLI values override preset
values, and the resolved preset ID/schema/content hash/values/overrides enter
each candidate's approval identity and Decision Ledger evidence. The generated
script uses the frozen plan, not the preset file. Built-ins and custom schema
are documented in [experiment presets](presets-and-pickle.md#experiment-presets).

## Optional fitted-model pickle export

`glassbox export-pkl` first verifies the canonical package manifest and only
supports backend/configuration combinations for which its prediction adapter
preserves frozen preprocessing. Current tested support is sklearn estimator
pipelines in memory and SGD in memory or out of core. LightGBM/XGBoost native
models are explicitly rejected; a plugin must opt in to `joblib` serialization
and still requires its recorded distribution at load time. The output is a
single pickle plus a JSON SHA-256 sidecar; `glassbox verify-pkl` only hashes and
parses JSON and never deserializes. Pickle loading is executable and must be
limited to trusted artifacts. The canonical package remains required for
Glassbox T1/T2/T3 verification. See
[the export contract](presets-and-pickle.md#optional-pkl-export).

## Approved feature engineering (M3 Part 4)

`feature_engineering` is an optional, strict version-1 field on experiment
configuration. It participates in approval identity. Feature source columns
must be included predictors and cannot be the target or an excluded source.
Existing plans without this field retain their original identity and use the
existing generated preprocessing behavior.

When enabled through an approved plan, generated `training.py` fits the
versioned Part 2 `FeaturePipeline` from its exact training subset. It then
fits the legacy sklearn preprocessor only on the other configured columns,
combines both outputs and validates the exact ordered explicit retained-output
list. Neither the host orchestrator nor plan approval fits transforms. The
same generated script owns fitting, model training and validation. Test
evaluation remains governed by the one-use lockbox workflow.

Generated `search.py` invokes the candidate/rung generated `training.py` with
that rung's nested training sample. Each rung has an independent transform
fit and state; fitted state is not shared across candidate rounds. Validation
is transformed with each frozen state but does not alter it. The final winner
package uses the selected candidate's terminal-rung model/state and records
both partition and training-subset identities.

Packages include vendored Part 2 source modules, the approved transform spec,
integrity-checked plain JSON fitted state, output schema, lineage, and
requirements. `predict.py` accepts raw rows and runs frozen transformation,
explicit output selection, and estimator prediction. State JSON is safe to
load; estimator joblib remains trusted executable data under the existing
package model-artifact policy. Reports display the approved config and
generated-run state only when recorded.

Only explicit selection (Mode A) is supported. Part 3 statistical selection
artifacts stay advisory; an executable training-only selection policy (Mode B)
is deferred. Legacy ungated `glassbox run DATASET` is preserved and does not
claim approval-gate protection or accept feature-engineering settings. See
[feature engineering](feature-engineering.md) for plan examples, resource
limits and measured replay scope.

## Approved cleaning and feature utility (M3 Part 5)

An optional strict cleaning configuration is approval-bound with the rest of
`ExperimentConfig`. Generated `training.py` fits numeric or categorical
imputation values from only its current training subset, applies explicit
invalid/infinity/bounds policies, then fits the approved feature transforms.
Validation and prediction use frozen state. Generated successive-halving
candidates/rungs fit independent cleaning states on their exact nested sample;
the orchestrator verifies and records those identities. Row-changing
deduplication is unsupported, so no labels or split identities are silently
reordered.

`glassbox features evaluate` derives a baseline arm by removing only cleaning
and Part 4 feature engineering from one approved non-dummy model config. Both
arms execute generated `training.py`, use matching dataset/schema and split
identities, and compare the approved primary validation metric. The command
does not run the final test evaluator. Per-arm failures, metrics, fit/predict
times, peak process-tree RSS, feature count and package size are saved to a
versioned integrity-hashed JSON artifact and written to the Ledger. The
synthetic 5K result is recorded in [benchmarks.md](benchmarks.md#m3-part-5-cleaning-export-and-utility);
one fixture is not a significance test.

`glassbox features export` applies the package's frozen cleaning and
preprocessing to Parquet batches, exports no labels, and atomically publishes
an integrity manifest. Dense output is batched Parquet. Sparse output is a
memory-capped assembled CSR NPZ, not an out-of-core path. The existing
trusted-joblib package boundary still applies.

## Partition contamination diagnostics (M3 Part 5.1)

`glassbox features audit-partitions` compares selected predictor rows across
caller-supplied fixed partitions. It is separate from model training and
selection: no labels are accepted as fingerprint input, no duplicate is
removed, and the command records but does not recompute split identities. The
versioned integrity artifact reports exact feature-value repeats, which are
only possible overlap evidence and do not establish record identity or
causality. Full-record comparisons involving test labels are not performed.
The default 100,000-row, 200-column, 256-MiB canonical-fingerprint caps may
produce an explicit skipped result; estimates are admission screens and not
physical-memory reservations.

### M3 Part 5.2 adversarial verification

On clean Windows commit `26b44e698fdd3075b018b2d6327427c0081c38d4`, a fixed
seed-512 5K lifecycle exercised approved generated training/search, package
inference, export, utility, contamination audit and isolated replay. Serialized
cleaning and feature state was checked against independent training-subset
statistics; each search rung's own subset and representative medians were
inspected. The fixture also confirms held-out category and missing-value
patterns do not change the fitted schema. Full measurements and exact test
command are in [benchmarks.md](benchmarks.md#m3-part-52-adversarial-lifecycle).

The validation comparison measured ROC-AUC 0.865471 baseline and 0.866055
engineered (delta +0.000584) for that fixture only. This is not a significance
test, does not select a plan, and did not inspect test labels. The run is not a
large-scale resource guarantee. The final suite was 454 passed, 2 skipped in
558.79 seconds; its process-tree peak RSS was 1,213.53 MiB, distinct from the
single lifecycle's 535.41 MiB.
