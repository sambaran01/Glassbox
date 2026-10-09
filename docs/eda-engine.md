# EDA Engine

```text
Dataset -> Profiler -> Column Classifier -> Analysis Planner
        -> Analyzers (DAG) -> Result Aggregator -> Report Generator
```

## Column classification

Roles: NUMERICAL, CATEGORICAL, BOOLEAN, DATETIME, IDENTIFIER, TEXT, CONSTANT, NEAR_CONSTANT, HIGH_CARDINALITY, TARGET, UNKNOWN. Signals: dtype, unique ratio, cardinality, name patterns, string length, datetime parseability, value patterns, missingness, distribution. Each result has `confidence` and `reasons[]` and can be overridden in `plan.yaml`.

Rules are evaluated in order; the first match wins and the runner-up is kept as
an alternative. Defaults are centralized in `ClassifierConfig`:

| Rule | Default threshold / signal | Action |
|---|---|---|
| Constant | all null or one distinct value | Exclude; numeric values also use min == max |
| Target | explicit `--target` | Target role; warn above 5% nulls |
| Boolean | BOOLEAN dtype or known binary pair | Boolean role |
| Near constant | exact top share >= 0.995; large-data sample screen >= 0.99 | Exclude; confirm candidates on full data |
| Datetime | native date/time or >= 95% sampled strings parse | Datetime role |
| Identifier | integer/string unique ratio >= 0.99 plus evidence | Exclude; a name pattern alone is insufficient |
| Text | average string length > 30 or whitespace pattern; unique ratio > 0.5 | Exclude; text support is deferred |
| High cardinality | > 1,000 values and categorical evidence | Preserve as high-cardinality category |
| Integer / categorical | integer with < 20 distinct values | Numerical at confidence 0.6, categorical alternative |

Profiler aggregates are grouped by logical type and issued in batches of 20
columns. Integer, string, boolean, date and timestamp distinct counts are exact;
float and decimal counts are approximate and marked as such. `top_values` is an
exact group-by and can be expensive on millions of distinct values, so callers
must use it only after cardinality screening.

## Analyzer framework and planner

M2 part 1 exposes a typed `Analyzer` protocol, explicit registry and
failure-isolated scheduler. An analyzer declares upstream requirements and an
estimate; the planner records each selected mode, estimate, cap and skip in the
`analysis_planning` ledger stage. Results are stored per dataset, analyzer
version and config hash. A cache hit reuses only the analysis result: planning
and ledger decisions are still emitted for the current run. Registry entry
point loading is deferred to M5.

The planner uses a 10 minute default analysis allowance, at most 60% of the
configured memory budget for an analyzer peak estimate, a deterministic
200,000-row sample as the first degradation path, and a 200-column cap per
analyzer. Columns are ordered by role importance and then missingness. Exact
or streaming mode is preferred, then sampled mode, then skip. A typed memory
failure retries once in sampled mode; analyzer exceptions become failed
results and do not stop other analyzers. Expired deadlines preserve completed
column results and mark the remainder skipped.

## Analyzers

| Analyzer | Output |
|---|---|
| Numerical | 50-bin histogram, profile moments/quantiles, zero/negative share, Tukey fences (1.5 and 3 IQR), robust z-score outliers (reported, never removed) |
| Categorical | exact top 20, distinct count, long-tail and rare-level counts, entropy in nats and normalized entropy |
| Datetime | range, gaps, frequency, calendar components, seasonality candidates |
| Correlation | Pearson (streaming), Spearman (sampled), Cramer's V and correlation ratio for mixed types |
| Target | class balance, minority share, regression skew and range |
| Quality | constants, duplicates, identifiers, impossible values, mixed-type columns |
| Leakage | tiered detectors below |

Numerical findings use absolute skew above 2 for a log/power-transform
candidate, Tukey 1.5-IQR outlier share above 1% for an investigation warning,
zero share above 50% for zero-inflation, and excess kurtosis above 10 for a
heavy-tail warning. Categorical findings flag a dominant value above 95%, any
levels below `max(5, 0.1% of rows)`, and high cardinality above 1,000 levels.
No finding modifies data; recommendations ask for investigation.

The current profile stores 1% and 99% quantiles, so histogram ranges use those
available profile cutoffs with underflow and overflow reported. Exact MAD uses
a full-data `QUANTILE_CONT` scan and may be costly or spill; budgets and
analysis-mode selection guard that work. A future profiler schema can add
0.5% and 99.5% cutoffs.

The cost model was recalibrated on local synthetic data with 50 columns from
100K to 2M rows. Numerical work is estimated as 0.7 s fixed overhead plus 0.08
seconds per million row-columns; categorical work is 0.14 s plus 0.018 seconds
per million row-columns. The categorical slope was lowered after measuring a
2,260,668-row Lending Club dataset (22 categorical columns, 0.6012 s analyzer
time); the resulting estimate is about 1.72 times measured. Sampled Shannon entropy uses
the Miller-Madow correction `H + (k - 1)/(2n)` and is marked approximate in
every sampled result. The real-data measurement is an additional validation
point, not a claim that all wide/high-null schemas have been calibrated.

## Leakage tiers

1. Name heuristics (low)
2. Near-perfect correlation or association (medium)
3. Single-feature probe: shallow tree per feature on a sample; near-perfect AUC or R2 alone (high)
4. Temporal: features dated after the target event (high)
5. Split-time: duplicate rows or group overlap across train/test (high)

High-severity findings need `acknowledge` or `exclude` in `plan.yaml` before training (bypass with `--yes`).

## Status and failure isolation

Each analysis returns SUCCESS, WARNING, FAILED or SKIPPED with failure reason, traceback, analysis name and timestamp. One failure never stops the report.

## Report

Static HTML (Jinja2 + Vega-Lite bundled offline). Opens with a plain-language summary. Charts use sampled, binned or top-K data only. All data-derived strings are HTML-escaped.
