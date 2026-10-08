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

- Set DuckDB `memory_limit` to `ResourceBudget.memory_gb * Settings.duckdb_memory_fraction`, plus `threads` and `temp_directory` from operation configuration. The fraction defaults to 0.7 and is configurable from 0.3 through 0.9; this leaves process-RSS room for Python, Arrow, and OS allocations outside DuckDB's buffer accounting.
- Batch aggregate queries (about 20 columns each) to keep plans small.
- Use projections, float32 and category dtypes; avoid copies.
- Quote all identifiers; parameterize values.

## Profiler operations

The M1 profiler batches column statistics by logical type in groups of about
twenty columns. It uses exact distinct counts for integer, string, boolean, date,
and timestamp columns; float and decimal distinct counts use DuckDB's approximate
estimate and are marked as such. Quantiles are approximate. Exact top-value queries
must be gated by a cardinality screen because grouping columns with millions of
distinct values can be expensive.

`top_values(dataset, column, k)` returns exact non-null value counts ordered by
count, and `top_value_share` returns the most common non-null value fraction.
Callers should use it for bounded-cardinality columns or after screening a
deterministic sample.

`duplicate_row_count` returns only scalar counts from DuckDB. It compares complete
row structs and treats NULL values in the same field as equal, so repeated rows with
the same missing-value pattern count as duplicates. A unique identifier must be
excluded when measuring duplicate feature rows.

The profiler can prove the full-row duplicate count is zero without a second scan
when an exact, non-null column has one distinct value per row. For classifier
sampling on larger files, mode shares are calculated with Arrow frequency counts
over the same deterministic row-number sample; date/text signals are calculated
from that sample without converting every column to Python objects. Derived sample
signals and identifier-excluded duplicate counts are
cached by dataset identity and the relevant configuration/column list. A cache hit
re-runs classification and ledger writes without querying the DataEngine.

## Distinct-count policy

The 2M-row, 50-column audit ran exact and approximate distinct counts for every
column through `DataEngine`. DuckDB's approximate estimates were not accurate enough
to present as cardinalities: 32 of 50 columns differed from exact counts by more
than 2%; median relative error was 6.9574%, maximum was 33.8569%, and the estimate
for `customer_id` was 6.6537% low. The generator sidecar has no true distinct-count
fields, so this comparison uses exact counts from the engine.

Use exact `count_distinct` for all columns by default when the DuckDB budget is at
least 1 GB. On this dataset, the all-column scan took 5.404 seconds and peaked at
825.8 MB RSS with a 3 GB setting, and took 5.237 seconds and peaked at 675.7 MB RSS
with a 1 GB setting. When the caller cannot afford an exact full scan, approximate
counts are only a screening signal; follow with exact counts for any column whose
estimated unique ratio is at least 0.5, and never publish an approximate estimate as
the exact cardinality. At a 0.5 GB setting the all-column scenario spilled in two of
three trials and failed with `MEMORY_LIMIT` in one; at 0.25 GB and 0.1 GB it failed
in all trials. The calibrated supported minimum is 2 GB, enforced by `ResourceBudget`: none of the tested fractions met the all-scenario, <=0.85 RSS criterion at 1 GB, while all four scenarios succeeded without spills at 2 GB with a 0.7 fraction. The configured DuckDB fraction caps DuckDB buffers but does not guarantee process RSS stays below the full budget.

## Baseline process memory and limits

Three fresh subprocesses imported DuckDB, PyArrow, and Glassbox, opened a
`DuckDBEngine`, and counted ten rows in a tiny Parquet file. Sampled process-tree
peak RSS was 105.566, 107.234, and 105.707 MB (median 105.707 MB); the Windows peak
working-set cross-check was 110.336, 111.035, and 109.348 MB. This includes Python
and library import/runtime memory before any material scan. DuckDB `memory_limit`
bounds DuckDB buffers only; it is not a cap on process RSS. The supported minimum
budget is 2 GB, based on the calibration in [benchmarks.md](benchmarks.md).

DuckDB's `_duckdb.OutOfMemoryException` maps to the typed `MEMORY_LIMIT` reason. The
regression test matches the exception type and the observed message substring
`Out of Memory Error` (DuckDB 1.5.6).

## Sizing reference (2M rows x 50 columns)

About 400 MB as float32 (800 MB as float64) in memory; a few hundred MB as Parquet. These are estimates until measured in [benchmarks.md](benchmarks.md).

## Failure modes

Malformed rows, encoding errors, mixed types, corrupt Parquet, disk full, memory limit, extremely high cardinality. Each maps to a typed failure reason and a ledger or analysis status.

## Profiler policy

Profiling issues aggregate queries in batches of 20 columns grouped by numeric,
string, and boolean/date logical types. If a batch raises a typed engine error,
the profiler retries columns separately and records any failures while
continuing. Distinct counts are exact for integer, string, boolean, date, and
timestamp data; float and decimal cardinalities use `approx_count_distinct` and
are marked approximate. Approximate counts are never used for classifier
decisions. The classifier uses exact extrema and full-data top-value shares for
near-constant candidates, with deterministic samples as screens. Exact
`top_values` grouping can be expensive on columns with millions of distinct
values, so callers must screen and guard its use.

The profiler's in-memory estimate is `rows * sum(column_width)`. Numeric and
fixed-width logical types use their logical storage width; string columns use
the measured average non-null string length plus an 8-byte per-value offset.
This is an estimate, not a process-RSS guarantee.
