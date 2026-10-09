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
Linear numeric features use median imputation, a deterministic train-fitted
normal-score quantile transform (at most 1,000 quantiles and a 100,000-row
fit subsample), then standard scaling. This limits heavy-tail and outlier
influence before LogisticRegression. Boolean and datetime outputs are scaled;
high-cardinality frequency encodings use max-absolute scaling. One-hot and
missing-indicator outputs are already bounded 0/1. Missing indicators are
planned for columns above 5% nulls. Low-cardinality strings (at most 30
observed levels by default) use one-hot encoding with an explicit rare-level
minimum and `handle_unknown=ignore`; high-cardinality strings use smoothed
frequency encoding fitted on training data. Date/time columns yield year,
month, day, weekday, hour, and days since the training minimum, followed by
train-fitted scaling for linear models.

The GBDT profile keeps numeric NaNs, stores categoricals as pandas `category`
with categories learned on train only, and maps unseen categories to missing.
High-cardinality categoricals at up to 5,000 levels use category dtype; larger
columns use frequency encoding. The planner excludes identifiers, constants,
near-constants, text, unknown roles and the target by default. These are
ledgered, and exclusions can be overridden where doing so does not put the
target among predictors. Leakage detection is deferred to M2; configured
`suspect_names` produce warning ledger entries.

The peak-RSS estimator is a component model. It adds a 256 MiB process baseline,
75% of the profiler's type-width estimate for scan/setup residency, the raw
projected frame, the transformed matrix, 0.5x raw-frame transient allowance,
0.5x matrix transient allowance during sklearn fitting/transforms, and a 10%
safety margin. Raw string widths use measured average length plus 16
bytes of pandas/object overhead; numeric/date widths use 8 bytes. Output widths
use float32 values, observed one-hot levels, and the existing GBDT category
policy. These factors are frozen in `MemoryModel` and are calibration defaults
from the 100K, 500K, 1M and 2M benchmark matrix. The guard compares estimated
peak RSS with 70% of the requested budget; out-of-core preprocessing is
deferred to M4. If the full training split does not fit, the planner chooses the
largest deterministic nested sample of at least 50,000 rows.
