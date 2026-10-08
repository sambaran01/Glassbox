# EDA Engine

```text
Dataset -> Profiler -> Column Classifier -> Analysis Planner
        -> Analyzers (DAG) -> Result Aggregator -> Report Generator
```

## Column classification

Roles: NUMERICAL, CATEGORICAL, BOOLEAN, DATETIME, IDENTIFIER, TEXT, CONSTANT, NEAR_CONSTANT, HIGH_CARDINALITY, TARGET, UNKNOWN. Signals: dtype, unique ratio, cardinality, name patterns, string length, datetime parseability, value patterns, missingness, distribution. Each result has `confidence` and `reasons[]` and can be overridden in `plan.yaml`.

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
