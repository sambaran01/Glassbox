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
