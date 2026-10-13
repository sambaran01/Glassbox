# Data Engine and Large-Dataset Strategy

## Why DuckDB + Parquet + PyArrow

DuckDB runs SQL aggregates out-of-core with spill-to-disk, pushes down projections and predicates into Parquet, and needs no server. PyArrow gives zero-copy interchange. Alternatives considered: pandas-only (memory), Dask/Spark (unneeded complexity at 2M rows), Polars as primary (kept for samples; a second `DataEngine` later). See [ADR-0001](adr/0001-duckdb-parquet-engine.md).

## Ingestion

CSV ingestion uses DuckDB's reject table during the typed `COPY` attempt to
collect malformed records as that same pass reads the source. Sparse rejects
that satisfy the existing fill and count rules are removed from the conversion
output and recorded in the decision ledger. If a rejected record is not sparse,
the typed conversion is discarded and the strict fallback path retains its
existing behavior. This avoids a separate full-file rejected-row scan and a
second CSV read/write to remove accepted summary rows. Ingest's memory budget
and DuckDB fraction come from `GLASSBOX_MEMORY_GB` and
`GLASSBOX_DUCKDB_MEMORY_FRACTION`.

On the Lending Club CSV, the clean committed path measured 79.073 s and
1,440.2 MiB process-tree RSS for 2,260,668 rows at a 2 GB configured budget
and 0.6 DuckDB memory fraction. The source-hash repeat measured 6.632 s and
211.1 MiB. See [the ingest audit follow-up](audits/lending-club-audit.md#round-3-ingest-regression-and-schema-follow-up)
for commit comparisons, stage timings and schema-oracle results.

- CSV is streamed into Parquet (ZSTD, ~128k-row row groups) with DuckDB `COPY`. The file is never fully loaded.
- Types are inferred with DuckDB's 4,096-row sample, then validated. A conversion error naming a column retries only that column as `VARCHAR` (at most ten named retries); whole-file `all_varchar` is a last-resort warning. The smaller inference sample deliberately exposes later conflicts such as a stray value at row 4,500.
- Default null tokens are `""`, `NA`, `N/A`, `n/a`, `NULL`, `null`, `None`, `NaN`, `nan`, and `#N/A`. `-` and `?` remain ordinary values. CLI options add tokens or disable defaults; the effective list is ledgered.
- Footer mode `auto` reads a bounded 64 KiB tail and samples up to 2,000 ordinary records for fill density. A contiguous trailing run of at most two-field rows is excluded only when ordinary-row median fill is at least 30%. For strict ingestion, the parsed tail supplies an exact byte boundary; the unchanged source prefix is copied in bounded blocks to staging, leaving all records before the contiguous tail intact. This avoids parsing and reserializing the full file in Python. `--lenient` uses a streaming `csv` pass because malformed middle records must be identified and skipped. `--footer off` retains the tail and lets per-column inference fallback handle conflicts.
- `--lenient` streams and skips malformed records, retaining a bounded 20-row example list in the ledger; strict mode remains the default and reports the source line.
- Re-ingest hashes the source in a single 1 MiB-block pass and keys a cache by source SHA-256 plus footer/null/lenient/version options. A hit still pays the source hash and UTF-8 validation but skips conversion and Parquet hashing when the stored files exist.
- Baseline on the Lending Club file (1,675,133,810 bytes): DuckDB `sample_size=-1` typed inference plus conversion took 57.79 s and peaked at 1,940.83 MB; the old sampled conversion plus whole-file `all_varchar` retry took 56.38 s and peaked at 1,134.31 MB. The default sampled conversion failed at line 421,097 on `id` (`BIGINT`) for `Total amount funded in policy code 1: 6417608175`. That same pair of padded summary records occurs mid-file around lines 421,097-421,098, in addition to two terminal summary records. The raw tail had two one-field footer records; ordinary median fill was 71.52%, footer fill 0.66%. Final hardened real-file results are recorded in [benchmarks.md](benchmarks.md).
- Pre-flight disk check: free space at least 2.5x the input size.
- Identity: `source_sha256`, `schema_hash`, and `dataset_hash` (hash of per-row-group digests over Arrow-serialized logical content, stable across Parquet writer versions).
- Target class counts use exact non-null values only. Empty/whitespace labels join SQL nulls in the dropped-row count; neither can become a class or trip the minimum-class check. The portable feature loader applies the same rule.
- `glassbox derive` compiles a restricted filter grammar into quoted identifiers and bound values, then streams projected/filtered `read_parquet` data through DuckDB COPY into a new Parquet dataset. The normalized typed spec and parent version are stored as lineage. User filter text is never inserted into SQL.

## Operation classes

| Class | Meaning | Examples |
|---|---|---|
| EXACT | Needs all rows | row count, null counts, target distribution |
| STREAMING | Incrementally accumulated, exact | min, max, mean, variance, category counts, `corr()` aggregates |
| SAMPLED | A representative sample suffices | histograms, scatter, mutual information, leakage probes |

Samples are deterministic: `hash(row_id, seed) % N`, optionally stratified on the target, cached as Parquet by `dataset_hash + seed + fraction`.

## Memory rules

`glassbox plan --explain-memory` and failed in-memory checks report a component
estimate for the selected training sample: process baseline, scan working set,
raw projected frame, transformed train matrix, transform/estimator copies,
model workspace, and a 5% safety factor. The explanation includes output widths
and bytes for numeric, boolean, datetime, frequency, one-hot and missing-
indicator groups, the raw-frame estimate, the ten largest source-column
contributions, and the 70% budget allowance. A fit is accepted only when the
estimated peak stays within that allowance. Suggestions cover exclusions,
derivation, a larger memory budget, or a lower one-hot threshold. These are
planner estimates, not substitutes for measured process peaks.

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
Classifier results (including date-format evidence and exact near-constant
confirmations) are cached by dataset identity, profile evidence and classifier
configuration. The profile CLI emits per-stage wall/RSS timings for cache reads,
classification, duplicate confirmation, ledger writes and rendering.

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

EDA engine operations include `histogram` (one exact scan with explicit
underflow/overflow buckets), `outlier_counts` (several lower/upper fence pairs
in one scan), `mad` (exact median absolute deviation via a full-data quantile;
potentially memory-intensive and spillable), and `category_stats` (one grouped
scan returning only top-K categories plus scalar cardinality, rare-level,
coverage and Shannon entropy results). `category_stats_sample` applies those
grouped statistics to the engine's deterministic sample and is explicitly
marked sampled by its caller. Every caller-controlled column is quoted through
`quote_identifier`; query values are bound parameters.

For wide tables (>50 columns), full-row duplicate counting uses two independently
salted 64-bit hashes over a packed row and counts distinct hash pairs. At 2.3M
rows, the birthday-bound collision probability for a 128-bit key is below
8e-27. This is exact up to that negligible collision probability. Tables with
at most 50 columns, or calls with `exact=True`, retain exact packed-row
grouping.

`DataEngine.sample_columns` is the projected counterpart to `sample`: it uses
the same deterministic row-hash predicate and seed while selecting only the
requested columns (plus an optional stratification column). Advanced EDA uses
it to keep sampled memory proportional to selected columns rather than table
width. The result remains tied to the input Parquet row order; rewriting rows
can change the selected sample.

CSV ingestion removes sparse interior summary records only when DuckDB's
typed-read rejection identifies a conflicting row and its fill ratio is below
5% (with sampled median fill at least 30%). Each removed record is recorded in
the ledger and metadata; unmatched removals are a typed data error. After
conversion, VARCHAR candidates are scanned for strict numeric coverage.
Promotion requires every non-null value to match a decimal/exponent pattern
that disallows leading-zero identifiers; each promoted column records coverage
evidence. The extra scan and rewrite trade time and I/O for correct types on
columns null in DuckDB's initial sample.
