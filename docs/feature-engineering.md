# Cleaning and Feature Engineering

## Cleaning (`glassbox clean`)

Produces a **cleaned dataset** (Parquet or CSV) plus a cleaning log. All steps are optional, non-destructive and ledgered.

- Fix types; standardize missing tokens (`NA`, `null`, `-`, empty)
- Trim and normalize strings; parse dates
- Drop exact duplicates, constant and identifier columns (each optional)
- Outliers untouched unless the user opts in

## Feature engineering (`glassbox features`)

Opt-in steps, each logged in the ledger and written to the generated `preprocessing.py`:

| Step | Notes |
|---|---|
| Log / power transforms | for skewed numeric columns |
| Binning | quantile or fixed |
| Missing-value indicators | per column with meaningful missingness |
| Rare-category grouping | threshold-based |
| Frequency / count encoding | safe for high cardinality |
| Target encoding | fit on train only, with smoothing and out-of-fold fitting |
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
