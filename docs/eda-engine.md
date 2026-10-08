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

## Planner and cost model

Each analyzer declares `estimate(profile, budget)` returning expected memory, time and mode. The planner selects the best mode that fits (EXACT, STREAMING, SAMPLED, SKIP) and logs the choice. Large correlation matrices are capped to top-K columns, and the cap is recorded.

## Analyzers

| Analyzer | Output |
|---|---|
| Numerical | distribution, quantiles, skew, kurtosis, zero/negative share, IQR and robust z-score outliers (reported, never removed) |
| Categorical | top-K, long-tail stats, rare share, entropy, target relation |
| Datetime | range, gaps, frequency, calendar components, seasonality candidates |
| Correlation | Pearson (streaming), Spearman (sampled), Cramer's V and correlation ratio for mixed types |
| Target | class balance, minority share, regression skew and range |
| Quality | constants, duplicates, identifiers, impossible values, mixed-type columns |
| Leakage | tiered detectors below |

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
