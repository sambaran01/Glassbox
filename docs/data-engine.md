# Data Engine and Large-Dataset Strategy

## Why DuckDB + Parquet + PyArrow

DuckDB runs SQL aggregates out-of-core with spill-to-disk, pushes down projections and predicates into Parquet, and needs no server. PyArrow gives zero-copy interchange. Alternatives considered: pandas-only (memory), Dask/Spark (unneeded complexity at 2M rows), Polars as primary (kept for samples; a second `DataEngine` later). See [ADR-0001](adr/0001-duckdb-parquet-engine.md).

## Ingestion

- CSV is streamed into Parquet (ZSTD, ~128k-row row groups) with DuckDB `COPY`. The file is never fully loaded.
- Types are inferred from a large sample, then validated; conflicting columns are re-read as strings and the ledger records why.
- Pre-flight disk check: free space at least 2.5x the input size.
- Identity: `source_sha256`, `schema_hash`, and `dataset_hash` (hash of per-row-group digests over Arrow-serialized logical content, stable across Parquet writer versions).

## Operation classes

| Class | Meaning | Examples |
|---|---|---|
| EXACT | Needs all rows | row count, null counts, target distribution |
| STREAMING | Incrementally accumulated, exact | min, max, mean, variance, category counts, `corr()` aggregates |
| SAMPLED | A representative sample suffices | histograms, scatter, mutual information, leakage probes |

Samples are deterministic: `hash(row_id, seed) % N`, optionally stratified on the target, cached as Parquet by `dataset_hash + seed + fraction`.

## Memory rules

- Set DuckDB `memory_limit`, `threads` and `temp_directory` from the `ResourceBudget`.
- Batch aggregate queries (about 20 columns each) to keep plans small.
- Use projections, float32 and category dtypes; avoid copies.
- Quote all identifiers; parameterize values.

## Sizing reference (2M rows x 50 columns)

About 400 MB as float32 (800 MB as float64) in memory; a few hundred MB as Parquet. These are estimates until measured in [benchmarks.md](benchmarks.md).

## Failure modes

Malformed rows, encoding errors, mixed types, corrupt Parquet, disk full, memory limit, extremely high cardinality. Each maps to a typed failure reason and a ledger or analysis status.
