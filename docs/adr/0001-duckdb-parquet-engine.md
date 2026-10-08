# ADR-0001: DuckDB + Parquet + PyArrow as the data engine

- Status: Accepted
- Date: 2026-10-08

## Context

Glassbox must profile and analyze 1M-2M row datasets without loading them fully into memory, on modest hardware, with no required server.

## Decision

Use DuckDB for scans and aggregates, Parquet (ZSTD) as the internal storage format, and PyArrow for interchange. Wrap them behind a `DataEngine` protocol. Polars is used for small in-memory samples.

## Alternatives considered

- pandas only: simple but memory-bound.
- Dask/Spark: distributed power we do not need at 2M rows; operational cost.
- Polars as the primary engine: strong, but DuckDB's SQL aggregates and spill-to-disk fit the batched profiling design; Polars can be a second engine later.

## Consequences

Out-of-core aggregation with bounded memory; column projection and predicate pushdown; one more dependency. Column names must always be quoted identifiers.
