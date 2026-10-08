# Vision

## One-line idea

Give Glassbox a CSV or Parquet file and a target column. It profiles the data, runs explained EDA, cleans it, engineers features, trains and compares models in memory or out-of-core, and ships a portable package whose `training.py` is the exact script that produced the model.

## Target user

A data scientist or ML engineer with a laptop and a large CSV who wants a trustworthy first pass that can be inspected, overridden and reproduced.

## Differentiators

1. **Decision Ledger**: every automatic decision is logged with reasons, evidence, confidence and alternatives.
2. **Generate-then-execute**: the generated `training.py` is what runs, so the artifact cannot diverge.
3. **Measured scale**: scale claims exist only where a benchmark measured them.

## Scope

In scope: CSV and Parquet; classification (binary, multiclass) and regression; numerical, categorical, datetime, correlation, target, outlier, quality and leakage analysis; cleaning; opt-in feature engineering; Logistic/Linear, LightGBM, HistGradientBoosting, Random Forest, optional XGBoost; in-memory, sampled and out-of-core training; reports; artifacts; verification.

Out of scope (for now): text/NLP, time-series modeling, geospatial, images, neural networks, distributed training, a hosted multi-tenant service.

## What Glassbox is not

Not an MLflow clone, not an AutoGluon competitor, not a SageMaker clone. It is an inspectable first-pass and reproducibility engine for large tabular data.

## Success criteria

On an ordinary machine, one command on a 2M x 50 dataset yields: a profiled, versioned dataset; an EDA report whose automated decisions are all in the ledger; an editable plan with leakage findings needing acknowledgement; compared experiments with confidence intervals; a verified portable artifact; and a published benchmark table.

## Positioning statement

> Glassbox is a resource-aware tabular ML engine that profiles, cleans and engineers features for million-row datasets, trains models in memory or out-of-core, records every automated decision in an auditable ledger, and ships portable artifacts whose training code is the exact script that produced the model, with measured benchmarks and verified reproducibility tiers.
