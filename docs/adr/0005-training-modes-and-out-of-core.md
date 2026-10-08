# ADR-0005: In-memory, sampled and out-of-core training modes

- Status: Accepted
- Date: 2026-10-08

## Context

Some models need all data in memory; others can learn from batches. Datasets of 1M-2M+ rows may not always fit the memory budget.

## Decision

Trainers declare `supports_out_of_core`. The planner picks IN_MEMORY, SAMPLED or OUT_OF_CORE from cost estimates and logs the choice in the ledger. Out-of-core uses Parquet shards and a `BatchSource` (LightGBM `Sequence`, XGBoost external memory, SGD `partial_fit`). Implemented in milestone M4 after the in-memory path is solid.

## Alternatives considered

- Always sample: loses information for large data.
- Distributed training: unneeded complexity at this scale.

## Consequences

Higher implementation effort; possible small metric differences versus in-memory runs, recorded in the ledger; generated code must include the same batch-loading logic.
