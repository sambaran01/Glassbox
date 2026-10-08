# Benchmarks

Measured on commit `d88b46a824c923fb169ec3cb24bba680697d7467` at 2026-10-08T06:25:24.971249+00:00.

## Method

Synthetic Parquet datasets are generated in chunks. Each engine scenario runs in its own subprocess; RSS and CPU are sampled across the process tree. Dataset file size and detected temporary spill are recorded with each result.

## Environment

| Item | Value |
|---|---|
| CPU / cores | Intel64 Family 6 Model 154 Stepping 4, GenuineIntel / 10 physical / 12 logical |
| RAM | 7.73 GiB |
| Disk total / free | 322.69 / 193.08 GiB |
| OS | Windows-11-10.0.26300-SP0 |
| Python | 3.12.10 |
| DuckDB / PyArrow / LightGBM | 1.5.6 / 25.0.1 / 4.7.0 |
| NumPy / scikit-learn / Glassbox | 2.5.3 / 1.9.1 / 0.0.1 |
| Memory budgets | 3.0, 1.0 GB |
| Git commit | `d88b46a824c923fb169ec3cb24bba680697d7467` |
| Working tree dirty at measurement | True |

## Engine scan scenarios

### Memory budget: 3.0 GB

| Rows | Scenario | Wall s | Peak RSS MB | CPU util | Rows/s | Status |
|---:|---|---:|---:|---:|---:|---|
| 100000 | row_count_schema | 1.614 | 108.4 | 0.75 | 61975.4 | succeeded |
| 100000 | null_minmax_mean | 1.819 | 128.5 | 0.82 | 54982.9 | succeeded |
| 100000 | approx_distinct | 1.679 | 118.0 | 0.75 | 59564.2 | succeeded |
| 100000 | quantiles | 2.511 | 121.7 | 0.86 | 39825.2 | succeeded |
| 100000 | corr_matrix | 2.630 | 119.6 | 0.87 | 38020.1 | succeeded |
| 100000 | exact_distinct_target | 1.612 | 109.7 | 0.73 | 62027.3 | succeeded |
| 100000 | projection_read | 1.615 | 115.7 | 0.76 | 61920.7 | succeeded |
| 100000 | sample_5pct | 1.718 | 130.8 | 0.80 | 58195.5 | succeeded |
| 500000 | row_count_schema | 2.265 | 107.1 | 0.77 | 220743.3 | succeeded |
| 500000 | null_minmax_mean | 3.042 | 190.2 | 1.13 | 164342.1 | succeeded |
| 500000 | approx_distinct | 1.937 | 148.8 | 1.03 | 258162.6 | succeeded |
| 500000 | quantiles | 4.496 | 168.6 | 1.99 | 111200.6 | succeeded |
| 500000 | corr_matrix | 5.935 | 151.1 | 1.71 | 84239.6 | succeeded |
| 500000 | exact_distinct_target | 1.949 | 124.1 | 0.82 | 256517.6 | succeeded |
| 500000 | projection_read | 2.324 | 139.1 | 0.82 | 215119.4 | succeeded |
| 500000 | sample_5pct | 2.601 | 193.8 | 0.93 | 192221.4 | succeeded |
| 1000000 | row_count_schema | 1.626 | 107.2 | 0.63 | 615168.3 | succeeded |
| 1000000 | null_minmax_mean | 2.363 | 203.7 | 1.49 | 423172.1 | succeeded |
| 1000000 | approx_distinct | 2.039 | 152.8 | 1.29 | 490511.4 | succeeded |
| 1000000 | quantiles | 4.655 | 166.3 | 2.68 | 214819.9 | succeeded |
| 1000000 | corr_matrix | 4.844 | 163.4 | 2.56 | 206459.7 | succeeded |
| 1000000 | exact_distinct_target | 1.629 | 146.1 | 0.79 | 614009.2 | succeeded |
| 1000000 | projection_read | 1.781 | 166.0 | 0.76 | 561563.6 | succeeded |
| 1000000 | sample_5pct | 2.200 | 222.3 | 0.87 | 454451.9 | succeeded |
| 2000000 | row_count_schema | 1.554 | 107.8 | 0.75 | 1287262.1 | succeeded |
| 2000000 | null_minmax_mean | 2.896 | 215.3 | 2.03 | 690509.3 | succeeded |
| 2000000 | approx_distinct | 2.357 | 168.2 | 1.72 | 848453.3 | succeeded |
| 2000000 | quantiles | 6.870 | 175.4 | 3.21 | 291131.1 | succeeded |
| 2000000 | corr_matrix | 7.454 | 185.6 | 3.11 | 268308.2 | succeeded |
| 2000000 | exact_distinct_target | 1.675 | 166.2 | 0.87 | 1193760.7 | succeeded |
| 2000000 | projection_read | 1.935 | 210.6 | 0.85 | 1033759.6 | succeeded |
| 2000000 | sample_5pct | 2.891 | 244.1 | 0.92 | 691736.9 | succeeded |

### Memory budget: 1.0 GB

| Rows | Scenario | Wall s | Peak RSS MB | CPU util | Rows/s | Status |
|---:|---|---:|---:|---:|---:|---|
| 100000 | row_count_schema | 1.668 | 106.7 | 0.77 | 59967.4 | succeeded |
| 100000 | null_minmax_mean | 1.769 | 129.0 | 0.77 | 56520.3 | succeeded |
| 100000 | approx_distinct | 1.910 | 118.3 | 0.79 | 52357.0 | succeeded |
| 100000 | quantiles | 3.009 | 122.1 | 0.95 | 33234.4 | succeeded |
| 100000 | corr_matrix | 3.383 | 119.3 | 1.01 | 29556.2 | succeeded |
| 100000 | exact_distinct_target | 2.119 | 108.7 | 0.74 | 47198.1 | succeeded |
| 100000 | projection_read | 1.785 | 107.8 | 0.77 | 56008.5 | succeeded |
| 100000 | sample_5pct | 2.439 | 132.5 | 0.76 | 40995.3 | succeeded |
| 500000 | row_count_schema | 2.052 | 107.1 | 0.76 | 243627.9 | succeeded |
| 500000 | null_minmax_mean | 2.140 | 197.2 | 1.22 | 233593.4 | succeeded |
| 500000 | approx_distinct | 1.928 | 140.9 | 1.09 | 259385.9 | succeeded |
| 500000 | quantiles | 3.644 | 167.2 | 1.87 | 137224.3 | succeeded |
| 500000 | corr_matrix | 3.863 | 151.0 | 1.94 | 129438.0 | succeeded |
| 500000 | exact_distinct_target | 1.620 | 108.7 | 0.83 | 308631.4 | succeeded |
| 500000 | projection_read | 1.620 | 141.3 | 0.77 | 308726.0 | succeeded |
| 500000 | sample_5pct | 1.881 | 196.6 | 0.91 | 265806.3 | succeeded |
| 1000000 | row_count_schema | 1.560 | 107.0 | 0.72 | 640873.1 | succeeded |
| 1000000 | null_minmax_mean | 2.278 | 199.1 | 1.57 | 438951.8 | succeeded |
| 1000000 | approx_distinct | 2.001 | 162.8 | 1.29 | 499829.1 | succeeded |
| 1000000 | quantiles | 4.698 | 171.3 | 2.51 | 212856.3 | succeeded |
| 1000000 | corr_matrix | 4.839 | 178.1 | 2.54 | 206645.4 | succeeded |
| 1000000 | exact_distinct_target | 1.572 | 132.0 | 0.80 | 635978.4 | succeeded |
| 1000000 | projection_read | 1.781 | 159.9 | 0.86 | 561616.3 | succeeded |
| 1000000 | sample_5pct | 2.153 | 213.8 | 0.94 | 464410.7 | succeeded |
| 2000000 | row_count_schema | 1.563 | 105.7 | 0.77 | 1279411.3 | succeeded |
| 2000000 | null_minmax_mean | 2.735 | 208.9 | 2.06 | 731386.9 | succeeded |
| 2000000 | approx_distinct | 2.362 | 170.3 | 1.63 | 846761.0 | succeeded |
| 2000000 | quantiles | 6.945 | 173.6 | 3.19 | 287989.3 | succeeded |
| 2000000 | corr_matrix | 7.499 | 177.5 | 3.05 | 266702.1 | succeeded |
| 2000000 | exact_distinct_target | 1.728 | 154.0 | 0.91 | 1157201.1 | succeeded |
| 2000000 | projection_read | 2.090 | 208.1 | 0.79 | 957011.6 | succeeded |
| 2000000 | sample_5pct | 3.149 | 254.9 | 0.98 | 635120.3 | succeeded |

## M0 exit criterion

| Rows | Memory GB | Scenario | Wall s | Peak RSS MB | Status |
|---:|---:|---|---:|---:|---|
| 2,000,000 | 3 | row_count_schema | 1.554 | 107.8 | succeeded |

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
