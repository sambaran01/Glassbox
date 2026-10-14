# Cleaning and Feature Engineering

## Cleaning (`glassbox clean`)

Produces a **cleaned dataset** (Parquet or CSV) plus a cleaning log. All steps are optional, non-destructive and ledgered.

- Fix types; standardize missing tokens (`NA`, `null`, `-`, empty)
- Trim and normalize strings; parse dates
- Drop exact duplicates, constant and identifier columns (each optional)
- Outliers untouched unless the user opts in

## Feature discovery (`glassbox features discover`)

M3 Part 1 adds a review-only recommendation stage. It reads a saved `AnalysisBundle`
and registered schema identity; it does not read dataset rows, rerun analyzers,
fit transforms, train models, or edit an approved plan. Every candidate is
ledgered and returned in a deterministic, versioned
`feature_recommendations.json` artifact. Candidates are hypotheses, not measured
model improvements.

```text
glassbox eda DATASET_PREFIX --target TARGET --analyzers all \
  --save-evidence eda-evidence.json
glassbox features discover DATASET_PREFIX \
  --evidence eda-evidence.json --output feature_recommendations.json
```

The evidence file must match the registered dataset and schema fingerprints.
It is limited to 20 MiB. Existing output files are never overwritten. The
artifact includes evidence references, dataset-wide/exploratory provenance,
confidence, review state, leakage inheritance, estimated cost, dimensionality,
and a content identity. It is a standalone JSON file and does not mutate a
package manifest or approved plan.

Candidates include numeric log/signed-log, scale, quantile, clipping, bounded
binning, missingness and provisional quadratic terms; bounded one-hot,
frequency, rare-level and hashing suggestions; datetime calendar and cyclical
month parts; and capped numeric product/difference interactions. Arbitrary
categories are never assigned ordinal meaning. High-cardinality fields and
identifier-like roles remain reviewable. The default caps consider at most 500
sorted columns, retain at most 100 recommendations, permit at most 10
interaction candidates and 1,000 combined proposed output features, and cap
additional estimated memory at the lesser of 256 MiB and 10% of the configured
memory budget. Recommendations over width, memory or estimated time limits are
returned as rejected with a reason.

## Explicit train-fitted transformations (M3 Part 2)

Feature discovery remains advisory. To execute transformations explicitly,
create a strict version-1 JSON `TransformSpec` and provide separate Parquet
partition files. The operation list is deterministic and rejects duplicate
IDs/output names, undeclared operations or parameters, missing sources,
target sources and excluded sources.

```json
{
  "schema_version": 1,
  "target": "churn",
  "excluded_columns": ["post_outcome_value"],
  "dataset_fingerprint": "<optional registered fingerprint>",
  "schema_fingerprint": "<optional registered schema fingerprint>",
  "split_identity": "<optional existing partition identity>",
  "operations": [
    {"operation_id": "income_scale", "type": "robust_scale", "sources": ["income"]},
    {"operation_id": "region_ohe", "type": "one_hot", "sources": ["region"], "params": {"max_categories": 30}},
    {"operation_id": "signup_month", "type": "datetime_parts", "sources": ["signup_date"], "params": {"parts": ["month", "month_sin"]}}
  ]
}
```

```text
glassbox features transform --spec transforms.json --train train.parquet \
  --validation validation.parquet --test test.parquet --output transformed/
```

Only declared source columns are projected from the explicit partitions. The
training partition alone fits scaling, quantile thresholds, bin edges, and
categorical maps. Transform is immutable; a fitted instance cannot be fit
again. Missing numeric values propagate as NaN; datetime invalid values are
coerced to missing by default. No timezone is inferred. One-hot and hashing
produce CSR output by default; CLI stores sparse matrices as NPZ and dense
outputs as Parquet. `fitted_state.json` contains versioned plain JSON, fitted
parameters, output order, lineage and a SHA-256 integrity hash; restoration
does not deserialize pickle or joblib.

The budget guard estimates transformation output and temporary memory against
70% of configured memory. The CLI additionally preflights explicit Parquet
partition sizes before materialization. These are conservative estimates, not
hard memory reservations. Direct Python callers must supply already-bounded
partition frames. The M2 generated-training preprocessing path remains the
compatibility path when feature engineering is absent. M3 Part 4 adds an
opt-in approved-plan path; it does not automatically apply discovery or
selection recommendations.

Ranking exposes its factors and a simple score: evidence strength plus benefit
hypothesis strength minus leakage, memory and width penalties. The confidence
is heuristic. Current EDA evidence is dataset-wide; therefore recommendations
are explicitly exploratory and no learned statistic is fitted. Any later
execution must fit thresholds, category maps and scalers on training rows only.
Leakage analyzer warnings propagate to derived candidates and require review;
existing excluded/target columns cannot re-enter as predictors. Datetime
availability, timezone context and high-risk choices require human review.
Elapsed time, timestamp intervals, ratios, semantic ordinal encodings, and
target encoding are not recommended without additional explicit semantics or
zero-denominator and train-only policies.

## Approved generated feature engineering (M3 Part 4)

An optional `feature_engineering` object in each non-dummy `ExperimentConfig`
is included in the canonical approved-plan hash. Existing plans without the
object preserve their earlier canonical identity and training behavior. Plans
must be explicitly overridden, validated and reapproved before they can
execute a transform.

```json
{
  "schema_version": 1,
  "transformations": {
    "schema_version": 1,
    "target": "churn",
    "operations": [
      {"operation_id": "income_scale", "type": "standard_scale", "sources": ["income"]}
    ]
  },
  "selection": {
    "mode": "explicit",
    "retained_features": ["income__standard_scale"]
  },
  "provenance": {
    "recommendation_ids": [],
    "manual_modifications": ["Reviewed explicit income scaling"]
  }
}
```

Feature configuration is applied as a whole-configuration override, for
example:

```text
glassbox plan-override plan.yaml \
  --field configurations.logistic.feature_engineering \
  --value '{"schema_version":1,"transformations":{"schema_version":1,"target":"churn","operations":[{"operation_id":"income_scale","type":"standard_scale","sources":["income"]}]},"selection":{"mode":"explicit","retained_features":["income__standard_scale"]}}' \
  --reason "Reviewed the explicit transform and retained output"
glassbox plan-validate plan.yaml
glassbox plan-approve plan.yaml
glassbox run --plan plan.yaml
```

The approved plan validator rejects target/excluded/unapproved source columns,
invalid transformation specs, and inconsistent dataset/schema provenance.
Generated `training.py` performs the fit itself on only its selected training
rows. It fits the existing legacy preprocessor only on remaining raw columns,
then combines those outputs with approved Part 2 outputs. Exact explicit
retained names are checked after training-only fitting, because one-hot
vocabulary can be data-dependent. Unknown categories follow the transform
spec's policy. No advisory recommendation is imported or executed implicitly.

During successive halving, each candidate and rung fits a new feature pipeline
on that rung's nested training subset. The same validation partition is only
transformed with frozen state. Fitted-state identity includes learned
parameters; subset identity is separately recorded even when a stateless
operation produces equal fitted state across rungs. The selected terminal
candidate state is packaged; there is no hidden final refit.

The package contains the approved transformation configuration, vendored
versioned transform modules, `metadata/feature-engineering.json` with a
bounded integrity-hashed fitted state and lineage, and the model. Package
prediction accepts raw columns, restores safe JSON transform state without
pickle, applies frozen output ordering/selection, then calls the estimator.
The estimator remains a trusted `joblib` artifact, as in legacy packages.
`requirements.txt` declares Pydantic and SciPy for feature-enabled packages;
the package does not need Glassbox's experiment database.

Part 4 supports **explicit selection (Mode A)** only. Training-only variance or
statistical selection as an executable plan policy (Mode B) is deferred;
Part 3 recommendations remain advisory. A report shows executed state only
when the generated run recorded it. Legacy ungated `glassbox run DATASET`
remains available and does not accept feature-engineering configuration; the
plan approval path is the gated workflow. Resource estimates include a
conservative transform matrix allowance but do not reserve RAM; the existing
70% planning threshold, per-home coordinator, and 85% watchdog remain active.

Verification on the measured 5,000-row Windows fixture exercised a reviewed
plan, two search rounds, raw-input package prediction, generated training and
search replay, report rendering, and manifest validation. This does not
calibrate large-data resource use or establish Lending Club behavior. Exact
measured details and dirty-tree provenance are in
[benchmarks.md](benchmarks.md#m3-part-4-approved-feature-integration).

The planned transformation families include:

| Step | Notes |
|---|---|
| Log / power transforms | for skewed numeric columns |
| Binning | quantile or fixed |
| Missing-value indicators | per column with meaningful missingness |
| Rare-category grouping | threshold-based |
| Frequency / count encoding | safe for high cardinality |
| Target encoding | future work; must use train-only out-of-fold fitting |
| Datetime parts and differences | year, month, weekday, hour, deltas |
| Ratios and top-K interactions | capped to protect memory |
| Selection | variance, mutual information, model importance |

## Outputs

- **Cleaned dataset**: same semantics as the input, fixed types and standardized missing values.
- **Model-ready dataset**: engineered and encoded features; written as Parquet shards when out-of-core.

## Preprocessing profiles by model family

| Family | Numeric | Categorical |
|---|---|---|
| Linear | median impute, scale | one-hot (low cardinality); frequency or hashing (high) |
| GBDT (LightGBM, XGBoost) | native NaN, no scaling | native categorical or ordinal codes |
| Random forest | median impute | ordinal codes |

All learned transforms are fitted on train only. Leakage probes rerun after feature engineering.

### Implemented M1 profiles

The current frozen `PreprocessingSpec` supports `linear` and `gbdt` families.
Linear numeric features use median imputation. Columns with absolute profiled
skewness above 2.0 or excess kurtosis above 10.0 use a train-fitted bounded
normal-score quantile transform. It fits on a deterministic subsample of at
most 100,000 training rows and uses at most 1,000 quantiles. Other numeric
columns use train-fitted mean/std standardization. The transform is applied
only to profiled heavy-tail candidates. The planner records the statistic and
value behind each choice in the `preprocessing` ledger stage. Boolean and
missing-indicator outputs remain bounded; datetime-derived parts and
high-cardinality frequency encodings use standard scaling. Missing indicators
are planned for columns above 5% nulls. Low-cardinality strings (at most 30
observed levels by default) use one-hot encoding with an explicit rare-level
minimum and `handle_unknown=ignore`; when the combined planned width reaches
1,000 outputs, one-hot values remain sparse CSR float32. High-cardinality
strings use smoothed frequency encoding fitted on training data. Date/time
columns yield year, month, day, weekday, hour, and days since the training
minimum, followed by train-fitted scaling for linear models.

The generated linear path fits each transformer group separately on the
training rows, avoiding sklearn's full throwaway `ColumnTransformer.fit`
result. Training transforms use 100,000-row batches and preallocated float32
storage (CSR float32 when sparse one-hot is planned), then release the raw
training frame before loading validation rows. Validation and test predictions
run the fitted preprocessing pipeline in bounded batches. All learned values
use training rows only.

The GBDT profile keeps numeric NaNs, stores categoricals as pandas `category`
with categories learned on train only, and maps unseen categories to missing.
High-cardinality categoricals at up to 5,000 levels use category dtype; larger
columns use frequency encoding. The planner excludes identifiers, constants,
near-constants, text, unknown roles and the target by default. These are
ledgered, and exclusions can be overridden where doing so does not put the
target among predictors. Leakage detection is deferred to M2; configured
`suspect_names` produce warning ledger entries.

The peak-RSS estimator is a calibrated component model. It includes the
process baseline, projected scan/setup residency, raw projected frame,
transformed storage, bounded transform scratch, trainer fit workspace, and a
safety margin for sampling gaps. The installed scikit-learn path retains
float32 LogisticRegression coefficients and training input; its estimate does
not assume a persistent float64 feature copy. Frozen `MemoryModel` factors are
validated against process-tree peaks at 100K, 500K, 1M and 2M rows. The guard
compares estimated peak RSS with 70% of the requested budget; out-of-core
preprocessing is deferred to M4. If the full training split does not fit, the
planner chooses the largest deterministic nested sample of at least 50,000
rows.

## Advisory feature selection (M3 Part 3)

Selection evaluates a transformed training matrix and its labels. It is
advisory evidence only: it never edits `plan.yaml`, changes a generated model
script, or drops columns. `SelectionConfig` is strict, frozen, version 1 JSON;
unknown fields and unsupported methods are rejected. Its canonical SHA-256
identity is included in the `feature_selection.json` artifact.

Example configuration:

```json
{
  "schema_version": 1,
  "near_constant_prevalence_threshold": 0.99,
  "binary_prevalence_threshold": 0.001,
  "redundancy_threshold": 0.95,
  "univariate_method": "mutual_information",
  "max_features": 500,
  "max_pairs": 10000,
  "max_samples": 10000,
  "non_finite_policy": "error",
  "random_seed": 42,
  "enable_permutation_importance": false
}
```

The default checks identify constant outputs, near-constant outputs whose
dominant training value reaches the configured 0.99 prevalence threshold, and
rare binary indicators below the configured minority-prevalence threshold.
Near-constant and low-prevalence features receive `review`; a constant feature
receives an advisory `remove` recommendation. Raw variance is only compared to
the explicit `variance_threshold` when it is greater than zero, because raw
variance is scale-dependent. Every result records the measured variance,
dominant-value prevalence, missing count under the explicit `error` or `zero`
non-finite policy, and source lineage.

Redundancy screening computes training-sample Pearson correlations for a
deterministic, schema-ordered set of pairs, capped by `max_pairs`. Exact copies,
negations, binary complements and other above-threshold correlations are
identified. The tie-break order is fewer inherited leakage warnings, fewer
non-finite source values, simpler/identity lineage, then stable input/name
order. A losing feature receives a review recommendation, never an automatic
drop; correlated features are not presumed interchangeable. Pair caps and
sample counts are written to the artifact.

Univariate association defaults to seeded mutual information. Classification
also supports ANOVA F (`f_score`) and nonnegative-feature chi-square (`chi2`);
regression supports mutual information and F-regression. Only training labels
are used. Sampling is deterministic, row indices are sorted after sampling,
and capped features are selected by stable name order while preserving matrix
order. Sparse matrices stay sparse for variance, correlation, F and chi-square.
Mutual information on sparse matrices uses an explicitly bounded dense view;
its estimated bytes and representation are recorded. Scores are association
evidence, not model accuracy, causal relevance, or multiplicity-adjusted
discoveries. Undefined values remain null.

Optional permutation importance requires an already-fitted estimator and is
off by default. The chosen training or validation partition, metric, positive
class, seed, baseline, repetitions and score drops are recorded. Validation
importance is labelled diagnostic and cannot alter any automatic
recommendation. There is no test-data parameter in the API. Binary metrics use
the configured `positive_class`, or the estimator's last class when omitted;
multiclass AP/ROC-AUC use macro one-vs-rest scoring. Model loading is not part
of this API; callers pass a trusted, already-fitted estimator.

Every evaluated output must have unique names and matching Part 2 lineage.
Target names and target-derived lineage are rejected; excluded sources remain
review-required and their association score is suppressed. Inherited leakage
warnings cannot be cleared by an association score. Feature and method
decisions are written to the existing Decision Ledger as advisory evidence.
The artifact includes dataset, transformation-state, config and partition
identities, rows available/evaluated, feature scores, redundancy groups,
skipped methods, resource estimates, Ledger run ID and a canonical integrity
hash. JSON restoration validates the strict schema and hash; it does not use
pickle.

The explicit CLI reads only its `--train` Parquet file, restores the fitted
state, projects its declared sources and the target, and requires the dataset
fingerprint and partition identity:

```text
glassbox features select --train train.parquet --state fitted_state.json \
  --config selection.json --target churn \
  --dataset-fingerprint SHA256 --partition-identity SPLIT_ID \
  --problem-type binary_classification --output feature_selection.json
```

The state must match the supplied dataset fingerprint and, when present, the
partition identity. The command does not read validation or test partitions,
does not refit transformations, and refuses to overwrite an existing artifact.
Programmatic callers may separately opt into validation-only permutation
diagnostics. Estimates enforce a 70% configured-memory ceiling and configured
time limit; they are conservative screening estimates, not hard RSS limits.

## Approved cleaning, frozen export, and utility comparison (M3 Part 5)

An approved experiment configuration may include a strict version-1 `cleaning`
object. It participates in the plan approval hash. Each column policy names its
source and kind (`numeric`, `categorical`, or `datetime`), an explicit
imputation policy, invalid/infinity policy, nullability, and optional numeric
bounds. Numeric mean/median and categorical most-frequent values are learned
from the generated script's training rows only. A learned statistic on an
all-null training column is rejected; use an explicit constant if that behavior
is intended. Target and excluded columns, unknown sources, cleaning on the
dummy candidate, and cleaning outside included/approved transformation sources
are rejected.

Cleaning preserves row identity and order. It does not remove rows or
deduplicate. Dataset-wide duplicate detection and cross-partition contamination
analysis remain unsupported. Numeric invalid values, infinities, and bound
violations require an explicit policy; no implicit clipping occurs. Datetime
strings require an explicit `datetime_format`; native datetime inputs remain
supported. Datetime imputation is not implemented. Missingness indicators
remain the responsibility of the approved feature transformation spec.

An approved plan can include a cleaning policy such as:

```yaml
configurations:
  logistic:
    cleaning:
      schema_version: 1
      columns:
        - column: amount
          kind: numeric
          imputation: numeric_median
          invalid: reject
          infinity: reject
          nullable: true
```

The generated `training.py` fits cleaning state on its exact training subset,
then fits feature transforms on the cleaned training rows. Validation, test,
prediction, replay, and each successive-halving candidate/rung use frozen
states; search subsets never share fitted cleaning statistics. The JSON state
is integrity checked and packaged beside the feature transformation state;
package prediction applies both to raw input without fitting. Model artifacts
remain trusted local `joblib` files under the established artifact trust
boundary.

Export applies a verified package's frozen cleaning, legacy preprocessing,
feature transforms, and selected schema without fitting or exporting labels:

```text
glassbox features export --package package/ --input scoring.parquet \
  --output transformed/ --chunk-rows 10000 --max-output-mb 512
glassbox report --experiment EXP-2026-00001 \
  --feature-export transformed/ --output report.html
```

Input must be Parquet and is bounded by a 2,000,000-row cap. Dense output is
written in batches to `features.parquet`; each row includes an explicit
zero-based `_glassbox_row_index`. Sparse output is stored as an assembled CSR
`features.npz` plus `sparse-schema.json`, with rows in input order. Sparse export
is memory-capped and is not out-of-core. The atomic export directory includes
`export-manifest.json` with package/input hashes, fitted-state hashes, selected
schema identity, names, lineage, dimensions, representation, file hash, and
timing. The CLI records export decisions in the Ledger. Existing destinations
are rejected.

For a controlled validation comparison, select a non-dummy candidate from an
approved plan that includes cleaning or feature engineering:

```text
glassbox features evaluate --plan approved-plan.yaml \
  --dataset registered.parquet --model logistic \
  --output feature_utility_comparison.json
glassbox report --experiment EXP-2026-00001 \
  --utility-comparison feature_utility_comparison.json \
  --feature-export transformed/ --output feature-report.html
```

The baseline is derived from the same model configuration by removing only the
approved cleaning and feature-engineering settings. Both generated training
scripts use the same fixed split, target, model parameters, seed, thread count,
and resource budget. Dataset and schema fingerprints are checked before either
arm starts. The comparison records validation metrics, fit/prediction/runtime,
peak process-tree RSS, feature count, package size, and partition identity. It
never invokes the final test evaluator. If an arm fails, its exact error is
kept; an unmatched split makes metric differences non-comparable. The artifact
is hash checked and both arms are recorded in the Decision Ledger. Only the
primary validation metric is used for the difference; no statistical
significance or general benefit is inferred from one comparison.

The clean-tree 5,000-row result is in
[docs/benchmarks.md](benchmarks.md#m3-part-5-cleaning-export-and-utility).
Mode B training-time selection is deferred. Recommendation import/apply is
available through the review workflow below; its operations remain advisory
until the resulting plan is explicitly approved.

## Partition contamination audit (M3 Part 5.1)

`glassbox features audit-partitions` compares exact predictor rows in the
existing train, validation and test Parquet files. The supplied split identity
and all three partition identities bind the audit to the caller's frozen split;
the command does not recompute or modify membership. Only columns listed in
`predictor-columns.json` are read, and the target is explicitly forbidden from
that list. Consequently, this is a predictor-only comparison and does not read
test labels.

Each selected row is encoded canonically and hashed with SHA-256. Hash digest
buckets retain canonical bytes and compare those bytes before counting a match,
so a digest collision is not treated as duplicate evidence. The version-1
`partition_contamination.json` reports within-partition repeated groups and
rows, cross-partition repeated predictor groups and affected rows, bounded
truncated digest examples, schema/split provenance, configured limits, runtime,
and integrity identity. It contains no raw predictor values. Exact repeated
predictor values show row-value overlap only; they do not prove record identity,
a leakage mechanism, or contaminated evaluation. Full-record comparison is
skipped because target/test labels are not part of the audit input. Findings
are advisory and ledgered; no rows or approved plans are changed.

The strict configuration defaults to 100,000 total rows, 200 columns, and
256 MiB for canonical fingerprint storage, and is further constrained by host
resource admission in the CLI. If a cap is exceeded, the artifact marks the
fingerprint check skipped and publishes no partial duplicate counts. Direct
Python callers already own their input DataFrames; resource checks cannot
control memory used before calling the audit. This is an in-memory bounded
diagnostic, not a dataset-wide scalable deduplication engine.

```text
glassbox features audit-partitions --train train.parquet \
  --validation validation.parquet --test test.parquet \
  --columns-json predictor-columns.json \
  --partition-identities-json partition-identities.json \
  --target churn --dataset-fingerprint <sha256> \
  --split-identity <sha256> --output partition_contamination.json
```

The Part 5 timing record is clarified in
[benchmarks.md](benchmarks.md#m3-part-5-cleaning-export-and-utility):
50.3975157 seconds was the externally sampled process-tree duration of one
pytest lifecycle test, not the full suite. The separate pytest summary was
437 passed, 2 skipped in 543.42 seconds; no full-suite process-tree RSS was
recorded.

## Part 5.2 adversarial lifecycle and datetime policy

The seed-512 5K lifecycle exercises the public CLI and generated execution with
missing/outlier numeric values, high-cardinality and held-out categories,
Unicode labels, mixed-offset and invalid datetimes, explicit exclusions,
duplicates, sparse/dense exports, contamination audit, utility comparison,
reports, and isolated replay. See the [acceptance audit](audits/m3-part5.2-acceptance.md)
for test names and coverage boundaries.

Cleaning of datetimes with an explicit `%z` offset normalizes instants to UTC.
Naive values remain naive; Glassbox does not infer a timezone from the host.
Invalid and missing values follow the approved cleaning policy. The lifecycle
independently checks fitted statistics against permitted training rows and
confirms validation/test-only categories and missingness do not expand the
fitted schema. These fixture results are functional evidence, not production
scale or generalization claims.

Export recovery only scavenges staging directories carrying valid Glassbox
ownership metadata under the per-home operation lock. A test terminates export
at a deterministic sparse-write barrier and verifies restart recovery. Ambiguous
stages are retained; existing published exports are not overwritten. Sparse
output remains capped assembled CSR, not streaming. Disk-full and POSIX
termination behavior remain unverified.

## Importing discovery recommendations into a plan

Discovery artifacts are advisory. Review them against the exact source EDA
bundle and registered dataset before selecting IDs to import:

```text
glassbox features recommendations list \
  --recommendations feature_recommendations.json \
  --evidence eda-evidence.json --plan plan.yaml
glassbox features recommendations import \
  --recommendations feature_recommendations.json \
  --evidence eda-evidence.json --plan plan.yaml \
  --select FR-0123456789abcdef --output plan.draft.yaml
glassbox plan-validate plan.draft.yaml
glassbox plan-approve plan.draft.yaml
glassbox run --plan plan.draft.yaml
```

`list` classifies each candidate as importable, needing parameters, unsupported,
or rejected, and prints its explanation, source columns, and expected output
schema. `import` requires an explicit comma-separated `--select`; empty
selection is an error. Parameterized mappings take a JSON object keyed by
recommendation ID through `--parameters-json`, for example
`{"FR-...":{"n_bins":8}}`. No import-all behavior exists.

The loader checks the versioned recommendation schema, canonical artifact hash,
registered dataset and schema fingerprints, exact source AnalysisBundle
identity, evidence references, source column inclusion/exclusion, and
transformation/source dtype compatibility. Supported mappings use existing
`TransformOperation` implementations only. Current direct mappings include
log1p/signed-log, standard/robust scaling, and missingness indicators. Clipping,
binning, categorical encoders, and datetime parts require explicit parameters
where their executable operation needs them. Unsupported interactions and
other discovery-only hypotheses remain visible in review output; no different
operation is substituted.

Import writes a separate pending plan file atomically and refuses to overwrite
an existing destination or the source plan. Existing configured operations,
cleaning rules, and candidate models are retained; conflicts and dynamic
one-hot outputs against an existing explicit output schema are rejected for
deliberate resolution. Accepted parameter choices are recorded as manual
modifications. The Decision Ledger records recommendation and AnalysisBundle
identities, selected IDs, operation specs, and evidence references. The plan's
canonical identity binds the imported operation settings and provenance. Any
later executable edit requires fresh approval. Recommendation JSON is never
read by generated training/search code: after approval, those scripts execute
only the explicit operations in the plan and package their fitted lineage.

Artifact hashes provide integrity checks, not authentication. Recommendations
do not prove benefit or absence of leakage. Advisory leakage warnings remain
visible for human review; explicitly excluded and target sources are rejected.
The generated training engine fits imported operations on permitted training
rows only. See the [final M3 acceptance audit](audits/m3-final-acceptance.md)
for verified scope and deferred limitations.
