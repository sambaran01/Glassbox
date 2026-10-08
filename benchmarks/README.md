# Synthetic dataset generator

Generate deterministic, mixed-type Parquet data for Glassbox development and tests:

```powershell
python -m benchmarks.generate --rows 2000000 --cols 50 --out data/synth_2m.parquet
```

The generator creates the output directory, writes one ZSTD-compressed Parquet row
group per chunk, and emits a sidecar named `<out>.meta.json`. It holds one chunk in
memory at a time. Low- and high-cardinality categoricals use dictionary encoding.

## Schema and column roles

The schema contains 44 required columns plus numeric fillers up to `--cols`:

- `customer_id`: sequential, unique identifier.
- 20 float columns: normal values, `lognormal_value`, `heavy_outlier_value`,
  `constant_value`, and `near_constant_value`.
- Five integer count and duration columns, including a zero-inflated count.
- Ten low-cardinality categoricals and two categoricals sampled from 50,000 levels.
- `is_enterprise`: boolean.
- `signup_date`, `event_date`, and `post_event_date`; the last date is after the
  event date and is labeled as temporal leakage.
- `churn` for the binary task or skewed `price` for regression.
- `refund_status`, strongly derived from the task target and labeled leaky.
- Additional `filler_numeric_NN` float columns when `--cols` exceeds 44.

Each sidecar column entry identifies an intended role (`identifier`, `numerical`,
`categorical`, `high_cardinality`, `boolean`, `datetime`, `constant`,
`near_constant`, `leaky`, `temporal_leaky`, or `target`) and its intended null rate.
About 0.5% of rows in each chunk duplicate another row's feature values and
missingness; `customer_id` remains unique.

If `--cols` is below 44, all required columns are retained. In that case the
sidecar records the requested count separately from the effective column count.

## Arguments

| Argument | Default | Meaning |
|---|---:|---|
| `--rows` | required | Number of rows to generate. |
| `--cols` | `50` | Total columns, including required columns and any fillers. |
| `--out` | required | Destination Parquet path. |
| `--seed` | `42` | Non-negative seed used to derive each chunk's RNG. |
| `--task` | `binary` | `binary` creates `churn`; `regression` creates `price`. |
| `--chunk-rows` | `100000` | Rows generated and written per Parquet row group. |

## Reproducibility and sidecar

Each chunk uses NumPy `default_rng` initialized from `(seed, chunk_index)`. With the
same seed and chunk size, a smaller dataset is an exact row prefix of a larger
dataset. The sidecar includes the seed, generated row count, chunk size, task, target
column, requested and effective column counts, and a `columns` mapping:

```json
{
  "seed": 42,
  "rows": 2000000,
  "chunk_rows": 100000,
  "task": "binary",
  "target": "churn",
  "requested_cols": 50,
  "cols": 50,
  "columns": {
    "customer_id": {"role": "identifier", "null_rate": 0.0},
    "churn": {"role": "target", "null_rate": 0.0}
  }
}
```

Generated data and sidecars are local artifacts and must never be committed. The
repository ignores `data/` and Parquet files.
