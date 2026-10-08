# Benchmarks

Measured on commit `c3dd271b1644af57cf3784a9429df84e7586f1b2` at 2026-10-08T14:04:02.391887+00:00.

## Method

Synthetic Parquet datasets are generated in chunks. Each engine scenario runs in its own subprocess; RSS and CPU are sampled across the process tree. The worker samples total bytes in DuckDB's temp directory at the same interval; a peak above 1 MiB marks a spill.

## Environment

| Item | Value |
|---|---|
| CPU / cores | Intel64 Family 6 Model 154 Stepping 4, GenuineIntel / 10 physical / 12 logical |
| RAM | 7.73 GiB |
| Disk total / free | 322.69 / 190.18 GiB |
| OS | Windows-11-10.0.26300-SP0 |
| Python | 3.12.10 |
| DuckDB / PyArrow / LightGBM | 1.5.6 / 25.0.1 / 4.7.0 |
| NumPy / scikit-learn / Glassbox | 2.5.3 / 1.9.1 / 0.0.1 |
| Memory budgets | 3.0, 2.0, 1.0, 0.5, 0.25, 0.1 GB |
| Git commit | `c3dd271b1644af57cf3784a9429df84e7586f1b2` |
| Working tree at measurement | working tree: clean |

## Engine scan scenarios

Engine scan results carried forward from commit `3d7db61702e115745ce2fd02235f2c08f106f1c8` measured at 2026-10-08T13:08:35.301361+05:30; hashing diagnostics and memory calibration below are from the current clean run.

### Memory budget: 3.0 GB

| Rows | Scenario | Wall s (median) | Peak RSS MB | OS peak working set MB | Peak temp dir MB | RSS / budget | CPU util | Rows/s | Spilled? | Status |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 1000000 | approx_distinct | 2.099 | 161.6 | 170.4 | 0.00 | 0.053 | 1.26 | 476483.0 | False | succeeded |
| 1000000 | corr_matrix | 5.050 | 169.4 | 180.9 | 0.00 | 0.055 | 2.51 | 198026.0 | False | succeeded |
| 1000000 | exact_distinct_all | 3.732 | 592.9 | 602.2 | 0.00 | 0.193 | 2.15 | 267971.3 | False | succeeded |
| 1000000 | exact_distinct_target | 1.671 | 146.0 | 162.7 | 0.00 | 0.048 | 0.87 | 598398.4 | False | succeeded |
| 1000000 | exact_duplicates | 2.536 | 581.0 | 584.6 | 0.00 | 0.189 | 1.67 | 394295.7 | False | succeeded |
| 1000000 | null_minmax_mean | 2.265 | 203.2 | 219.1 | 0.00 | 0.066 | 1.50 | 441461.4 | False | succeeded |
| 1000000 | projection_read | 1.828 | 164.8 | 166.3 | 0.00 | 0.054 | 0.80 | 547066.2 | False | succeeded |
| 1000000 | quantiles | 4.770 | 171.7 | 177.3 | 0.00 | 0.056 | 2.52 | 209654.5 | False | succeeded |
| 1000000 | row_count_schema | 1.615 | 108.5 | 114.0 | 0.00 | 0.035 | 0.75 | 619125.9 | False | succeeded |
| 1000000 | sample_5pct | 2.254 | 216.5 | 224.5 | 0.00 | 0.070 | 0.89 | 443607.7 | False | succeeded |
| 2000000 | approx_distinct | 2.417 | 171.8 | 179.5 | 0.00 | 0.056 | 1.65 | 827518.0 | False | succeeded |
| 2000000 | corr_matrix | 7.647 | 183.2 | 193.3 | 0.00 | 0.060 | 3.11 | 261528.1 | False | succeeded |
| 2000000 | exact_distinct_all | 5.404 | 825.8 | 831.9 | 0.00 | 0.269 | 2.83 | 370083.4 | False | succeeded |
| 2000000 | exact_distinct_target | 1.675 | 170.1 | 190.7 | 0.00 | 0.055 | 0.89 | 1194326.2 | False | succeeded |
| 2000000 | exact_duplicates | 3.496 | 978.5 | 989.2 | 0.00 | 0.319 | 2.34 | 572006.7 | False | succeeded |
| 2000000 | null_minmax_mean | 3.016 | 216.8 | 228.5 | 0.00 | 0.071 | 2.00 | 663177.9 | False | succeeded |
| 2000000 | projection_read | 2.044 | 210.5 | 218.1 | 0.00 | 0.069 | 0.86 | 978309.2 | False | succeeded |
| 2000000 | quantiles | 7.092 | 178.8 | 184.8 | 0.00 | 0.058 | 3.18 | 281995.6 | False | succeeded |
| 2000000 | row_count_schema | 1.568 | 108.2 | 115.0 | 0.00 | 0.035 | 0.70 | 1275264.6 | False | succeeded |
| 2000000 | sample_5pct | 2.938 | 251.7 | 258.3 | 0.00 | 0.082 | 0.87 | 680778.2 | False | succeeded |

### Memory budget: 1.0 GB

| Rows | Scenario | Wall s (median) | Peak RSS MB | OS peak working set MB | Peak temp dir MB | RSS / budget | CPU util | Rows/s | Spilled? | Status |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 1000000 | approx_distinct | 2.101 | 155.5 | 171.7 | 0.00 | 0.152 | 1.34 | 475904.5 | False | succeeded |
| 1000000 | corr_matrix | 5.036 | 170.0 | 180.9 | 0.00 | 0.166 | 2.55 | 198587.8 | False | succeeded |
| 1000000 | exact_distinct_all | 3.389 | 409.5 | 425.0 | 0.00 | 0.400 | 2.19 | 295057.4 | False | succeeded |
| 1000000 | exact_distinct_target | 1.679 | 140.8 | 156.8 | 0.00 | 0.138 | 0.74 | 595581.0 | False | succeeded |
| 1000000 | exact_duplicates | 2.601 | 571.2 | 576.8 | 0.00 | 0.558 | 1.64 | 384491.1 | False | succeeded |
| 1000000 | null_minmax_mean | 2.306 | 201.9 | 211.5 | 0.00 | 0.197 | 1.57 | 433694.0 | False | succeeded |
| 1000000 | projection_read | 1.837 | 161.6 | 173.9 | 0.00 | 0.158 | 0.86 | 544274.6 | False | succeeded |
| 1000000 | quantiles | 4.799 | 174.6 | 181.4 | 0.00 | 0.171 | 2.57 | 208363.0 | False | succeeded |
| 1000000 | row_count_schema | 1.615 | 108.0 | 112.0 | 0.00 | 0.105 | 0.79 | 619287.0 | False | succeeded |
| 1000000 | sample_5pct | 2.256 | 215.4 | 234.2 | 0.00 | 0.210 | 0.86 | 443234.0 | False | succeeded |
| 2000000 | approx_distinct | 2.478 | 167.8 | 179.2 | 0.00 | 0.164 | 1.77 | 807209.8 | False | succeeded |
| 2000000 | corr_matrix | 7.642 | 184.9 | 188.5 | 0.00 | 0.181 | 3.08 | 261704.2 | False | succeeded |
| 2000000 | exact_distinct_all | 5.237 | 675.7 | 680.9 | 0.00 | 0.660 | 2.76 | 381895.3 | False | succeeded |
| 2000000 | exact_distinct_target | 1.680 | 153.8 | 187.1 | 0.00 | 0.150 | 0.89 | 1190520.1 | False | succeeded |
| 2000000 | exact_duplicates | 5.320 | 1028.0 | 1034.5 | 154.03 | 1.004 | 2.50 | 375919.8 | True | spilled |
| 2000000 | null_minmax_mean | 2.796 | 215.1 | 222.1 | 0.00 | 0.210 | 2.06 | 715329.0 | False | succeeded |
| 2000000 | projection_read | 2.082 | 212.6 | 215.4 | 0.00 | 0.208 | 0.88 | 960700.4 | False | succeeded |
| 2000000 | quantiles | 7.149 | 178.7 | 188.4 | 0.00 | 0.174 | 3.17 | 279751.0 | False | succeeded |
| 2000000 | row_count_schema | 1.784 | 109.1 | 115.7 | 0.00 | 0.107 | 0.74 | 1120798.3 | False | succeeded |
| 2000000 | sample_5pct | 2.997 | 250.3 | 258.9 | 0.00 | 0.244 | 0.95 | 667297.0 | False | succeeded |

### Memory budget: 0.5 GB

| Rows | Scenario | Wall s (median) | Peak RSS MB | OS peak working set MB | Peak temp dir MB | RSS / budget | CPU util | Rows/s | Spilled? | Status |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 2000000 | corr_matrix | 7.687 | 185.1 | 197.5 | 0.00 | 0.361 | 3.08 | 260169.7 | False | succeeded |
| 2000000 | exact_distinct_all | 6.149 | 649.5 | 656.6 | 25.19 | 1.268 | 2.84 | 319226.7 | True | failed_typed |
| 2000000 | exact_distinct_target | 1.674 | 157.6 | 182.8 | 0.00 | 0.308 | 0.92 | 1194814.1 | False | succeeded |
| 2000000 | exact_duplicates | 4.933 | 659.9 | 663.0 | 453.19 | 1.289 | 2.44 | 405454.9 | True | spilled |
| 2000000 | null_minmax_mean | 2.941 | 217.1 | 220.2 | 0.00 | 0.424 | 2.03 | 680134.6 | False | succeeded |
| 2000000 | projection_read | 2.038 | 209.9 | 216.1 | 0.00 | 0.410 | 0.88 | 981432.8 | False | succeeded |
| 2000000 | quantiles | 7.104 | 181.7 | 185.5 | 0.00 | 0.355 | 3.20 | 281529.1 | False | succeeded |
| 2000000 | sample_5pct | 2.986 | 251.1 | 261.3 | 0.00 | 0.490 | 0.93 | 669815.3 | False | succeeded |

### Memory budget: 0.25 GB

| Rows | Scenario | Wall s (median) | Peak RSS MB | OS peak working set MB | Peak temp dir MB | RSS / budget | CPU util | Rows/s | Spilled? | Status |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 2000000 | corr_matrix | 7.639 | 185.1 | 191.4 | 0.00 | 0.723 | 3.09 | 261830.2 | False | succeeded |
| 2000000 | exact_distinct_all | 2.470 | 362.5 | 372.8 | 0.00 | 1.416 | 1.84 | 0.0 | False | failed_typed |
| 2000000 | exact_distinct_target | 1.734 | 174.2 | 182.6 | 0.00 | 0.680 | 0.94 | 1153218.0 | False | succeeded |
| 2000000 | exact_duplicates | 4.870 | 433.0 | 443.5 | 498.56 | 1.692 | 2.51 | 410660.9 | True | spilled |
| 2000000 | null_minmax_mean | 2.786 | 218.7 | 224.6 | 0.00 | 0.854 | 2.05 | 717958.1 | False | succeeded |
| 2000000 | projection_read | 2.041 | 210.0 | 217.2 | 0.00 | 0.820 | 0.83 | 980133.9 | False | succeeded |
| 2000000 | quantiles | 7.081 | 182.9 | 190.7 | 0.00 | 0.715 | 3.16 | 282453.0 | False | succeeded |
| 2000000 | sample_5pct | 2.982 | 247.4 | 263.7 | 0.00 | 0.966 | 0.91 | 670725.4 | False | succeeded |

### Memory budget: 0.1 GB

| Rows | Scenario | Wall s (median) | Peak RSS MB | OS peak working set MB | Peak temp dir MB | RSS / budget | CPU util | Rows/s | Spilled? | Status |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 2000000 | corr_matrix | 7.600 | 184.6 | 193.9 | 0.00 | 1.803 | 3.07 | 263154.1 | False | succeeded |
| 2000000 | exact_distinct_all | 1.983 | 170.2 | 202.1 | 0.00 | 1.662 | 1.31 | 0.0 | False | failed_typed |
| 2000000 | exact_distinct_target | 1.714 | 163.6 | 183.5 | 0.00 | 1.598 | 0.90 | 1167097.6 | False | succeeded |
| 2000000 | exact_duplicates | 2.524 | 280.7 | 294.6 | 210.03 | 2.741 | 1.69 | 0.0 | True | failed_typed |
| 2000000 | null_minmax_mean | 2.786 | 214.2 | 228.7 | 0.00 | 2.092 | 2.08 | 717991.8 | False | succeeded |
| 2000000 | projection_read | 2.030 | 210.5 | 216.5 | 0.00 | 2.056 | 0.84 | 985002.9 | False | succeeded |
| 2000000 | quantiles | 7.095 | 181.8 | 195.9 | 0.00 | 1.776 | 3.17 | 281902.0 | False | succeeded |
| 2000000 | sample_5pct | 2.991 | 251.2 | 264.6 | 0.00 | 2.454 | 0.92 | 668783.0 | False | succeeded |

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

### Profiler stage timings

Before values are the instrumented pre-optimization runs (dirty tree); after values are clean-tree post-commit runs. RSS is the maximum sampled RSS for that stage.

| Phase | Rows | Stage | Wall s | Peak RSS MB |
|---|---:|---|---:|---:|
| before | 100000 | aggregate_batch_numeric_1 | 2.360 | 231.7 |
| before | 100000 | aggregate_batch_numeric_2 | 1.467 | 179.9 |
| before | 100000 | aggregate_batch_simple_1 | 0.037 | 125.6 |
| before | 100000 | aggregate_batch_string_1 | 0.231 | 145.5 |
| before | 100000 | cache_read | 0.006 | 111.4 |
| before | 100000 | cache_write | 0.023 | 127.9 |
| before | 100000 | classification_and_datetime_parsing | 9.672 | 365.5 |
| before | 100000 | classification_ledger_writing | 0.501 | 205.4 |
| before | 100000 | distinct_counts_and_quantiles | 0.006 | 123.1 |
| before | 100000 | duplicates | 0.401 | 192.1 |
| before | 100000 | ledger_writing | 0.001 | 127.6 |
| before | 100000 | row_count | 0.003 | 111.7 |
| before | 100000 | sample | 0.115 | 144.5 |
| before | 100000 | schema | 1.026 | 111.3 |
| before | 100000 | top_values | 0.266 | 124.3 |
| before | 2000000 | aggregate_batch_numeric_1 | 12.545 | 656.5 |
| before | 2000000 | aggregate_batch_numeric_2 | 7.496 | 414.7 |
| before | 2000000 | aggregate_batch_simple_1 | 0.147 | 176.4 |
| before | 2000000 | aggregate_batch_string_1 | 1.614 | 350.8 |
| before | 2000000 | cache_read | 0.005 | 112.6 |
| before | 2000000 | cache_write | 0.023 | 162.3 |
| before | 2000000 | classification_and_datetime_parsing | 23.811 | 624.1 |
| before | 2000000 | classification_ledger_writing | 3.215 | 1025.5 |
| before | 2000000 | distinct_counts_and_quantiles | 0.007 | 176.4 |
| before | 2000000 | duplicates | 3.818 | 1042.8 |
| before | 2000000 | ledger_writing | 0.001 | 161.8 |
| before | 2000000 | row_count | 0.004 | 112.9 |
| before | 2000000 | sample | 0.991 | 471.1 |
| before | 2000000 | schema | 0.759 | 112.5 |
| before | 2000000 | top_values | 0.647 | 180.7 |
| after | 100000 | aggregate_batch_numeric_1 | 2.284 | 234.9 |
| after | 100000 | aggregate_batch_numeric_2 | 1.891 | 180.9 |
| after | 100000 | aggregate_batch_simple_1 | 0.044 | 126.8 |
| after | 100000 | aggregate_batch_string_1 | 0.278 | 146.5 |
| after | 100000 | cache_read | 0.006 | 78.4 |
| after | 100000 | cache_write | 0.029 | 125.1 |
| after | 100000 | classification_and_datetime_parsing | 2.747 | 198.3 |
| after | 100000 | classification_ledger_writing | 0.492 | 226.0 |
| after | 100000 | classifier_cache_read | 0.019 | 122.4 |
| after | 100000 | classifier_cache_write | 0.024 | 157.9 |
| after | 100000 | classifier_sample_mode_shares | 0.872 | 185.5 |
| after | 100000 | datetime_parsing_and_text_scan | 1.713 | 198.3 |
| after | 100000 | distinct_counts | 0.021 | 124.3 |
| after | 100000 | duplicates | 0.001 | 124.8 |
| after | 100000 | duplicates_cache_read | 0.018 | 157.0 |
| after | 100000 | duplicates_cache_write | 0.020 | 162.1 |
| after | 100000 | duplicates_excluding_identifiers | 0.450 | 226.0 |
| after | 100000 | ledger_writing | 0.001 | 124.8 |
| after | 100000 | quantiles | 0.014 | 123.8 |
| after | 100000 | row_count | 0.003 | 111.8 |
| after | 100000 | sample | 0.098 | 146.2 |
| after | 100000 | schema | 1.026 | 111.5 |
| after | 100000 | top_values | 0.320 | 125.5 |
| after | 100000 | engine_top_values queries (sum) | 0.291 | 125.5 |
| after | 2000000 | aggregate_batch_numeric_1 | 12.111 | 675.0 |
| after | 2000000 | aggregate_batch_numeric_2 | 7.052 | 411.1 |
| after | 2000000 | aggregate_batch_simple_1 | 0.158 | 177.5 |
| after | 2000000 | aggregate_batch_string_1 | 1.379 | 350.1 |
| after | 2000000 | cache_read | 0.005 | 78.3 |
| after | 2000000 | cache_write | 0.022 | 181.6 |
| after | 2000000 | classification_and_datetime_parsing | 6.480 | 310.0 |
| after | 2000000 | classification_ledger_writing | 3.184 | 1056.5 |
| after | 2000000 | classifier_cache_read | 0.013 | 163.6 |
| after | 2000000 | classifier_cache_write | 0.023 | 207.4 |
| after | 2000000 | classifier_sample_mode_shares | 3.461 | 310.0 |
| after | 2000000 | datetime_parsing_and_text_scan | 2.832 | 286.8 |
| after | 2000000 | distinct_counts | 0.018 | 177.1 |
| after | 2000000 | duplicates | 0.000 | 181.3 |
| after | 2000000 | duplicates_cache_read | 0.013 | 207.4 |
| after | 2000000 | duplicates_cache_write | 0.021 | 217.3 |
| after | 2000000 | duplicates_excluding_identifiers | 3.143 | 1056.5 |
| after | 2000000 | ledger_writing | 0.001 | 181.3 |
| after | 2000000 | quantiles | 0.013 | 165.6 |
| after | 2000000 | row_count | 0.004 | 113.3 |
| after | 2000000 | sample | 1.037 | 545.9 |
| after | 2000000 | schema | 0.789 | 112.8 |
| after | 2000000 | top_values | 0.643 | 181.3 |
| after | 2000000 | engine_top_values queries (sum) | 0.620 | 181.3 |
## Preprocessing

Measured on commit `c3dd271b1644af57cf3784a9429df84e7586f1b2`; working tree dirty flag `False`.

| Rows | Family | Scenario | Memory GB | Wall s (median) | Peak RSS MB | Rows/s | Features | Estimate MB | Actual train input MB | Status |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| 100000 | gbdt | fit_transform | 2 | 24.440 | 322.4 | 4091.6 | 61 | 23.46 | 11.259669303894043 | succeeded |
| 100000 | gbdt | fit_transform | 3 | 16.128 | 323.1 | 6200.6 | 61 | 23.46 | 11.259669303894043 | succeeded |
| 100000 | gbdt | load_features | 2 | 11.219 | 309.3 | 8913.1 | 46 | 23.46 | 16.98184108734131 | succeeded |
| 100000 | gbdt | load_features | 3 | 15.537 | 307.3 | 6436.1 | 46 | 23.46 | 16.98184108734131 | succeeded |
| 100000 | gbdt | plan | 2 | 13.495 | 307.8 | 7410.1 | 46 | 23.46 | n/a | succeeded |
| 100000 | gbdt | plan | 3 | 13.558 | 307.0 | 7375.6 | 46 | 23.46 | n/a | succeeded |
| 100000 | linear | fit_transform | 2 | 20.836 | 324.8 | 4799.3 | 136 | 37.86 | 11.488551139831543 | succeeded |
| 100000 | linear | fit_transform | 3 | 22.523 | 328.1 | 4439.9 | 136 | 37.86 | 11.488551139831543 | succeeded |
| 100000 | linear | load_features | 2 | 15.909 | 307.1 | 6285.9 | 46 | 37.86 | 17.36331081390381 | succeeded |
| 100000 | linear | load_features | 3 | 14.795 | 309.6 | 6759.1 | 46 | 37.86 | 17.36331081390381 | succeeded |
| 100000 | linear | plan | 2 | 13.797 | 309.2 | 7247.8 | 46 | 37.86 | n/a | succeeded |
| 100000 | linear | plan | 3 | 15.001 | 319.8 | 6666.1 | 46 | 37.86 | n/a | succeeded |
| 500000 | gbdt | fit_transform | 2 | 28.296 | 757.7 | 17670.4 | 61 | 117.30 | 50.46146106719971 | succeeded |
| 500000 | gbdt | fit_transform | 3 | 30.367 | 754.0 | 16465.3 | 61 | 117.30 | 50.46146106719971 | succeeded |
| 500000 | gbdt | load_features | 2 | 21.020 | 657.2 | 23786.6 | 46 | 117.30 | 79.07181644439697 | succeeded |
| 500000 | gbdt | load_features | 3 | 28.618 | 654.2 | 17471.2 | 46 | 117.30 | 79.07181644439697 | succeeded |
| 500000 | gbdt | plan | 2 | 26.914 | 656.7 | 18577.8 | 46 | 117.30 | n/a | succeeded |
| 500000 | gbdt | plan | 3 | 30.686 | 657.5 | 16294.3 | 46 | 117.30 | n/a | succeeded |
| 500000 | linear | fit_transform | 2 | 36.942 | 709.5 | 13534.8 | 135 | 188.83 | 51.60587024688721 | succeeded |
| 500000 | linear | fit_transform | 3 | 42.966 | 712.5 | 11637.2 | 135 | 188.83 | 51.60587024688721 | succeeded |
| 500000 | linear | load_features | 2 | 24.617 | 656.5 | 20311.5 | 46 | 188.83 | 80.97916507720947 | succeeded |
| 500000 | linear | load_features | 3 | 28.830 | 642.6 | 17343.2 | 46 | 188.83 | 80.97916507720947 | succeeded |
| 500000 | linear | plan | 2 | 25.588 | 657.2 | 19540.3 | 46 | 188.83 | n/a | succeeded |
| 500000 | linear | plan | 3 | 29.139 | 606.7 | 17158.9 | 46 | 188.83 | n/a | succeeded |
| 1000000 | gbdt | fit_transform | 2 | 37.343 | 1229.6 | 26778.8 | 61 | 234.60 | 99.09921455383301 | succeeded |
| 1000000 | gbdt | fit_transform | 3 | 42.704 | 1233.9 | 23416.8 | 61 | 234.60 | 99.09921455383301 | succeeded |
| 1000000 | gbdt | load_features | 2 | 31.354 | 991.3 | 31893.4 | 46 | 234.60 | 156.31979942321777 | succeeded |
| 1000000 | gbdt | load_features | 3 | 33.350 | 990.0 | 29984.8 | 46 | 234.60 | 156.31979942321777 | succeeded |
| 1000000 | gbdt | plan | 2 | 27.500 | 721.2 | 36363.9 | 46 | 234.60 | n/a | succeeded |
| 1000000 | gbdt | plan | 3 | 28.051 | 717.0 | 35649.8 | 46 | 234.60 | n/a | succeeded |
| 1000000 | linear | fit_transform | 2 | 59.388 | 1068.3 | 16838.4 | 136 | 378.61 | 101.38803291320801 | succeeded |
| 1000000 | linear | fit_transform | 3 | 56.922 | 1067.0 | 17567.8 | 136 | 378.61 | 101.38803291320801 | succeeded |
| 1000000 | linear | load_features | 2 | 31.255 | 1015.6 | 31995.3 | 46 | 378.61 | 160.13449668884277 | succeeded |
| 1000000 | linear | load_features | 3 | 32.956 | 1002.8 | 30343.5 | 46 | 378.61 | 160.13449668884277 | succeeded |
| 1000000 | linear | plan | 2 | 27.602 | 723.6 | 36229.5 | 46 | 378.61 | n/a | succeeded |
| 1000000 | linear | plan | 3 | 26.370 | 722.0 | 37921.9 | 46 | 378.61 | n/a | succeeded |
| 2000000 | gbdt | fit_transform | 2 | 75.446 | 1839.5 | 26509.1 | 61 | 469.21 | 196.3739948272705 | succeeded |
| 2000000 | gbdt | fit_transform | 3 | 73.879 | 1911.8 | 27071.1 | 61 | 469.21 | 196.3739948272705 | succeeded |
| 2000000 | gbdt | load_features | 2 | 46.690 | 1703.0 | 42835.3 | 46 | 469.21 | 310.8150386810303 | succeeded |
| 2000000 | gbdt | load_features | 3 | 47.676 | 1715.6 | 41949.7 | 46 | 469.21 | 310.8150386810303 | succeeded |
| 2000000 | gbdt | plan | 2 | 40.096 | 1128.8 | 49879.8 | 46 | 469.21 | n/a | succeeded |
| 2000000 | gbdt | plan | 3 | 39.814 | 1130.0 | 50233.4 | 46 | 469.21 | n/a | succeeded |
| 2000000 | linear | fit_transform | 2 | 99.713 | 1888.2 | 20057.6 | 135 | 755.31 | 200.9516315460205 | succeeded |
| 2000000 | linear | fit_transform | 3 | 98.514 | 1878.0 | 20301.7 | 135 | 755.31 | 200.9516315460205 | succeeded |
| 2000000 | linear | load_features | 2 | 46.703 | 1723.7 | 42823.8 | 46 | 755.31 | 318.4444332122803 | succeeded |
| 2000000 | linear | load_features | 3 | 52.658 | 1657.2 | 37981.0 | 46 | 755.31 | 318.4444332122803 | succeeded |
| 2000000 | linear | plan | 2 | 42.839 | 1127.4 | 46686.0 | 46 | 755.31 | n/a | succeeded |
| 2000000 | linear | plan | 3 | 39.260 | 1129.0 | 50942.9 | 46 | 755.31 | n/a | succeeded |

2M fit memory check (2 GB budget):
- gbdt: estimate 469.21 MiB vs max sampled process RSS 1839.5 MiB; `check_fits` accepted the 1228.8 MiB estimate threshold. 85% process watchdog threshold: 1740.8 MiB.
- linear: estimate 755.31 MiB vs max sampled process RSS 1888.2 MiB; `check_fits` accepted the 1228.8 MiB estimate threshold. 85% process watchdog threshold: 1740.8 MiB.

## Distinct-count accuracy

| Column | Approx count | Exact count | Relative error |
|---|---:|---:|---:|
| customer_id | 1866926 | 2000000 | 0.066537 |
| days_since_signup | 4335 | 3650 | 0.187671 |
| email_domain_id | 53424 | 50000 | 0.068480 |
| event_date | 5741 | 4376 | 0.311929 |
| filler_numeric_01 | 1662969 | 1478191 | 0.125003 |
| filler_numeric_02 | 2279319 | 1866594 | 0.221111 |
| filler_numeric_03 | 2010122 | 1671569 | 0.202536 |
| filler_numeric_04 | 1322836 | 1477808 | 0.104866 |
| filler_numeric_05 | 1652244 | 1866337 | 0.114713 |
| heavy_outlier_value | 1790458 | 1672281 | 0.070668 |
| lognormal_value | 1806246 | 1753020 | 0.030362 |
| merchant_id | 53424 | 50000 | 0.068480 |
| normal_01 | 1901881 | 1963517 | 0.031391 |
| normal_02 | 1724556 | 1866501 | 0.076049 |
| normal_03 | 1530335 | 1769320 | 0.135072 |
| normal_04 | 2238052 | 1671974 | 0.338569 |
| normal_05 | 1696927 | 1963239 | 0.135649 |
| normal_06 | 1710246 | 1866903 | 0.083913 |
| normal_07 | 1564038 | 1768926 | 0.115826 |
| normal_08 | 1484862 | 1671553 | 0.111687 |
| normal_09 | 1623776 | 1963215 | 0.172900 |
| normal_10 | 2026600 | 1866003 | 0.086065 |
| normal_12 | 1895699 | 1671801 | 0.133926 |
| normal_13 | 2050067 | 1963237 | 0.044228 |
| normal_15 | 1884815 | 1769789 | 0.064994 |
| normal_16 | 2080701 | 1672616 | 0.243980 |
| post_event_date | 5807 | 4441 | 0.307588 |
| purchase_count | 13 | 12 | 0.083333 |
| signup_date | 4598 | 3650 | 0.259726 |
| support_tickets | 9 | 8 | 0.125000 |
| visit_count | 18 | 16 | 0.125000 |
| zero_inflated_count | 13 | 12 | 0.083333 |
Sidecar true distinct-count fields present for 0 columns.

| All-column error summary | Value |
|---|---:|
| Minimum relative error | 0.000000 |
| Median relative error | 0.069574 |
| Maximum relative error | 0.338569 |

| Memory GB | Exact all-column wall s (median) | Peak RSS MB |
|---:|---:|---:|
| 3 | 5.404 | 825.8 |
| 1 | 5.237 | 675.7 |
## M0 exit criterion

| Rows | Memory GB | Scenario | Wall s median | Peak RSS MB | Peak temp dir MB | Status |
|---:|---:|---|---:|---:|---:|---|
| 2,000,000 | 3 | row_count_schema | 1.568 | 108.2 | 0.00 | succeeded |

## Dataset result validation

| Check | Result | Observed |
|---|---|---|
| null_minmax_mean null fractions | PASS | max_abs_delta=0.000359; columns=50 |
| null_minmax_mean constant and customer_id bounds | PASS | constant_min=1.0; constant_max=1.0; customer_id_min=0; customer_id_max=1999999; rows=2000000 |
| approx_distinct customer_id measured error | PASS | approx=1866926; exact=2000000; relative_error=0.066537 |
| distinct policy identifies customer_id as unique | PASS | approx_unique_ratio=0.933463; exact_unique_ratio=1.000000; policy=exact when approximate ratio >= 0.5 |
| approx_distinct constant column | PASS | observed=1; expected=1 |
| approx_distinct high-cardinality columns | PASS | observed={'email_domain_id': 53424, 'merchant_id': 53424}; expected_ranges={'email_domain_id': (45000.0, 55000.00000000001), 'merchant_id': (44999.999999999985, 54999.999999999985)} |
| quantiles monotonic | PASS | columns_checked=34; violations={} |
| corr_matrix values within [-1, 1] | PASS | pairs=465; violations=[] |
| corr_matrix undefined only for degenerate roles | PASS | expected_undefined_count=30; unexpected_undefined=[] |
| corr_matrix diagonal equals 1 | PASS | diagonal_failures=[] |
| corr_matrix symmetric | PASS | symmetry_failures=[] |
| exact_distinct_target | PASS | target=churn; distinct=2 |
| exact_duplicates approximately 0.5% | PASS | duplicate_rows=9959; rows=2000000; fraction=0.004980 |
| sample_5pct size and determinism | PASS | sample_rows=100247; expected=100000; repeat_equal=True |
| projection_read | PASS | columns=10; rows=2000000; expected_rows=2000000 |

## Low-memory stress outcomes

| Scenario | Memory GB | Repeat | Status | Process killed | Error |
|---|---:|---:|---|---|---|
| null_minmax_mean | 0.5 | 0 | succeeded | False | — |
| null_minmax_mean | 0.5 | 1 | succeeded | False | — |
| null_minmax_mean | 0.5 | 2 | succeeded | False | — |
| quantiles | 0.5 | 0 | succeeded | False | — |
| quantiles | 0.5 | 1 | succeeded | False | — |
| quantiles | 0.5 | 2 | succeeded | False | — |
| corr_matrix | 0.5 | 0 | succeeded | False | — |
| corr_matrix | 0.5 | 1 | succeeded | False | — |
| corr_matrix | 0.5 | 2 | succeeded | False | — |
| exact_distinct_target | 0.5 | 0 | succeeded | False | — |
| exact_distinct_target | 0.5 | 1 | succeeded | False | — |
| exact_distinct_target | 0.5 | 2 | succeeded | False | — |
| exact_distinct_all | 0.5 | 0 | failed_typed | False | DuckDB exceeded its configured memory limit: Out of Memory Error: could not allocate block of size 256.0 KiB (477.0 MiB/476.8 MiB used)

Possible solutions:
* Reducing the number of threads (SET threads=X)
* Disabling insertion-order preservation (SET preserve_insertion_order=false)
* Increasing the memory limit (SET memory_limit='...GB')

See also https://duckdb.org/docs/stable/guides/performance/how_to_tune_workloads |
| exact_distinct_all | 0.5 | 1 | spilled | False | — |
| exact_distinct_all | 0.5 | 2 | spilled | False | — |
| exact_duplicates | 0.5 | 0 | spilled | False | — |
| exact_duplicates | 0.5 | 1 | spilled | False | — |
| exact_duplicates | 0.5 | 2 | spilled | False | — |
| projection_read | 0.5 | 0 | succeeded | False | — |
| projection_read | 0.5 | 1 | succeeded | False | — |
| projection_read | 0.5 | 2 | succeeded | False | — |
| sample_5pct | 0.5 | 0 | succeeded | False | — |
| sample_5pct | 0.5 | 1 | succeeded | False | — |
| sample_5pct | 0.5 | 2 | succeeded | False | — |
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
| exact_distinct_all | 0.25 | 0 | failed_typed | False | DuckDB exceeded its configured memory limit: Out of Memory Error: could not allocate block of size 256.0 KiB (238.5 MiB/238.4 MiB used)

Possible solutions:
* Reducing the number of threads (SET threads=X)
* Disabling insertion-order preservation (SET preserve_insertion_order=false)
* Increasing the memory limit (SET memory_limit='...GB')

See also https://duckdb.org/docs/stable/guides/performance/how_to_tune_workloads |
| exact_distinct_all | 0.25 | 1 | failed_typed | False | DuckDB exceeded its configured memory limit: Out of Memory Error: could not allocate block of size 256.0 KiB (238.2 MiB/238.4 MiB used)

Possible solutions:
* Reducing the number of threads (SET threads=X)
* Disabling insertion-order preservation (SET preserve_insertion_order=false)
* Increasing the memory limit (SET memory_limit='...GB')

See also https://duckdb.org/docs/stable/guides/performance/how_to_tune_workloads |
| exact_distinct_all | 0.25 | 2 | failed_typed | False | DuckDB exceeded its configured memory limit: Out of Memory Error: could not allocate block of size 256.0 KiB (238.2 MiB/238.4 MiB used)

Possible solutions:
* Reducing the number of threads (SET threads=X)
* Disabling insertion-order preservation (SET preserve_insertion_order=false)
* Increasing the memory limit (SET memory_limit='...GB')

See also https://duckdb.org/docs/stable/guides/performance/how_to_tune_workloads |
| exact_duplicates | 0.25 | 0 | spilled | False | — |
| exact_duplicates | 0.25 | 1 | spilled | False | — |
| exact_duplicates | 0.25 | 2 | spilled | False | — |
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
| exact_distinct_all | 0.1 | 0 | failed_typed | False | DuckDB exceeded its configured memory limit: Out of Memory Error: could not allocate block of size 256.0 KiB (95.3 MiB/95.3 MiB used)

Possible solutions:
* Reducing the number of threads (SET threads=X)
* Disabling insertion-order preservation (SET preserve_insertion_order=false)
* Increasing the memory limit (SET memory_limit='...GB')

See also https://duckdb.org/docs/stable/guides/performance/how_to_tune_workloads |
| exact_distinct_all | 0.1 | 1 | failed_typed | False | DuckDB exceeded its configured memory limit: Out of Memory Error: could not allocate block of size 256.0 KiB (95.3 MiB/95.3 MiB used)

Possible solutions:
* Reducing the number of threads (SET threads=X)
* Disabling insertion-order preservation (SET preserve_insertion_order=false)
* Increasing the memory limit (SET memory_limit='...GB')

See also https://duckdb.org/docs/stable/guides/performance/how_to_tune_workloads |
| exact_distinct_all | 0.1 | 2 | failed_typed | False | DuckDB exceeded its configured memory limit: Out of Memory Error: failed to allocate data of size 256.0 KiB (95.3 MiB/95.3 MiB used)

Possible solutions:
* Reducing the number of threads (SET threads=X)
* Disabling insertion-order preservation (SET preserve_insertion_order=false)
* Increasing the memory limit (SET memory_limit='...GB')

See also https://duckdb.org/docs/stable/guides/performance/how_to_tune_workloads |
| exact_duplicates | 0.1 | 0 | failed_typed | False | DuckDB exceeded its configured memory limit: Out of Memory Error: failed to allocate data of size 512.0 KiB (94.8 MiB/95.3 MiB used)

Possible solutions:
* Reducing the number of threads (SET threads=X)
* Disabling insertion-order preservation (SET preserve_insertion_order=false)
* Increasing the memory limit (SET memory_limit='...GB')

See also https://duckdb.org/docs/stable/guides/performance/how_to_tune_workloads |
| exact_duplicates | 0.1 | 1 | failed_typed | False | DuckDB exceeded its configured memory limit: Out of Memory Error: could not allocate block of size 4.0 KiB (95.4 MiB/95.3 MiB used)

Possible solutions:
* Reducing the number of threads (SET threads=X)
* Disabling insertion-order preservation (SET preserve_insertion_order=false)
* Increasing the memory limit (SET memory_limit='...GB')

See also https://duckdb.org/docs/stable/guides/performance/how_to_tune_workloads |
| exact_duplicates | 0.1 | 2 | failed_typed | False | DuckDB exceeded its configured memory limit: Out of Memory Error: failed to allocate data of size 512.0 KiB (95.1 MiB/95.3 MiB used)

Possible solutions:
* Reducing the number of threads (SET threads=X)
* Disabling insertion-order preservation (SET preserve_insertion_order=false)
* Increasing the memory limit (SET memory_limit='...GB')

See also https://duckdb.org/docs/stable/guides/performance/how_to_tune_workloads |
| projection_read | 0.1 | 0 | succeeded | False | — |
| projection_read | 0.1 | 1 | succeeded | False | — |
| projection_read | 0.1 | 2 | succeeded | False | — |
| sample_5pct | 0.1 | 0 | succeeded | False | — |
| sample_5pct | 0.1 | 1 | succeeded | False | — |
| sample_5pct | 0.1 | 2 | succeeded | False | — |

## DuckDB memory calibration

Each cell summarizes three subprocess runs: median wall time, maximum sampled process-tree RSS, maximum RSS-to-budget ratio, and whether any run spilled.

| Budget GB | Fraction | Scenario | Status | Wall s | Peak RSS MB | RSS / budget | Spilled |
|---:|---:|---|---|---:|---:|---:|---|
| 0.5 | 0.5 | exact_distinct_all | failed_typed | 2.809 | 365.0 | 0.7129 | False |
| 0.5 | 0.5 | exact_duplicates | spilled | 5.307 | 442.0 | 0.8632 | True |
| 0.5 | 0.5 | ingest_csv | succeeded | 20.193 | 329.3 | 0.6432 | False |
| 0.5 | 0.5 | null_minmax_mean | succeeded | 2.992 | 229.6 | 0.4485 | False |
| 0.5 | 0.6 | exact_distinct_all | failed_typed | 2.683 | 380.7 | 0.7436 | False |
| 0.5 | 0.6 | exact_duplicates | spilled | 5.160 | 497.0 | 0.9708 | True |
| 0.5 | 0.6 | ingest_csv | succeeded | 20.216 | 327.6 | 0.6398 | False |
| 0.5 | 0.6 | null_minmax_mean | succeeded | 2.949 | 220.4 | 0.4304 | False |
| 0.5 | 0.7 | exact_distinct_all | failed_typed | 3.014 | 493.0 | 0.9630 | False |
| 0.5 | 0.7 | exact_duplicates | failed_typed/spilled | 5.250 | 538.3 | 1.0514 | True |
| 0.5 | 0.7 | ingest_csv | succeeded | 20.122 | 328.1 | 0.6408 | False |
| 0.5 | 0.7 | null_minmax_mean | succeeded | 2.940 | 219.1 | 0.4279 | False |
| 1 | 0.5 | exact_distinct_all | spilled | 6.307 | 659.0 | 0.6436 | True |
| 1 | 0.5 | exact_duplicates | spilled | 5.422 | 671.4 | 0.6556 | True |
| 1 | 0.5 | ingest_csv | succeeded | 20.096 | 327.4 | 0.3197 | False |
| 1 | 0.5 | null_minmax_mean | succeeded | 2.946 | 218.7 | 0.2136 | False |
| 1 | 0.6 | exact_distinct_all | failed_typed | 3.238 | 562.8 | 0.5496 | False |
| 1 | 0.6 | exact_duplicates | spilled | 5.088 | 749.7 | 0.7321 | True |
| 1 | 0.6 | ingest_csv | succeeded | 20.119 | 330.3 | 0.3226 | False |
| 1 | 0.6 | null_minmax_mean | succeeded | 2.993 | 220.4 | 0.2152 | False |
| 1 | 0.7 | exact_distinct_all | succeeded | 5.385 | 688.1 | 0.6719 | False |
| 1 | 0.7 | exact_duplicates | spilled | 5.195 | 870.7 | 0.8503 | True |
| 1 | 0.7 | ingest_csv | succeeded | 20.233 | 330.5 | 0.3227 | False |
| 1 | 0.7 | null_minmax_mean | succeeded | 3.002 | 224.5 | 0.2193 | False |
| 2 | 0.5 | exact_distinct_all | succeeded | 5.468 | 693.4 | 0.3386 | False |
| 2 | 0.5 | exact_duplicates | spilled | 4.869 | 1033.0 | 0.5044 | True |
| 2 | 0.5 | ingest_csv | succeeded | 14.866 | 512.0 | 0.2500 | False |
| 2 | 0.5 | null_minmax_mean | succeeded | 2.995 | 220.1 | 0.1075 | False |
| 2 | 0.6 | exact_distinct_all | succeeded | 5.382 | 727.0 | 0.3550 | False |
| 2 | 0.6 | exact_duplicates | spilled | 4.658 | 1133.9 | 0.5537 | True |
| 2 | 0.6 | ingest_csv | succeeded | 14.566 | 555.7 | 0.2713 | False |
| 2 | 0.6 | null_minmax_mean | succeeded | 2.996 | 222.3 | 0.1086 | False |
| 2 | 0.7 | exact_distinct_all | succeeded | 5.704 | 720.4 | 0.3518 | False |
| 2 | 0.7 | exact_duplicates | succeeded | 3.390 | 984.3 | 0.4806 | False |
| 2 | 0.7 | ingest_csv | succeeded | 14.576 | 565.3 | 0.2760 | False |
| 2 | 0.7 | null_minmax_mean | succeeded | 2.799 | 228.9 | 0.1118 | False |
| 3 | 0.5 | exact_distinct_all | succeeded | 5.835 | 718.3 | 0.2338 | False |
| 3 | 0.5 | exact_duplicates | succeeded | 3.847 | 991.6 | 0.3228 | False |
| 3 | 0.5 | ingest_csv | succeeded | 16.145 | 635.0 | 0.2067 | False |
| 3 | 0.5 | null_minmax_mean | succeeded | 2.959 | 221.4 | 0.0721 | False |
| 3 | 0.6 | exact_distinct_all | succeeded | 5.332 | 715.7 | 0.2330 | False |
| 3 | 0.6 | exact_duplicates | succeeded | 3.546 | 995.9 | 0.3242 | False |
| 3 | 0.6 | ingest_csv | succeeded | 13.455 | 719.6 | 0.2342 | False |
| 3 | 0.6 | null_minmax_mean | succeeded | 3.004 | 235.9 | 0.0768 | False |
| 3 | 0.7 | exact_distinct_all | succeeded | 5.281 | 715.0 | 0.2327 | False |
| 3 | 0.7 | exact_duplicates | succeeded | 3.461 | 996.0 | 0.3242 | False |
| 3 | 0.7 | ingest_csv | succeeded | 13.034 | 723.6 | 0.2355 | False |
| 3 | 0.7 | null_minmax_mean | succeeded | 2.996 | 222.6 | 0.0725 | False |

## Dataset hash memory calibration

| Rows | Peak RSS MB | RSS start MB | RSS end MB | Arrow allocated at end MB | Arrow pool max MB | Wall s |
|---:|---:|---:|---:|---:|---:|---:|
| 1000000 | 234.4 | 69.2 | 210.1 | 0.00 | 97.9 | 1.505 |
| 2000000 | 229.1 | 69.9 | 223.1 | 0.00 | 97.9 | 2.947 |
| 4000000 | 229.3 | 69.2 | 214.8 | 0.00 | 97.9 | 5.712 |

## Ingestion

| Rows | Memory GB | Wall s (median) | Peak RSS MB | Peak temp MB | Rows/s | CSV size MB | Parquet size MB | Status |
|---:|---:|---:|---:|---:|---:|---:|---:|---|
CSV ingestion measurements for 100K-2M rows are carried forward from code commit `7fbcd1ee3d0c40c60bb78fbdcc15399476932303`; the calibration rows below were measured on the clean commit shown above.

| 100000 | 0.5 | 3.752 | 269.2 | 0.00 | 26653.4 | 38.97 | 17.78 | succeeded |
| 100000 | 1 | 3.725 | 263.7 | 0.00 | 26844.5 | 38.97 | 17.78 | succeeded |
| 100000 | 3 | 3.582 | 273.2 | 0.00 | 27915.1 | 38.97 | 17.78 | succeeded |
| 500000 | 0.5 | 6.916 | 417.4 | 0.00 | 72298.5 | 195.21 | 88.27 | succeeded |
| 500000 | 1 | 7.012 | 425.5 | 0.00 | 71301.7 | 195.21 | 88.27 | succeeded |
| 500000 | 3 | 5.405 | 536.9 | 0.00 | 92508.8 | 195.21 | 88.27 | succeeded |
| 1000000 | 0.5 | 10.860 | 536.1 | 0.00 | 92080.6 | 390.53 | 176.44 | succeeded |
| 1000000 | 1 | 10.847 | 543.8 | 0.00 | 92187.5 | 390.53 | 176.44 | succeeded |
| 1000000 | 3 | 7.686 | 615.4 | 0.00 | 130110.4 | 390.53 | 176.44 | succeeded |
| 2000000 | 0.5 | 19.380 | 733.0 | 0.00 | 103201.5 | 782.11 | 352.73 | succeeded |
| 2000000 | 1 | 19.461 | 721.5 | 0.00 | 102768.6 | 782.11 | 352.73 | succeeded |
| 2000000 | 3 | 12.925 | 751.6 | 0.00 | 154744.9 | 782.11 | 352.73 | succeeded |

## Dataset hash step

| Rows | Memory GB | Wall s (median) | Peak RSS MB | Peak temp MB | Rows/s | Parquet size MB | Status |
|---:|---:|---:|---:|---:|---:|---:|---|
| 1000000 | 3 | 1.505 | 234.4 | 0.00 | 664588.1 | 138.09 | succeeded |
| 2000000 | 3 | 2.947 | 229.1 | 0.00 | 678561.9 | 276.17 | succeeded |
| 4000000 | 3 | 5.712 | 229.3 | 0.00 | 700236.0 | 552.32 | succeeded |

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
