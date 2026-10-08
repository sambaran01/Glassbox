# Training Engine

## Models

| Task | Models | Out-of-core |
|---|---|---|
| Classification | Dummy, Logistic Regression (SGD), LightGBM, HistGradientBoosting, Random Forest, XGBoost (optional) | Logistic (SGD), LightGBM, XGBoost |
| Regression | Dummy, Linear/Ridge (SGD), LightGBM, HistGradientBoosting, Random Forest, XGBoost (optional) | Linear (SGD), LightGBM, XGBoost |

Kernel SVM and KNN are rejected for large data, with the reason logged. New trainers register through Python entry points.

## Trainer protocol (sketch)

```python
class Trainer(Protocol):
    name: str
    task: set[str]
    supports_out_of_core: bool

    def eligible(self, profile, budget) -> Eligibility: ...
    def default_params(self, profile, budget) -> dict: ...
    def render_code(self, cfg) -> CodeFragment: ...
```

## Training modes

| Mode | When | How |
|---|---|---|
| IN_MEMORY | features fit the budget | load selected columns as float32 |
| SAMPLED | model needs memory and data does not fit (Random Forest, HistGB) | deterministic stratified sample; ledger records it |
| OUT_OF_CORE | data does not fit and the trainer supports batches | stream shards through `BatchSource` |

For the currently implemented in-memory planning path, `SAMPLED` uses the
largest deterministic nested train sample that the calibrated peak-RSS estimate
places below 70% of the budget, with a 50,000-row minimum. Validation and test
remain full-size and are transformed separately. If even the minimum sample
does not fit, planning fails and explains that out-of-core arrives in M4.

The planner estimates memory per trainer and logs the mode choice.

## Out-of-core design

```text
cleaned Parquet
 -> fit stage: DuckDB aggregates (medians, vocabularies, frequency maps, scaler stats)
 -> transform stage: apply fitted transforms chunk by chunk
 -> model-ready Parquet shards (~100-250k rows, fixed order)
 -> BatchSource -> trainer
```

- **LightGBM**: build `Dataset` incrementally with `lightgbm.Sequence`; binned storage keeps memory small.
- **XGBoost**: `DataIter` with `ExtMemQuantileDMatrix` (histogram method, external memory).
- **Linear**: `SGDClassifier`/`SGDRegressor` with `partial_fit`, incremental scaling, hashing or frequency encoding.
- **Evaluation**: batch scoring; ROC-AUC/PR-AUC from predictions written to Parquet and computed in DuckDB, or streaming histogram estimates.
- Fixed shard order and seeds keep runs deterministic where the library allows.
- Results can differ slightly from in-memory runs; the ledger records the mode and any comparison on a held-out slice.

## Successive halving

Rung 1: all eligible models on ~5% of train. Rung 2: top half on ~20%. Rung 3: top two on 100% (or the largest fraction the budget allows). Early stopping, thread caps and per-run timeouts apply. Optuna tuning of the finalist is a later add-on.

## Split and evaluation hygiene

- Strategy order: temporal (if a primary datetime exists and the user confirms), group (if a group key exists), stratified (classification), else random.
- Preprocessing is fitted on train only. Selection uses validation. The test set is evaluated once.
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
each partition, the split falls back to random and records the reason. Temporal
and group splits are deferred until M2. The test indices are held by a run-scoped
`TestSet`; its accessor exposes them once, preventing repeated test evaluation.

## Metrics

Classification: accuracy, precision, recall, F1, ROC-AUC, PR-AUC, confusion matrix. Regression: MAE, MSE, RMSE, R2, MAPE where appropriate. Inappropriate metrics are not reported.

## Tracking

Each run gets `EXP-YYYY-NNNNN` and records dataset id/hash, code version, config, hyperparameters, features, preprocessing, training time, CPU and memory, metrics and artifact location.
