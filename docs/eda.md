# Exploratory Data Analysis

Glassbox EDA is an analyzer layer on top of the existing `DataEngine`, profile,
classifier, planner, scheduler, result cache, and Decision Ledger. An analyzer
receives the immutable dataset reference, profile/classifier evidence, target,
explicit configuration, and resource budget. It returns a typed
`AnalysisResult`; it does not transform or rewrite source data. Analyzer
exceptions are isolated so other selected analyzers can finish.

## Running analyzers

The default remains the numerical and categorical M2 Part 1 pair. Choose all
registered analyzers, only one analyzer, or a comma-separated selection:

```text
glassbox eda <dataset-hash-prefix> --target churn --analyzers all --format json
glassbox eda <dataset-hash-prefix> --analyzers datetime
glassbox eda <dataset-hash-prefix> --target loan_status --analyzers target
glassbox eda <dataset-hash-prefix> --analyzers quality --sentinels-json '{"dti":["999"]}'
glassbox eda <dataset-hash-prefix> --analyzers correlation
glassbox eda <dataset-hash-prefix> --target loan_status --analyzers leakage --leakage-pattern 'last_*'
glassbox eda <dataset-hash-prefix> --target loan_status --analyzers leakage --leakage-pattern 'settlement_*'
glassbox plan <dataset-hash-prefix> --target churn --split-strategy temporal --timestamp-column issued
glassbox run <dataset-hash-prefix> --target churn --split-strategy group --group-column customer_id
```

Reusable version-1 analysis presets resolve analyzer selection, applicable
sample limits, association caps, leakage patterns/thresholds, quality
sentinels/thresholds, deterministic seed, and resource budget:

```text
glassbox eda <dataset-hash-prefix> --preset quick
glassbox eda <dataset-hash-prefix> --preset thorough --target churn
glassbox eda <dataset-hash-prefix> --preset custom-eda.yaml --memory-gb 2
```

`quick` selects numerical, categorical, and quality analysis with smaller
sampling and association caps. `thorough` selects all seven analyzers, larger
bounded samples/caps, and configured payment/settlement/recovery review
patterns; it still uses the selected resource budget and planner skip rules.
Custom YAML uses `schema_version: 1` and strict fields. Safe loading rejects
unknown keys, duplicate keys, aliases, Python tags, non-finite values, and
files over 64 KiB. `--analyzers`, resource flags, `--sentinels-json`, leakage
patterns and thresholds explicitly supplied on the command line override the
preset value. The resolved configuration, preset identity and schema version
are recorded in AnalysisBundle metadata and Ledger evidence; the preset never
approves a training plan. Exact streaming numerical/categorical summaries
remain exact; `sample_rows` controls the analyzers that already use bounded
samples and does not turn exact work into sampled work.

A custom preset can use the same typed settings:

```yaml
schema_version: 1
analyzers: [target, quality, correlation, leakage]
memory_gb: 2
threads: 1
time_minutes: 10
seed: 42
sample_rows: 10000
correlation_max_columns: 20
correlation_max_pairs: 80
sentinel_values:
  dti: [999]
leakage_patterns: ["last_*", "settlement_*"]
quality_high_missingness_pct: 0.6
```

`--sentinels-json` accepts an object mapping column names to lists of scalar
values. Sentinel values are counted separately from SQL nulls and ordinary
values; they are never replaced. Their JSON-typed value must match the stored
value type. For example, a numeric-looking column ingested as `VARCHAR` needs
the string sentinel `"999"`. The CLI includes this configuration in the
analysis cache key.

`--analyzers all` selects numerical, categorical, datetime, target, quality,
correlation, and leakage analyzers. If target detection fails, the target analyzer
returns a target-specific skip while unrelated analyzers continue. Target
problem type comes from the existing `detect_problem` implementation.

Leakage screening is review-only. It is capped at a deterministic 20K-row
sample, 30 candidate features, 100 levels per categorical feature, and 20
single-feature probes. Tier 1 combines target-derived names, configured
`--leakage-pattern` globs, identifier metadata, and timestamp metadata; names
are warnings, never proof. Tier 2 computes training-partition mutual
information and category purity (plus predictive missingness association).
Tier 3 fits depth-one single-feature trees on the sampled training partition
and evaluates only the validation partition against a baseline. Numeric
features remain numeric; categorical features use train-fitted one-hot values.
Tier timings, screened/probed counts, seed, and sample sizes are returned for
audit and benchmarking. No test rows
are read and no warning removes a feature. Use `glassbox run --exclude` to
apply and freeze an approved exclusion in generated preprocessing/config.
These bounded screens provide suspicion evidence, not confirmation of temporal
leakage; datetime features require prediction-time context review.
Configured name-pattern matches and target-derived names are prioritized within
the feature cap so requested audit fields are not displaced by ordinary
columns. If more configured matches exist than the cap permits, run focused
selections with narrower patterns; a name match remains review evidence, not
proof. Approved exclusions are applied only through the experiment's explicit
exclusion configuration and are recorded in its frozen preprocessing spec.
Every completed probe also records a deterministic split-identity digest for
the sample, train/validation positions, target, and seed.

## Target-aware split strategies

Random and stratified splitting remain the default. Temporal splits require an
explicit timestamp column and sort deterministically; equal timestamps remain
together at partition boundaries. Naive values stay naive, aware values are
normalized to UTC, and mixed aware/naive, null, or invalid values are rejected.
An optional gap is an embargo before each later partition and omitted rows are
recorded. Group splits require an explicit group column, reject missing group
IDs, and keep every group in exactly one partition while approximating the
requested fractions. Group assignment does not guarantee class stratification.
The combined temporal-plus-group constraint is rejected because this version
does not implement a bounded assignment that can guarantee both constraints.

The selected split is frozen into the experiment config. Generated training and
final evaluation use the shared splitter and the same target/split-column row
filter; partition identity is stored in run metadata. Preprocessing fits on the
training partition, model selection uses validation, and final evaluation
claims the test lockbox once. See [training-engine.md](training-engine.md) for
split edge cases and CLI details.

## Modes, determinism, and resource limits

The planner supports `EXACT`, `STREAMING`, `SAMPLED`, and `SKIP` modes. Every
mode decision records the estimate, remaining time, memory limit, selected
columns, and reason in the Decision Ledger. The scheduler executes compatible
planned work and caches results by dataset identity, analyzer/version, relevant
configuration, planning mode, profile version, and columns. Analyzer revisions
increment their version so cached outputs from a previous implementation are
not reused.

Sampling uses DuckDB's deterministic row hash over Parquet row positions and a
fixed seed. It projects only requested analyzer columns (and the target when
stratifying), not the entire table. Samples are tied to stored Parquet row
order. Approximate values are explicitly named or carry an approximation
field; exact aggregates retain their exact label. Cost coefficients and
measured behavior are recorded in [benchmarks.md](benchmarks.md).

## Datetime

Datetime analysis uses classifier-recorded format evidence for string columns.
It does not guess an ambiguous string format; such a column is reported as
ambiguous/unsupported until resolved. Native date/timestamp min, max, span,
valid count, and null statistics use profile evidence where available. String
validity and invalid counts are computed over a deterministic bounded sample
when necessary. Results include year/month/weekday distributions, coarsened
month or year buckets, and duplicate frequency on the sample. Buckets are
bounded; excess bucket mass is represented as `OTHER`.

Aware timestamp values are normalized to UTC before comparison and bucketing.
Naive values remain timezone-naive: Glassbox does not assign them a timezone.
Future/old-date warnings are emitted only when explicit ISO reference
boundaries are configured. Mixed aware/naive boundaries are not compared.

## Target

The target analyzer is descriptive only: it trains no model and computes no
validation/test metric. Classification counts are exact and preserve original
label scalar types in the distribution. Null and whitespace-only labels are
not classes. Results include prevalence, majority/minority ratio, natural-log
entropy, imbalance warning bands, and whether each class meets the configured
minimum for stratification. Class maps over the supported cardinality cap are
reported unsupported instead of materializing unbounded output.

For regression, DuckDB aggregates provide valid count, extrema, mean, standard
deviation, quantiles, skew, and zero prevalence. Outlier prevalence uses the
Tukey `1.5 × IQR` fences. Constant/near-constant warnings use profile evidence.
These summaries describe the target distribution; they do not imply cause or
predictive value.

## Data quality

Quality output joins exact profile null counts, percentages, distinct counts,
duplicate summaries, and classifier roles with bounded sample evidence for
empty and whitespace-only strings, configured sentinels, numeric-looking
strings, and structural missingness. Structural associations use Jaccard
overlap of paired missingness masks from the deterministic sample; no dense
full-dataset missingness matrix is built. Outputs identify sample size and
mode.

Findings have stable codes, severity, affected columns, evidence, confidence,
explanation, and a suggested action. Evidence includes
`requires_user_approval`; it is review guidance, not permission to delete,
impute, or rewrite a column. High-cardinality and identifier-like signals reuse
classifier/profile evidence. Findings are bounded by analyzer column/pair
caps.

## Correlation and association

Numerical pairs use pairwise non-null Pearson correlation and Spearman
correlation with average ranks for ties. Constant or under-sized pairs return
an undefined value with a reason and pair count. Categorical pairs use
bias-corrected Cramér's V from a bounded contingency table. Mixed numerical /
categorical pairs use correlation ratio (eta) from group means and total
variance. Categories beyond the cardinality cap are excluded; numeric codes
are never substituted for categorical labels.

The analyzer caps eligible/selected columns, evaluated pairs, category levels,
sample rows, and group size. Candidate pairs are sorted deterministically and
only a bounded prefix is evaluated. The planner estimates cost and can skip
the analyzer if its estimate exceeds the remaining time or memory allowance.
Returned associations are sorted by absolute strength then column names.
Association is not causation, and sample-derived values are marked `SAMPLED`.

## Validation and limitations

Reference tests cover date-format evidence, ambiguous/empty/mixed dates,
timezone normalization, class labels and regression targets, null/sentinel /
structural missingness, constants, tied ranks, perfect and independent
associations, cardinality and pair bounds, cache behavior, Ledger decisions,
failure isolation, and CLI selection. The measured 100K/1M/2M synthetic
matrix and Lending Club bounded analysis are documented in
[benchmarks.md](benchmarks.md) and the [Lending Club audit](audits/lending-club-audit.md).

The current classifier can mark Lending Club `issue_d` as a datetime and the
recorded date evidence includes `%b-%Y`; datetime analysis honors that
evidence. The classifier's candidate format evidence can contain several
formats for a string column, so ambiguous evidence remains an explicit
limitation. Structural missingness is sampled, and large correlation searches
are intentionally incomplete under configured caps. Leakage findings are
advisory and bounded; they do not replace domain review. Temporal splits are
available, but no Lending Club model was trained with `issue_d` in this task.
A date-ordered split alone does not establish prediction-time feature validity.

## Advisory feature discovery

`glassbox features discover` consumes a saved `--save-evidence` export and the
registered schema. New EDA exports include dataset and schema fingerprints and
the explicitly selected target. The CLI rejects evidence from a different
dataset/schema or with mismatched classified columns. It records a feature
discovery run and appends one Decision Ledger decision per accepted or rejected
candidate. It does not open the Parquet dataset, rerun analyzers, access a test
partition, fit a transform, train a model, or change a plan.

See [feature-engineering.md](feature-engineering.md#feature-discovery-glassbox-features-discover)
for recommendation families, resource caps, confidence/ranking meaning and
known unsupported cases. Existing saved evidence must be regenerated with the
current EDA export when it lacks schema/target provenance.

## Offline HTML reports

EDA output can be saved as reusable report evidence without asking the report
renderer to rerun analysis:

```text
glassbox eda <dataset-hash-prefix> --target churn --analyzers all \
  --save-evidence eda-evidence.json
glassbox report --evidence eda-evidence.json --output report.html
glassbox report --experiment EXP-2026-00001 --output experiment-report.html
```

`--save-evidence` stores the typed `AnalysisBundle`, dataset row/column counts,
column classifier output, and the complete Decision Ledger for that EDA run.
The report command accepts that JSON bundle or an experiment identifier. It
loads only recorded JSON evidence and does not scan the original dataset, rerun
an analyzer, train a model, or invoke package Python. When an experiment package
is absent, the CLI renders whatever experiment runs and ledger evidence remain
in metadata and marks package evidence unavailable.

The HTML is one local file with embedded CSS, bounded vanilla JavaScript, and
inline SVG bars for already-binned numerical, datetime, missingness, and target
evidence. It includes analyzer status/mode and skips, per-column recorded
results, quality/leakage findings, bounded associations, searchable Ledger
decisions, model comparisons, measured search rungs, validation/test separation,
bootstrap intervals when recorded, package dependencies, and generated script
identities from the manifest. Leakage remains advisory. The static HTML remains
readable with JavaScript disabled; search/filter/theme controls are optional.

AnalysisBundle schema version 1 and package JSON evidence are supported. Ledger
entries are validated against the existing Ledger model. The typed AnalysisBundle
fields are schema-validated; supported top-level report evidence is retained,
and absent optional sections are labeled unavailable. Omitted tests are not
inferred. Report identity is SHA-256 over canonical loaded evidence; the CLI
also prints the output HTML SHA-256. No generation timestamp is inserted, so
identical evidence produces identical report bytes.

The loader accepts at most 20 MiB of evidence and the renderer rejects output
over 40 MiB; neither limit truncates evidence. Reports are escaped for HTML and
safe JSON script embedding, and credential-like metadata keys (for example
`api_key`, `password`, `secret`, and `access_token`) are redacted before display.
They never include raw dataset rows. Experiment package loading reads known JSON
metadata, manifest, and requirements only; it does not load the joblib model or
generated code. Package manifest verification is reported separately and does
not change or re-sign the package. Reports use recorded profile/analyzer output
only: if an analyzer was not run, its column statistics and visualizations
remain unavailable.

For model execution, `glassbox plan ... --output-yaml plan.yaml` exports the
existing planner's choices for review. The training-engine documentation
describes the explicit validate/override/approve/run workflow and its legacy
ungated path.
