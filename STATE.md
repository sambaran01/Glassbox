# STATE.md

Living status of the Glassbox project. Update this file at the end of every working session or task. Agents read it first.

**Last updated:** 2026-10-08
**Current milestone:** M1 Walking skeleton
**Overall status:** M0 complete; M1 work is next.

## Summary

The design for Glassbox v2.1 is finished: layered architecture (core library and CLI first, service layer later), Decision Ledger, generate-then-execute artifacts, cost-model planner, successive-halving experiments, and in-memory / sampled / out-of-core training. The repository skeleton and documentation have been created. Implementation begins with M0.

## Done

- [x] Problem definition and scope ([docs/vision.md](docs/vision.md))
- [x] Requirements ([docs/requirements.md](docs/requirements.md))
- [x] Architecture and module layering ([docs/architecture.md](docs/architecture.md))
- [x] Design docs for engine, EDA, ledger, features, training, artifacts, reproducibility
- [x] ADRs 0001-0006
- [x] Repository skeleton and documentation set

## In progress

- M0 complete: package and core foundations, DataEngine, deterministic synthetic data generator, process-tree benchmark harness, eight engine scan scenarios, CI workflows, and published results.
- M0 exit criterion re-verified on commit `828c33b4cc671285531c523e8736b4ea410adac0` with a dirty working tree: 2M-row `row_count_schema` scan at 3 GB took 1.800 seconds with 110.3 MB sampled peak RSS (112.7 MB Windows peak working-set cross-check). The 1M/2M full runs and low-memory stress runs completed without detected spill.

## Next up (ordered)

1. Implement streaming CSV and Parquet readers with type fallback and disk pre-check.
2. Add source, schema, and dataset hashes plus a local dataset registry.
3. Define `DatasetStorage` and implement `LocalDatasetStorage`.
4. Add the minimal SQLite metadata store for datasets, versions, and experiments.

Details: [docs/milestones/M0.md](docs/milestones/M0.md).

## Decisions made

| ADR | Decision |
|---|---|
| [0001](docs/adr/0001-duckdb-parquet-engine.md) | DuckDB + Parquet + PyArrow as the data engine |
| [0002](docs/adr/0002-layered-library-first.md) | Library + CLI first; API, UI, cloud later |
| [0003](docs/adr/0003-generate-then-execute.md) | Generated `training.py` is the executed experiment |
| [0004](docs/adr/0004-sqlite-first-metadata.md) | SQLite first, PostgreSQL later, behind `MetadataStore` |
| [0005](docs/adr/0005-training-modes-and-out-of-core.md) | In-memory, sampled and out-of-core training modes |
| [0006](docs/adr/0006-venv-and-requirements-txt.md) | `venv` + `requirements.txt` for dependency management |

## Open questions

- License (Apache-2.0)?
- Minimum Python version is Python >=3.11 as requested; maintain Python 3.11 compatibility.
- ResourceBudget uses positive finite `memory_gb` and `time_minutes`, and an integer `threads >= 1`; watchdog memory threshold is returned in GB as 85% of the configured memory.
- Deterministic sampling uses DuckDB `file_row_number` (available in the installed DuckDB 1.5.6); results are tied to Parquet row order and are not invariant to rewriting rows in a different order.
- Generator duplicates copy all feature values and missingness but assign a new `customer_id`, reconciling duplicate feature rows with the required unique identifier.
- The generator keeps all 44 required special columns when `--cols` is smaller than 44; requested and effective counts are both written to the metadata sidecar.
- The M0 engine benchmark used the checked-in `data/synth_2m.parquet`; this Windows run sampled process-tree RSS every 50 ms and recorded `peak_wset` as a cross-check. No tested scenario failed or reported spill at either configured memory budget (3 GB or 1 GB).
- Which real dataset will be used for the demo besides synthetic data? YES
- Primary development OS (affects path handling and subprocess limits; `resource` limits are Unix-only)? WINDOWS 11
- Will the React UI be needed for the portfolio, or is CLI + HTML report enough? REACT UI NEEDED

## Known risks

- Out-of-core training (M4) is the highest-effort item; keep it behind the `BatchSource` interface.
- Subprocess memory limits differ on Windows; plan a watchdog (psutil) fallback.
- Reproducibility is tiered (T1/T2/T3); never claim bit-exact results across machines.
- On the 2M-row validation, DuckDB `approx_count_distinct(customer_id)` returned 1,866,926 (6.6537% below 2M), outside the requested 5% check; high-cardinality estimates and other distinct checks passed.
- `corr_matrix` validation failed: 37 of 465 correlations were undefined/NaN, including correlations against `constant_value`, and the constant column's diagonal was NaN. No engine or generator change was made during this audit.
- All six requested low-memory scenarios completed at 0.25 GB and 0.1 GB with no detected temp spill. At 0.1 GB, sampled process-tree RSS was 1.588x-2.478x the DuckDB memory setting; this setting is not an OS process-memory cap.
- Spill detection samples total temp-directory bytes every 50 ms and marks a spill above 1 MiB. No real DuckDB spill was observed: a 100K unique-key group-by at 0.01 GB wrote no temp files, while a 2M unique-key group-by at 0.01 GB failed with typed `DUCKDB_FAILURE` before a spill file was observed. The monitor threshold itself is covered by a temp-file test; end-to-end spill integration remains unverified.
- `approx_count_distinct` expected range for high-cardinality columns uses the generator's documented 50,000 levels and intended null rate; the metadata sidecar records role/null rate but not the cardinality count.

## Benchmarks

Recorded engine scan scenarios and environment: [docs/benchmarks.md](docs/benchmarks.md). The run JSON is committed at [benchmarks/results/latest.json](benchmarks/results/latest.json).

## How to update this file

Move finished items to **Done**, refresh **Next up**, record new decisions with an ADR link, add open questions, and bump **Last updated**.
