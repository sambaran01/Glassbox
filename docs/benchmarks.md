# Benchmarks

Measured on commit `828c33b4cc671285531c523e8736b4ea410adac0` at 2026-10-08T06:54:24.609685+00:00.

## Method

Synthetic Parquet datasets are generated in chunks. Each engine scenario runs in its own subprocess; RSS and CPU are sampled across the process tree. The worker samples total bytes in DuckDB's temp directory at the same interval; a peak above 1 MiB marks a spill.

## Environment

| Item | Value |
|---|---|
| CPU / cores | Intel64 Family 6 Model 154 Stepping 4, GenuineIntel / 10 physical / 12 logical |
| RAM | 7.73 GiB |
| Disk total / free | 322.69 / 193.07 GiB |
| OS | Windows-11-10.0.26300-SP0 |
| Python | 3.12.10 |
| DuckDB / PyArrow / LightGBM | 1.5.6 / 25.0.1 / 4.7.0 |
| NumPy / scikit-learn / Glassbox | 2.5.3 / 1.9.1 / 0.0.1 |
| Memory budgets | 3.0, 1.0, 0.25, 0.1 GB |
| Git commit | `828c33b4cc671285531c523e8736b4ea410adac0` |
| Working tree dirty at measurement | True |

## Engine scan scenarios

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

## Ingestion and profiling

Not measured yet (milestone M1+).

| Rows | Ingest s | Profile s | Peak RSS MB | Disk MB | Rows/s |
|---:|---:|---:|---:|---:|---:|
| 100K | | | | | |
| 500K | | | | | |
| 1M | | | | | |
| 2M | | | | | |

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
