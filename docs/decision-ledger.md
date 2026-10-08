# Decision Ledger

The ledger is an append-only record of automatic choices and explicit user
overrides. Its package is independent of persistence: `glassbox.ledger` defines
the entry model, `LedgerStore` protocol, in-memory store, query operations and
renderers. SQLite persistence is implemented in
`glassbox.orchestration.metadata`; orchestration bridges ingestion reports to
the ledger. Ingest does not import orchestration.

## Entry schema

```text
run_id, seq, stage, subject, decision, reasons, evidence, confidence,
alternatives, overridable, overrides, actor, reason_for_override, timestamp
```

`seq` starts at 1 independently for each run. The display id is derived as
`D-0001`, `D-0002`, and so on; it is not a separately stored identifier.
Reasons must be non-empty, evidence must be JSON serializable, confidence is
in `[0, 1]`, and timestamps are timezone-aware UTC.

## Overrides

An override appends a new entry with `overrides` pointing at the sequence it
replaces. It records the actor and reason. The original entry is never modified
or removed. `query()` hides superseded entries by default; pass
`include_superseded=True` to view the complete history. `effective()` returns the
latest decision for each `(stage, subject)` pair.

## SQLite schema

The `ledger_entries` table stores one row per decision and has a unique
`(run_id, seq)` constraint plus an index on `(run_id, stage, subject)`. JSON
arrays and evidence are stored in JSON text columns. SQLite assigns each append
the next sequence inside a write transaction.

## Usage

```python
ledger.record(
    stage="ingestion",
    subject="csv_type_inference",
    decision="inferred_types",
    reasons=["DuckDB inferred types from the sample"],
    evidence={"fallback": False},
)
ledger.override(seq=1, new_decision="varchar", reason="Keep source values")
ledger.query(stage="ingestion", subject="csv_type_inference")
```

Markdown and HTML fragment renderers are available. The HTML renderer escapes
all data-derived text before emitting it.

The profiler writes one `column_classification` entry per column and batches
those appends. Dataset-level profiling entries capture duplicate counts,
high-missingness findings, and columns that failed an analysis. User role
overrides are appended as new entries that override the corresponding system
classification; the original classification remains in history.
