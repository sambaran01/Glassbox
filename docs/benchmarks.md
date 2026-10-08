# Benchmarks

Measured on commit `9e89002d71562cd59f014850269fb71cfd920226` at 2026-10-08T15:57:18.645908+00:00.

## Method

Synthetic Parquet datasets are generated in chunks. Each engine scenario runs in its own subprocess; RSS and CPU are sampled across the process tree. The worker samples total bytes in DuckDB's temp directory at the same interval; a peak above 1 MiB marks a spill.

## Environment

| Item | Value |
|---|---|
| CPU / cores | Intel64 Family 6 Model 154 Stepping 4, GenuineIntel / 10 physical / 12 logical |
| RAM | 7.73 GiB |
| Disk total / free | 322.69 / 192.62 GiB |
| OS | Windows-11-10.0.26300-SP0 |
| Python | 3.12.10 |
| DuckDB / PyArrow / LightGBM | 1.5.6 / 25.0.1 / 4.7.0 |
| NumPy / scikit-learn / Glassbox | 2.5.3 / 1.9.1 / 0.0.1 |
| Memory budgets | 3.0, 2.0 GB |
| Git commit | `9e89002d71562cd59f014850269fb71cfd920226` |
| Working tree at measurement | working tree: clean |

## Engine scan scenarios

## Profiling

Not measured yet.

## Preprocessing

Measured on commit `9e89002d71562cd59f014850269fb71cfd920226`; working tree dirty flag `False`.

| Rows | GB | Family | Scenario | Wall s | Peak RSS MB | RSS / budget | Estimate MB | Estimate / actual | Mode | Status |
|---:|---:|---|---|---:|---:|---:|---:|---:|---|---|
| 100000 | 2 | gbdt | fit_transform | 3.801 | 374.6 | 0.183 | 381.81 | 1.019 | IN_MEMORY | succeeded |
| 100000 | 3 | gbdt | fit_transform | 3.408 | 374.5 | 0.122 | 381.81 | 1.020 | IN_MEMORY | succeeded |
| 100000 | 2 | gbdt | load_features | 0.488 | 281.0 | 0.137 | 430.97 | 1.534 | n/a | succeeded |
| 100000 | 3 | gbdt | load_features | 0.475 | 281.2 | 0.092 | 430.97 | 1.533 | n/a | succeeded |
| 100000 | 2 | gbdt | plan | 0.002 | 187.9 | 0.092 | 430.97 | 2.294 | n/a | succeeded |
| 100000 | 3 | gbdt | plan | 0.002 | 188.3 | 0.061 | 430.97 | 2.288 | n/a | succeeded |
| 100000 | 2 | gbdt | plan_end_to_end | 0.024 | 190.8 | 0.093 | 430.97 | 2.259 | n/a | succeeded |
| 100000 | 3 | gbdt | plan_end_to_end | 0.058 | 187.7 | 0.061 | 430.97 | 2.295 | n/a | succeeded |
| 100000 | 2 | linear | fit_transform | 5.323 | 526.4 | 0.257 | 396.07 | 0.752 | IN_MEMORY | succeeded |
| 100000 | 3 | linear | fit_transform | 4.576 | 527.1 | 0.172 | 396.07 | 0.751 | IN_MEMORY | succeeded |
| 100000 | 2 | linear | load_features | 0.482 | 278.7 | 0.136 | 454.73 | 1.632 | n/a | succeeded |
| 100000 | 3 | linear | load_features | 0.553 | 278.0 | 0.091 | 454.73 | 1.636 | n/a | succeeded |
| 100000 | 2 | linear | plan | 0.003 | 189.3 | 0.092 | 454.73 | 2.402 | n/a | succeeded |
| 100000 | 3 | linear | plan | 0.002 | 187.6 | 0.061 | 454.73 | 2.424 | n/a | succeeded |
| 100000 | 2 | linear | plan_end_to_end | 0.028 | 186.7 | 0.091 | 454.73 | 2.435 | n/a | succeeded |
| 100000 | 3 | linear | plan_end_to_end | 0.060 | 187.6 | 0.061 | 454.73 | 2.424 | n/a | succeeded |
| 500000 | 2 | gbdt | fit_transform | 13.176 | 972.9 | 0.475 | 782.16 | 0.804 | IN_MEMORY | succeeded |
| 500000 | 3 | gbdt | fit_transform | 6.506 | 976.4 | 0.318 | 782.16 | 0.801 | IN_MEMORY | succeeded |
| 500000 | 2 | gbdt | load_features | 0.931 | 561.2 | 0.274 | 1027.64 | 1.831 | n/a | succeeded |
| 500000 | 3 | gbdt | load_features | 1.764 | 570.6 | 0.186 | 1027.64 | 1.801 | n/a | succeeded |
| 500000 | 2 | gbdt | plan | 0.001 | 187.6 | 0.092 | 1027.64 | 5.477 | n/a | succeeded |
| 500000 | 3 | gbdt | plan | 0.001 | 188.1 | 0.061 | 1027.64 | 5.465 | n/a | succeeded |
| 500000 | 2 | gbdt | plan_end_to_end | 0.077 | 187.5 | 0.092 | 1027.64 | 5.479 | n/a | succeeded |
| 500000 | 3 | gbdt | plan_end_to_end | 0.028 | 191.3 | 0.062 | 1027.64 | 5.372 | n/a | succeeded |
| 500000 | 2 | linear | fit_transform | 10.147 | 1737.0 | 0.848 | 852.97 | 0.491 | IN_MEMORY | succeeded |
| 500000 | 3 | linear | fit_transform | 20.715 | 1728.9 | 0.563 | 852.97 | 0.493 | IN_MEMORY | succeeded |
| 500000 | 2 | linear | load_features | 0.953 | 565.8 | 0.276 | 1145.66 | 2.025 | n/a | succeeded |
| 500000 | 3 | linear | load_features | 2.135 | 564.4 | 0.184 | 1145.66 | 2.030 | n/a | succeeded |
| 500000 | 2 | linear | plan | 0.001 | 188.0 | 0.092 | 1145.66 | 6.093 | n/a | succeeded |
| 500000 | 3 | linear | plan | 0.002 | 656.6 | 0.214 | 1145.66 | 1.745 | n/a | succeeded |
| 500000 | 2 | linear | plan_end_to_end | 0.067 | 187.8 | 0.092 | 1145.66 | 6.101 | n/a | succeeded |
| 500000 | 3 | linear | plan_end_to_end | 0.031 | 187.9 | 0.061 | 1145.66 | 6.096 | n/a | succeeded |
| 1000000 | 2 | gbdt | fit_transform | 20.960 | 1728.3 | 0.844 | 1282.73 | 0.742 | IN_MEMORY | succeeded |
| 1000000 | 3 | gbdt | fit_transform | 21.350 | 1729.3 | 0.563 | 1282.73 | 0.742 | IN_MEMORY | succeeded |
| 1000000 | 2 | gbdt | load_features | 0.078 | 188.0 | 0.092 | 1773.68 | 9.432 | n/a | refused_memory_estimate |
| 1000000 | 3 | gbdt | load_features | 2.838 | 911.4 | 0.297 | 1773.68 | 1.946 | n/a | succeeded |
| 1000000 | 2 | gbdt | plan | 0.002 | 188.8 | 0.092 | 1773.68 | 9.395 | n/a | succeeded |
| 1000000 | 3 | gbdt | plan | 0.003 | 188.3 | 0.061 | 1773.68 | 9.419 | n/a | succeeded |
| 1000000 | 2 | gbdt | plan_end_to_end | 0.066 | 188.1 | 0.092 | 1773.68 | 9.430 | n/a | succeeded |
| 1000000 | 3 | gbdt | plan_end_to_end | 0.066 | 190.3 | 0.062 | 1773.68 | 9.321 | n/a | succeeded |
| 1000000 | 2 | linear | fit_transform | 36.467 | 2686.1 | 1.312 | 1425.29 | 0.531 | IN_MEMORY | succeeded |
| 1000000 | 3 | linear | fit_transform | 36.286 | 3033.8 | 0.988 | 1425.29 | 0.470 | IN_MEMORY | succeeded |
| 1000000 | 2 | linear | load_features | 0.070 | 191.7 | 0.094 | 2011.29 | 10.493 | n/a | refused_memory_estimate |
| 1000000 | 3 | linear | load_features | 3.926 | 929.2 | 0.302 | 2011.29 | 2.164 | n/a | succeeded |
| 1000000 | 2 | linear | plan | 0.002 | 188.6 | 0.092 | 2011.29 | 10.663 | n/a | succeeded |
| 1000000 | 3 | linear | plan | 0.002 | 722.3 | 0.235 | 2011.29 | 2.784 | n/a | succeeded |
| 1000000 | 2 | linear | plan_end_to_end | 0.070 | 191.6 | 0.094 | 2011.29 | 10.495 | n/a | succeeded |
| 1000000 | 3 | linear | plan_end_to_end | 0.067 | 191.7 | 0.062 | 2011.29 | 10.491 | n/a | succeeded |
| 2000000 | 2 | gbdt | fit_transform | 26.881 | 1531.5 | 0.748 | 1433.60 | 0.936 | SAMPLED | succeeded |
| 2000000 | 3 | gbdt | fit_transform | 21.618 | 2942.8 | 0.958 | 2150.40 | 0.731 | SAMPLED | succeeded |
| 2000000 | 2 | gbdt | load_features | 0.037 | 192.7 | 0.094 | 3265.76 | 16.943 | n/a | refused_memory_estimate |
| 2000000 | 3 | gbdt | load_features | 0.083 | 192.0 | 0.063 | 3265.76 | 17.006 | n/a | refused_memory_estimate |
| 2000000 | 2 | gbdt | plan | 0.001 | 192.4 | 0.094 | 3265.76 | 16.970 | n/a | succeeded |
| 2000000 | 3 | gbdt | plan | 0.002 | 193.2 | 0.063 | 3265.76 | 16.899 | n/a | succeeded |
| 2000000 | 2 | gbdt | plan_end_to_end | 0.082 | 193.0 | 0.094 | 3265.76 | 16.917 | n/a | succeeded |
| 2000000 | 3 | gbdt | plan_end_to_end | 0.034 | 193.2 | 0.063 | 3265.76 | 16.906 | n/a | succeeded |
| 2000000 | 2 | linear | fit_transform | 38.264 | 2190.9 | 1.070 | 1433.60 | 0.654 | SAMPLED | succeeded |
| 2000000 | 3 | linear | fit_transform | 61.261 | 3182.7 | 1.036 | 2150.40 | 0.676 | SAMPLED | succeeded |
| 2000000 | 2 | linear | load_features | 0.037 | 189.2 | 0.092 | 3737.83 | 19.756 | n/a | refused_memory_estimate |
| 2000000 | 3 | linear | load_features | 0.086 | 192.0 | 0.062 | 3737.83 | 19.472 | n/a | refused_memory_estimate |
| 2000000 | 2 | linear | plan | 0.001 | 193.3 | 0.094 | 3737.83 | 19.335 | n/a | succeeded |
| 2000000 | 3 | linear | plan | 0.002 | 1125.0 | 0.366 | 3737.83 | 3.323 | n/a | succeeded |
| 2000000 | 2 | linear | plan_end_to_end | 0.080 | 192.0 | 0.094 | 3737.83 | 19.467 | n/a | succeeded |
| 2000000 | 3 | linear | plan_end_to_end | 0.036 | 188.8 | 0.061 | 3737.83 | 19.795 | n/a | succeeded |

Calibration and watchdog flags:

- 100000 rows, 3.0 GB, linear fit_transform: RSS/budget=0.172; estimate calibration=underestimate.
- 100000 rows, 2.0 GB, linear fit_transform: RSS/budget=0.257; estimate calibration=underestimate.
- 500000 rows, 3.0 GB, linear fit_transform: RSS/budget=0.563; estimate calibration=underestimate.
- 500000 rows, 3.0 GB, gbdt fit_transform: RSS/budget=0.318; estimate calibration=underestimate.
- 500000 rows, 2.0 GB, linear fit_transform: RSS/budget=0.848; estimate calibration=underestimate.
- 500000 rows, 2.0 GB, gbdt fit_transform: RSS/budget=0.475; estimate calibration=underestimate.
- 1000000 rows, 3.0 GB, linear fit_transform: RSS/budget=0.988; estimate calibration=underestimate.
- 1000000 rows, 3.0 GB, gbdt fit_transform: RSS/budget=0.563; estimate calibration=underestimate.
- 1000000 rows, 2.0 GB, linear fit_transform: RSS/budget=1.312; estimate calibration=underestimate.
- 1000000 rows, 2.0 GB, gbdt fit_transform: RSS/budget=0.844; estimate calibration=underestimate.
- 2000000 rows, 3.0 GB, linear fit_transform: RSS/budget=1.036; estimate calibration=underestimate.
- 2000000 rows, 3.0 GB, linear fit_transform: RSS/budget=1.025; estimate calibration=underestimate.
- 2000000 rows, 3.0 GB, linear fit_transform: RSS/budget=1.010; estimate calibration=underestimate.
- 2000000 rows, 3.0 GB, gbdt fit_transform: RSS/budget=0.932; estimate calibration=underestimate.
- 2000000 rows, 3.0 GB, gbdt fit_transform: RSS/budget=0.952; estimate calibration=underestimate.
- 2000000 rows, 3.0 GB, gbdt fit_transform: RSS/budget=0.958; estimate calibration=underestimate.
- 2000000 rows, 2.0 GB, linear fit_transform: RSS/budget=1.035; estimate calibration=underestimate.
- 2000000 rows, 2.0 GB, linear fit_transform: RSS/budget=1.040; estimate calibration=underestimate.
- 2000000 rows, 2.0 GB, linear fit_transform: RSS/budget=1.070; estimate calibration=underestimate.
- 2000000 rows, 2.0 GB, gbdt fit_transform: RSS/budget=0.746; estimate calibration=underestimate.
- 2000000 rows, 2.0 GB, gbdt fit_transform: RSS/budget=0.748; estimate calibration=underestimate.
- 2000000 rows, 2.0 GB, gbdt fit_transform: RSS/budget=0.748; estimate calibration=underestimate.

2M fit memory check (2 GB budget):
- gbdt: estimate 1433.60 MiB vs max sampled process RSS 1531.5 MiB; `check_fits` accepted the 1433.6 MiB estimate threshold. 85% process watchdog threshold: 1740.8 MiB.
- linear: estimate 1433.60 MiB vs max sampled process RSS 2190.9 MiB; `check_fits` accepted the 1433.6 MiB estimate threshold. 85% process watchdog threshold: 1740.8 MiB.

2M linear fit stage timeline (first recorded trial):

| Stage | Wall s | Peak RSS MB |
|---|---:|---:|
| profile | 0.022 | 183.1 |
| classification | 0.024 | 183.2 |
| classification_ledger | 0.021 | 183.4 |
| problem_detection | 0.037 | 188.6 |
| plan | 0.003 | 188.8 |
| split | 2.734 | 357.3 |
| engine_read_to_arrow | 5.494 | 854.5 |
| arrow_to_pandas | 0.203 | 757.0 |
| row_selection | 0.067 | 770.1 |
| dtype_casts | 2.467 | 937.7 |
| fit_transform_groups | 41.148 | 1283.8 |
| transform_train | 8.934 | 1171.2 |
| transform_valid | 5.910 | 315.8 |
| transform_test | 5.126 | 423.8 |

## M0 exit criterion

| Rows | Memory GB | Scenario | Wall s median | Peak RSS MB | Peak temp dir MB | Status |
|---:|---:|---|---:|---:|---:|---|
| 2,000,000 | 3 | row_count_schema | not measured | not measured | n/a | missing |

## Ingestion

| Rows | Memory GB | Wall s (median) | Peak RSS MB | Peak temp MB | Rows/s | CSV size MB | Parquet size MB | Status |
|---:|---:|---:|---:|---:|---:|---:|---:|---|
| not measured | — | — | — | — | — | — | — | missing |

## Dataset hash step

| Rows | Memory GB | Wall s (median) | Peak RSS MB | Peak temp MB | Rows/s | Parquet size MB | Status |
|---:|---:|---:|---:|---:|---:|---:|---|
| not measured | — | — | — | — | — | — | missing |

### Content identity comparison

A 5,000-row generated Parquet dataset and its CSV export produced different schema and dataset hashes because CSV type inference widened generator float32 columns to float64. Re-ingesting the same CSV produced identical hashes. The source hashes differ because the Parquet and CSV input bytes differ.


## EDA

Not measured yet (milestone M1+).

| Rows | EDA s | Peak RSS MB | Rows/s |
|---:|---:|---:|---:|
| 100K | | | |
| 500K | | | |
| 1M | | | |
| 2M | | | |

## Training

Not measured yet (milestone M1+).

| Rows | Mode | Model | Train s | Peak RSS MB | Primary metric |
|---:|---|---|---:|---:|---|
| 1M | | | | | |
| 2M | | | | | |

## Out-of-core vs in-memory (M4)

Not measured yet (milestone M1+).

| Rows | Mode | Peak RSS MB | Train s | Metric | Delta vs in-memory |
|---:|---|---:|---:|---:|---:|
| 2M | | | | | |
