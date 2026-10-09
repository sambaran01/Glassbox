# Benchmarks

Measured on commit `62b46fea29b7658754fb79ce396b4495694a5549` at 2026-10-09T04:16:28.217177+00:00.

## Method

Synthetic Parquet datasets are generated in chunks. Each engine scenario runs in its own subprocess; RSS and CPU are sampled across the process tree. The worker samples total bytes in DuckDB's temp directory at the same interval; a peak above 1 MiB marks a spill.

## Environment

| Item | Value |
|---|---|
| CPU / cores | Intel64 Family 6 Model 154 Stepping 4, GenuineIntel / 10 physical / 12 logical |
| RAM | 7.73 GiB |
| Disk total / free | 322.69 / 171.28 GiB |
| OS | Windows-11-10.0.26300-SP0 |
| Python | 3.12.10 |
| DuckDB / PyArrow / LightGBM | 1.5.6 / 25.0.1 / 4.7.0 |
| NumPy / scikit-learn / Glassbox | 2.5.3 / 1.9.1 / 0.0.1 |
| Memory budgets | 3.0, 2.0, 1.0, 0.25, 0.1 GB |
| Git commit | `62b46fea29b7658754fb79ce396b4495694a5549` |
| Working tree at measurement | working tree: clean |

## Engine scan scenarios

Engine scan results carried forward from commit `828c33b4cc671285531c523e8736b4ea410adac0` measured at 2026-10-08T06:54:24.609685+00:00; hashing diagnostics and memory calibration below are from the current clean run.

### Memory budget: 3.0 GB

| Rows | Scenario | Wall s (median) | Peak RSS MB | OS peak working set MB | Peak temp dir MB | RSS / budget | CPU util | Rows/s | Spilled? | Status |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 1000000 | approx_distinct | 2.128 | 155.3 | 185.7 | 0.00 | 0.051 | 1.34 | 470020.5 | False | succeeded |
| 1000000 | corr_matrix | 5.126 | 166.0 | 174.0 | 0.00 | 0.054 | 2.61 | 195086.8 | False | succeeded |
| 1000000 | exact_distinct_target | 1.689 | 153.5 | 164.3 | 0.00 | 0.050 | 0.87 | 592180.5 | False | succeeded |
| 1000000 | null_minmax_mean | 2.397 | 209.7 | 218.5 | 0.00 | 0.068 | 1.64 | 417236.0 | False | succeeded |
| 1000000 | projection_read | 1.845 | 161.1 | 173.8 | 0.00 | 0.052 | 0.80 | 541930.7 | False | succeeded |
| 1000000 | quantiles | 5.316 | 171.7 | 184.8 | 0.00 | 0.056 | 2.70 | 188127.9 | False | succeeded |
| 1000000 | row_count_schema | 1.670 | 108.4 | 113.9 | 0.00 | 0.035 | 0.75 | 598948.7 | False | succeeded |
| 1000000 | sample_5pct | 2.337 | 225.1 | 227.5 | 0.00 | 0.073 | 0.90 | 427978.1 | False | succeeded |
| 2000000 | approx_distinct | 3.058 | 165.3 | 178.4 | 0.00 | 0.054 | 1.56 | 653960.9 | False | succeeded |
| 2000000 | corr_matrix | 7.703 | 186.1 | 198.8 | 0.00 | 0.061 | 3.09 | 259646.2 | False | succeeded |
| 2000000 | exact_distinct_target | 1.847 | 173.5 | 188.5 | 0.00 | 0.056 | 0.93 | 1083126.5 | False | succeeded |
| 2000000 | null_minmax_mean | 3.041 | 215.1 | 227.5 | 0.00 | 0.070 | 2.03 | 657670.4 | False | succeeded |
| 2000000 | projection_read | 2.313 | 207.6 | 215.7 | 0.00 | 0.068 | 0.80 | 864682.7 | False | succeeded |
| 2000000 | quantiles | 8.120 | 178.1 | 192.1 | 0.00 | 0.058 | 3.22 | 246310.6 | False | succeeded |
| 2000000 | row_count_schema | 1.800 | 110.3 | 112.7 | 0.00 | 0.036 | 0.80 | 1111318.1 | False | succeeded |
| 2000000 | sample_5pct | 3.826 | 245.3 | 256.4 | 0.00 | 0.080 | 0.91 | 522749.4 | False | succeeded |

### Memory budget: 1.0 GB

| Rows | Scenario | Wall s (median) | Peak RSS MB | OS peak working set MB | Peak temp dir MB | RSS / budget | CPU util | Rows/s | Spilled? | Status |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 1000000 | approx_distinct | 2.228 | 153.6 | 171.6 | 0.00 | 0.150 | 1.37 | 448910.1 | False | succeeded |
| 1000000 | corr_matrix | 5.197 | 173.5 | 187.2 | 0.00 | 0.169 | 2.53 | 192432.7 | False | succeeded |
| 1000000 | exact_distinct_target | 1.804 | 148.6 | 160.3 | 0.00 | 0.145 | 0.82 | 554211.3 | False | succeeded |
| 1000000 | null_minmax_mean | 2.600 | 200.1 | 210.3 | 0.00 | 0.195 | 1.55 | 384577.8 | False | succeeded |
| 1000000 | projection_read | 2.089 | 165.4 | 173.1 | 0.00 | 0.162 | 0.86 | 478648.1 | False | succeeded |
| 1000000 | quantiles | 5.316 | 167.9 | 184.7 | 0.00 | 0.164 | 2.59 | 188124.8 | False | succeeded |
| 1000000 | row_count_schema | 1.947 | 108.0 | 114.8 | 0.00 | 0.106 | 0.75 | 513496.1 | False | succeeded |
| 1000000 | sample_5pct | 2.629 | 217.8 | 226.8 | 0.00 | 0.213 | 0.86 | 380379.3 | False | succeeded |
| 2000000 | approx_distinct | 2.184 | 172.0 | 178.6 | 0.00 | 0.168 | 1.66 | 915853.0 | False | succeeded |
| 2000000 | corr_matrix | 7.701 | 183.9 | 189.7 | 0.00 | 0.180 | 3.09 | 259703.7 | False | succeeded |
| 2000000 | exact_distinct_target | 2.410 | 170.1 | 180.8 | 0.00 | 0.166 | 0.88 | 829761.7 | False | succeeded |
| 2000000 | null_minmax_mean | 3.598 | 216.3 | 219.1 | 0.00 | 0.211 | 2.05 | 555840.8 | False | succeeded |
| 2000000 | projection_read | 2.510 | 209.9 | 216.5 | 0.00 | 0.205 | 0.84 | 796788.9 | False | succeeded |
| 2000000 | quantiles | 7.610 | 175.4 | 183.5 | 0.00 | 0.171 | 3.30 | 262824.5 | False | succeeded |
| 2000000 | row_count_schema | 2.004 | 108.5 | 110.5 | 0.00 | 0.106 | 0.71 | 997915.7 | False | succeeded |
| 2000000 | sample_5pct | 3.468 | 246.3 | 257.4 | 0.00 | 0.241 | 0.94 | 576717.2 | False | succeeded |

### Memory budget: 0.25 GB

| Rows | Scenario | Wall s (median) | Peak RSS MB | OS peak working set MB | Peak temp dir MB | RSS / budget | CPU util | Rows/s | Spilled? | Status |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 2000000 | corr_matrix | 7.795 | 189.6 | 194.0 | 0.00 | 0.741 | 3.05 | 256572.9 | False | succeeded |
| 2000000 | exact_distinct_target | 1.800 | 172.8 | 180.9 | 0.00 | 0.675 | 0.91 | 1111272.7 | False | succeeded |
| 2000000 | null_minmax_mean | 2.976 | 217.7 | 222.4 | 0.00 | 0.850 | 2.04 | 671988.8 | False | succeeded |
| 2000000 | projection_read | 2.169 | 209.7 | 219.0 | 0.00 | 0.819 | 0.84 | 921935.3 | False | succeeded |
| 2000000 | quantiles | 7.828 | 178.8 | 193.8 | 0.00 | 0.699 | 3.21 | 255485.9 | False | succeeded |
| 2000000 | sample_5pct | 3.308 | 248.7 | 260.0 | 0.00 | 0.971 | 0.90 | 604540.5 | False | succeeded |

### Memory budget: 0.1 GB

| Rows | Scenario | Wall s (median) | Peak RSS MB | OS peak working set MB | Peak temp dir MB | RSS / budget | CPU util | Rows/s | Spilled? | Status |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 2000000 | corr_matrix | 7.797 | 182.2 | 190.9 | 0.00 | 1.779 | 3.07 | 256514.9 | False | succeeded |
| 2000000 | exact_distinct_target | 1.764 | 171.4 | 189.9 | 0.00 | 1.673 | 0.96 | 1133609.2 | False | succeeded |
| 2000000 | null_minmax_mean | 2.945 | 216.4 | 224.7 | 0.00 | 2.113 | 2.09 | 679068.5 | False | succeeded |
| 2000000 | projection_read | 2.087 | 211.8 | 217.9 | 0.00 | 2.069 | 0.90 | 958276.9 | False | succeeded |
| 2000000 | quantiles | 7.124 | 176.5 | 193.3 | 0.00 | 1.723 | 3.19 | 280736.5 | False | succeeded |
| 2000000 | sample_5pct | 3.051 | 253.8 | 260.9 | 0.00 | 2.478 | 0.89 | 655629.7 | False | succeeded |

## Profiling

Measured on commit `df11042c1697cf14e1ed865029d408e423db0fdf` with working tree `clean`.

| Rows | Memory GB | Wall s (median) | Peak RSS MB | Peak temp MB | Queries | Rows/s | Status |
|---:|---:|---:|---:|---:|---:|---:|---|
| 100000 | 2 | 9.389 | 235.9 | 0.06 | 28 | 10650.9 | succeeded |
| 100000 | 3 | 9.496 | 239.6 | 0.06 | 28 | 10530.9 | succeeded |
| 500000 | 2 | 17.334 | 592.6 | 0.06 | 28 | 28845.5 | succeeded |
| 500000 | 3 | 17.694 | 590.1 | 0.06 | 28 | 28258.9 | succeeded |
| 1000000 | 2 | 23.234 | 648.0 | 0.06 | 28 | 43039.9 | succeeded |
| 1000000 | 3 | 23.925 | 664.3 | 0.06 | 28 | 41797.7 | succeeded |
| 2000000 | 2 | 31.872 | 1054.5 | 0.06 | 28 | 62750.2 | succeeded |
| 2000000 | 3 | 34.206 | 1057.1 | 0.06 | 28 | 58469.8 | succeeded |

2M cache-hit profile/classify median: 0.079 s.
2M ground-truth classification: 50 comparisons; 0 disagreements.
2M duplicate summary: 0 full-row duplicates; 9959 excluding identifiers (0.004980).
## Preprocessing

Historical preprocessing runs measured on commit `9e89002d71562cd59f014850269fb71cfd920226`; working tree dirty flag `False`. Training measurements below use the current benchmark commit.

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

## Training

Measured on commit `386a97d801090ffbfbcec0a85852f66d0e4f9fe2`; working tree `clean`.

Preparation (ingest/profile/classify/plan/split) is outside the operation wall timer. Process-tree peak RSS covers the whole worker process, including setup.

| Rows | GB | Model | Wall s (median) | Peak RSS MB | RSS / budget | Mode / train rows | Validation primary metric | Estimate MB / actual MB (ratio) | Status |
|---:|---:|---|---:|---:|---:|---|---:|---:|---|
| 100000 | 2 | dummy | 3.611 | 294.3 | 0.144 | IN_MEMORY / 60000 | 0.15050 (average_precision) | 392.1 / 294.3 (1.332) | succeeded |
| 100000 | 2 | lightgbm | 4.102 | 319.3 | 0.156 | IN_MEMORY / 60000 | 0.32909 (average_precision) | 377.9 / 319.3 (1.184) | succeeded |
| 100000 | 2 | logistic | 5.185 | 317.8 | 0.155 | IN_MEMORY / 60000 | 0.15076 (average_precision) | 392.1 / 317.8 (1.234) | succeeded |
| 100000 | 3 | dummy | 3.754 | 294.8 | 0.096 | IN_MEMORY / 60000 | 0.15050 (average_precision) | 392.1 / 294.8 (1.330) | succeeded |
| 100000 | 3 | lightgbm | 3.791 | 320.5 | 0.104 | IN_MEMORY / 60000 | 0.32909 (average_precision) | 377.9 / 320.5 (1.179) | succeeded |
| 100000 | 3 | logistic | 4.591 | 311.2 | 0.101 | IN_MEMORY / 60000 | 0.15076 (average_precision) | 392.1 / 311.2 (1.260) | succeeded |
| 500000 | 2 | dummy | 8.067 | 557.0 | 0.272 | IN_MEMORY / 300000 | 0.15110 (average_precision) | 833.1 / 557.0 (1.496) | succeeded |
| 500000 | 2 | lightgbm | 10.354 | 631.0 | 0.308 | IN_MEMORY / 300000 | 0.33256 (average_precision) | 762.8 / 631.0 (1.209) | succeeded |
| 500000 | 2 | logistic | 12.751 | 748.8 | 0.366 | IN_MEMORY / 300000 | 0.33336 (average_precision) | 833.1 / 748.8 (1.113) | succeeded |
| 500000 | 3 | dummy | 16.021 | 554.7 | 0.181 | IN_MEMORY / 300000 | 0.15110 (average_precision) | 833.1 / 554.7 (1.502) | succeeded |
| 500000 | 3 | lightgbm | 10.704 | 638.2 | 0.208 | IN_MEMORY / 300000 | 0.33256 (average_precision) | 762.8 / 638.2 (1.195) | succeeded |
| 500000 | 3 | logistic | 20.859 | 710.4 | 0.231 | IN_MEMORY / 300000 | 0.33336 (average_precision) | 833.1 / 710.4 (1.173) | succeeded |
| 1000000 | 2 | dummy | 16.090 | 890.0 | 0.435 | IN_MEMORY / 600000 | 0.15045 (average_precision) | 1385.6 / 890.0 (1.557) | succeeded |
| 1000000 | 2 | lightgbm | 18.508 | 885.7 | 0.432 | IN_MEMORY / 600000 | 0.33273 (average_precision) | 1244.0 / 885.7 (1.405) | succeeded |
| 1000000 | 2 | logistic | 21.402 | 1240.3 | 0.606 | IN_MEMORY / 600000 | 0.15045 (average_precision) | 1385.6 / 1240.3 (1.117) | succeeded |
| 1000000 | 3 | dummy | 17.092 | 890.2 | 0.290 | IN_MEMORY / 600000 | 0.15045 (average_precision) | 1385.6 / 890.2 (1.557) | succeeded |
| 1000000 | 3 | lightgbm | 18.697 | 891.1 | 0.290 | IN_MEMORY / 600000 | 0.33273 (average_precision) | 1244.0 / 891.1 (1.396) | succeeded |
| 1000000 | 3 | logistic | 21.064 | 1221.4 | 0.398 | IN_MEMORY / 600000 | 0.15045 (average_precision) | 1385.6 / 1221.4 (1.134) | succeeded |
| 2000000 | 2 | dummy | 13.901 | 942.6 | 0.460 | SAMPLED / 445565 | 0.15024 (average_precision) | 1433.6 / 942.6 (1.521) | succeeded |
| 2000000 | 2 | lightgbm | 20.585 | 968.7 | 0.473 | SAMPLED / 535401 | 0.33233 (average_precision) | 1433.6 / 968.7 (1.480) | succeeded |
| 2000000 | 2 | logistic | 24.506 | 1122.6 | 0.548 | SAMPLED / 445565 | 0.33444 (average_precision) | 1433.6 / 1122.6 (1.277) | succeeded |
| 2000000 | 3 | dummy | 25.951 | 1312.7 | 0.427 | SAMPLED / 958545 | 0.15024 (average_precision) | 2150.4 / 1312.7 (1.638) | succeeded |
| 2000000 | 3 | lightgbm | 37.870 | 1519.7 | 0.495 | SAMPLED / 1151811 | 0.33301 (average_precision) | 2150.4 / 1519.7 (1.415) | succeeded |
| 2000000 | 3 | logistic | 34.685 | 1929.0 | 0.628 | SAMPLED / 958545 | 0.15023 (average_precision) | 2150.4 / 1929.0 (1.115) | succeeded |

2M training stage breakdown at 3 GB (median wall; maximum in-process stage RSS):

| Model | Stage | Wall s | Peak RSS MB |
|---|---|---:|---:|
| dummy | load_train | 2.226 | 935.9 |
| dummy | fit_preprocessor | 15.725 | 1308.1 |
| dummy | transform_train | 4.433 | 1197.2 |
| dummy | load_valid | 1.211 | 1006.6 |
| dummy | transform_valid | 1.957 | 1156.4 |
| dummy | fit_model | 0.033 | 923.2 |
| dummy | predict_valid | 0.231 | 949.1 |
| lightgbm | load_train | 2.552 | 1080.8 |
| lightgbm | fit_preprocessor | 7.431 | 1515.0 |
| lightgbm | transform_train | 3.357 | 851.4 |
| lightgbm | load_valid | 1.234 | 836.1 |
| lightgbm | transform_valid | 1.228 | 789.7 |
| lightgbm | fit_model | 19.004 | 1381.4 |
| lightgbm | predict_valid | 2.665 | 899.8 |
| logistic | load_train | 2.313 | 935.1 |
| logistic | fit_preprocessor | 15.344 | 1307.6 |
| logistic | transform_train | 4.497 | 1197.8 |
| logistic | load_valid | 1.215 | 1011.3 |
| logistic | transform_valid | 1.997 | 1156.6 |
| logistic | fit_model | 8.235 | 1945.6 |
| logistic | predict_valid | 0.935 | 1139.1 |

## M0 exit criterion

| Rows | Memory GB | Scenario | Wall s median | Peak RSS MB | Peak temp dir MB | Status |
|---:|---:|---|---:|---:|---:|---|
| 2,000,000 | 3 | row_count_schema | 1.800 | 110.3 | 0.00 | succeeded |

## Dataset result validation

| Check | Result | Observed |
|---|---|---|
| null_minmax_mean null fractions | PASS | max_abs_delta=0.000359; columns=50 |
| null_minmax_mean constant and customer_id bounds | PASS | constant_min=1.0; constant_max=1.0; customer_id_min=0; customer_id_max=1999999; rows=2000000 |
| approx_distinct customer_id within 5% | FAIL | observed=1866926; expected=2000000; relative_error=0.066537 |
| approx_distinct constant column | PASS | observed=1; expected=1 |
| approx_distinct high-cardinality columns | PASS | observed={'email_domain_id': 53424, 'merchant_id': 53424}; expected_ranges={'email_domain_id': (45000.0, 55000.00000000001), 'merchant_id': (44999.999999999985, 54999.999999999985)} |
| quantiles monotonic | PASS | columns_checked=34; violations={} |
| corr_matrix values within [-1, 1] | FAIL | pairs=465; undefined_or_out_of_range=37; examples=[('customer_id', 'customer_id'), ('customer_id', 'constant_value'), ('normal_01', 'constant_value')] |
| corr_matrix diagonal equals 1 | FAIL | diagonal_failures={'constant_value': nan} |
| corr_matrix symmetric | FAIL | symmetry_failures=30; examples=[('customer_id', 'constant_value', nan, nan), ('normal_01', 'constant_value', nan, nan), ('normal_02', 'constant_value', nan, nan)] |
| exact_distinct_target | PASS | target=churn; distinct=2 |
| sample_5pct size and determinism | PASS | sample_rows=100247; expected=100000; repeat_equal=True |
| projection_read | PASS | columns=10; rows=2000000; expected_rows=2000000 |

## Low-memory stress outcomes

| Scenario | Memory GB | Repeat | Status | Process killed | Error |
|---|---:|---:|---|---|---|
| null_minmax_mean | 0.25 | 0 | succeeded | False | — |
| null_minmax_mean | 0.25 | 1 | succeeded | False | — |
| null_minmax_mean | 0.25 | 2 | succeeded | False | — |
| quantiles | 0.25 | 0 | succeeded | False | — |
| quantiles | 0.25 | 1 | succeeded | False | — |
| quantiles | 0.25 | 2 | succeeded | False | — |
| corr_matrix | 0.25 | 0 | succeeded | False | — |
| corr_matrix | 0.25 | 1 | succeeded | False | — |
| corr_matrix | 0.25 | 2 | succeeded | False | — |
| exact_distinct_target | 0.25 | 0 | succeeded | False | — |
| exact_distinct_target | 0.25 | 1 | succeeded | False | — |
| exact_distinct_target | 0.25 | 2 | succeeded | False | — |
| projection_read | 0.25 | 0 | succeeded | False | — |
| projection_read | 0.25 | 1 | succeeded | False | — |
| projection_read | 0.25 | 2 | succeeded | False | — |
| sample_5pct | 0.25 | 0 | succeeded | False | — |
| sample_5pct | 0.25 | 1 | succeeded | False | — |
| sample_5pct | 0.25 | 2 | succeeded | False | — |
| null_minmax_mean | 0.1 | 0 | succeeded | False | — |
| null_minmax_mean | 0.1 | 1 | succeeded | False | — |
| null_minmax_mean | 0.1 | 2 | succeeded | False | — |
| quantiles | 0.1 | 0 | succeeded | False | — |
| quantiles | 0.1 | 1 | succeeded | False | — |
| quantiles | 0.1 | 2 | succeeded | False | — |
| corr_matrix | 0.1 | 0 | succeeded | False | — |
| corr_matrix | 0.1 | 1 | succeeded | False | — |
| corr_matrix | 0.1 | 2 | succeeded | False | — |
| exact_distinct_target | 0.1 | 0 | succeeded | False | — |
| exact_distinct_target | 0.1 | 1 | succeeded | False | — |
| exact_distinct_target | 0.1 | 2 | succeeded | False | — |
| projection_read | 0.1 | 0 | succeeded | False | — |
| projection_read | 0.1 | 1 | succeeded | False | — |
| projection_read | 0.1 | 2 | succeeded | False | — |
| sample_5pct | 0.1 | 0 | succeeded | False | — |
| sample_5pct | 0.1 | 1 | succeeded | False | — |
| sample_5pct | 0.1 | 2 | succeeded | False | — |

## Spill detector probe

| Probe | Rows | Memory GB | Result | Peak temp dir MB | Detail |
|---|---:|---:|---|---:|---|
| Unique-key group-by | 100000 | 0.01 | succeeded | 0.00 | returned 100000 rows |
| Unique-key group-by | 2000000 | 0.01 | failed_typed | n/a | DuckDB query failed; DuckDB cause: Out of Memory Error: failed to allocate data of size 4.0 MiB (6.6 MiB/9.5 MiB used) |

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

## Out-of-core vs in-memory (M4)

Not measured yet (milestone M1+).

| Rows | Mode | Peak RSS MB | Train s | Metric | Delta vs in-memory |
|---:|---|---:|---:|---:|---:|
| 2M | | | | | |

## End-to-end

Measured on commit `62b46fea29b7658754fb79ce396b4495694a5549`; working tree dirty flag `False`.

Each row is one subprocess trial; total wall time includes worker startup and orchestration. The 2M cases have three trials per budget.

| Rows | GB | Trial | Total wall s | Operation s | Peak RSS MB | RSS / budget | Mode / rows used | Winner | Validation primary | Test primary | Artifact MB | Status |
|---:|---:|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|
| 100000 | 2 | 1 | 32.043 | 27.615 | 729.3 | 0.356 | IN_MEMORY / 60000 | logistic | 0.33223251812111887 | 0.3375672672362123 | 2.65 | succeeded |
| 100000 | 3 | 1 | 32.184 | 27.682 | 708.3 | 0.231 | IN_MEMORY / 60000 | logistic | 0.33223251812111887 | 0.3375672672362123 | 2.65 | succeeded |
| 1000000 | 2 | 1 | 86.398 | 81.818 | 2452.6 | 1.198 | IN_MEMORY / 600000 | lightgbm | 0.3327280671033257 | 0.3305708273755464 | 2.81 | succeeded |
| 1000000 | 3 | 1 | 99.608 | 95.116 | 2491.8 | 0.811 | IN_MEMORY / 600000 | logistic | 0.33345095098275995 | 0.33170050629958125 | 2.65 | succeeded |
| 2000000 | 2 | 1 | 105.527 | 101.001 | 1995.0 | 0.974 | SAMPLED / 445565 | lightgbm | 0.3323260785093919 | 0.3336948993471936 | 2.78 | succeeded |
| 2000000 | 2 | 2 | 123.386 | 119.036 | 2170.4 | 1.060 | SAMPLED / 445565 | logistic | 0.3342459695405892 | 0.3350767769983686 | 2.65 | succeeded |
| 2000000 | 2 | 3 | 123.829 | 119.320 | 2083.8 | 1.017 | SAMPLED / 445565 | logistic | 0.3342459695405892 | 0.3350767769983686 | 2.65 | succeeded |
| 2000000 | 3 | 1 | 137.281 | 132.810 | 3076.2 | 1.001 | SAMPLED / 958545 | lightgbm | 0.3329271797495422 | 0.3341729422250374 | 2.81 | succeeded |
| 2000000 | 3 | 2 | 137.036 | 132.378 | 2864.9 | 0.933 | SAMPLED / 958545 | lightgbm | 0.3329271797495422 | 0.3341729422250374 | 2.81 | succeeded |
| 2000000 | 3 | 3 | 134.846 | 130.261 | 2872.6 | 0.935 | SAMPLED / 958545 | lightgbm | 0.3329271797495422 | 0.3341729422250374 | 2.81 | succeeded |

Per-run stage wall times:

| Rows | GB | Trial | Register | Profile + problem | Plan | Dummy | Logistic | LightGBM | Final test | Package |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 100000 | 2 | 1 | 0.270 | 4.177 | 0.016 | 3.801 | 7.585 | 6.578 | 4.310 | 0.532 |
| 100000 | 3 | 1 | 0.268 | 4.194 | 0.016 | 3.803 | 7.837 | 6.329 | 4.319 | 0.566 |
| 1000000 | 2 | 1 | 1.895 | 13.667 | 0.018 | 5.569 | 0.000 | 24.247 | 7.598 | 0.552 |
| 1000000 | 3 | 1 | 1.878 | 13.431 | 0.018 | 5.572 | 38.902 | 24.254 | 10.126 | 0.560 |
| 2000000 | 2 | 1 | 3.565 | 22.594 | 0.022 | 7.340 | 0.000 | 28.045 | 11.128 | 0.569 |
| 2000000 | 2 | 2 | 3.564 | 22.758 | 0.018 | 7.336 | 41.193 | 27.808 | 15.409 | 0.572 |
| 2000000 | 2 | 3 | 3.645 | 23.236 | 0.019 | 7.332 | 40.921 | 27.792 | 15.414 | 0.577 |
| 2000000 | 3 | 1 | 3.669 | 23.024 | 0.017 | 7.344 | 0.000 | 41.235 | 11.378 | 0.549 |
| 2000000 | 3 | 2 | 3.587 | 23.091 | 0.016 | 7.589 | 0.000 | 40.690 | 11.370 | 0.599 |
| 2000000 | 3 | 3 | 3.545 | 22.489 | 0.018 | 7.336 | 0.000 | 39.922 | 11.639 | 0.583 |

Per-model validation results and generated training stage times:

| Rows | GB | Trial | Dummy AP | Logistic AP | Logistic n_iter | Logistic converged | LightGBM AP | Dummy train s | Logistic train s | LightGBM train s | Winner | Test AP |
|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---|---:|
| 100000 | 2 | 1 | 0.150500 | 0.332233 | 28 | true | 0.329196 | 3.801 | 7.585 | 6.578 | logistic | 0.337567 |
| 100000 | 3 | 1 | 0.150500 | 0.332233 | 28 | true | 0.329196 | 3.803 | 7.837 | 6.329 | logistic | 0.337567 |
| 1000000 | 2 | 1 | 0.150450 | failed | n/a | n/a | 0.332728 | 5.569 | 0.000 | 24.247 | lightgbm | 0.330571 |
| 1000000 | 3 | 1 | 0.150450 | 0.333451 | 26 | true | 0.332728 | 5.572 | 38.902 | 24.254 | logistic | 0.331701 |
| 2000000 | 2 | 1 | 0.150245 | failed | n/a | n/a | 0.332326 | 7.340 | 0.000 | 28.045 | lightgbm | 0.333695 |
| 2000000 | 2 | 2 | 0.150245 | 0.334246 | 22 | true | 0.332326 | 7.336 | 41.193 | 27.808 | logistic | 0.335077 |
| 2000000 | 2 | 3 | 0.150245 | 0.334246 | 22 | true | 0.332326 | 7.332 | 40.921 | 27.792 | logistic | 0.335077 |
| 2000000 | 3 | 1 | 0.150245 | failed | n/a | n/a | 0.332927 | 7.344 | 0.000 | 41.235 | lightgbm | 0.334173 |
| 2000000 | 3 | 2 | 0.150245 | failed | n/a | n/a | 0.332927 | 7.589 | 0.000 | 40.690 | lightgbm | 0.334173 |
| 2000000 | 3 | 3 | 0.150245 | failed | n/a | n/a | 0.332927 | 7.336 | 0.000 | 39.922 | lightgbm | 0.334173 |

2M package-source round trip: lightgbm, 39.071 s; validation metrics exact=True, prediction sample exact=True (1000 rows), measured on `62b46fea29b7658754fb79ce396b4495694a5549` with dirty flag `False`.
