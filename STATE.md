# STATE.md

Living status of the Glassbox project. Update this file at the end of every working session or task. Agents read it first.

**Last updated:** 2026-10-08
**Current milestone:** M1 Walking skeleton
**Overall status:** M0 complete; M1 work is in progress.

## Summary

The design for Glassbox v2.1 is finished: layered architecture (core library and CLI first, service layer later), Decision Ledger, generate-then-execute artifacts, cost-model planner, successive-halving experiments, and in-memory / sampled / out-of-core training. M0 foundations and benchmark verification are complete; implementation proceeds with the M1 walking skeleton.

## Done

- [x] Problem definition and scope ([docs/vision.md](docs/vision.md))
- [x] Requirements ([docs/requirements.md](docs/requirements.md))
- [x] Architecture and module layering ([docs/architecture.md](docs/architecture.md))
- [x] Design docs for engine, EDA, ledger, features, training, artifacts, reproducibility
- [x] ADRs 0001-0006
- [x] Repository skeleton and documentation set
- [x] M0: package/core foundations, DataEngine, deterministic generator, benchmark harness, validation, CI and measured results
- [x] M0 exit criterion: 2M-row `row_count_schema` at 3 GB took 1.568 seconds with 108.2 MB sampled peak RSS and 0.00 MB peak temp directory, measured on code commit `3d7db61702e115745ce2fd02235f2c08f106f1c8` with a clean working tree; results are committed in `aec8029`

## In progress

- M1 Walking skeleton has started; implementation begins with streaming readers and local dataset registration.

## Next up (ordered)

1. Implement streaming CSV and Parquet readers with type fallback and disk pre-check.
2. Add source, schema, and dataset hashes plus a local dataset registry.
3. Define `DatasetStorage` and implement `LocalDatasetStorage`.
4. Add the minimal SQLite metadata store for datasets, versions, and experiments.

Details: [docs/milestones/M1.md](docs/milestones/M1.md).

## Decisions made

| ADR | Decision |
|---|---|
| [0001](docs/adr/0001-duckdb-parquet-engine.md) | DuckDB + Parquet + PyArrow as the data engine |
| [0002](docs/adr/0002-layered-library-first.md) | Library + CLI first; API, UI, cloud later |
| [0003](docs/adr/0003-generate-then-execute.md) | Generated `training.py` is the executed experiment |
| [0004](docs/adr/0004-sqlite-first-metadata.md) | SQLite first, PostgreSQL later, behind `MetadataStore` |
| [0005](docs/adr/0005-training-modes-and-out-of-core.md) | In-memory, sampled and out-of-core training modes |
| [0006](docs/adr/0006-venv-and-requirements-txt.md) | `venv` + `requirements.txt` for dependency management |
| M0 audit | Use exact `count_distinct` for all columns by default at budgets of at least 1 GB; DuckDB approximate distinct counts are screening signals only, with exact counts for estimated unique ratios >=0.5 |

## Open questions

- License (Apache-2.0)?
- Minimum Python version is Python >=3.11 as requested; maintain Python 3.11 compatibility.
- ResourceBudget uses positive finite `memory_gb` and `time_minutes`, and an integer `threads >= 1`; watchdog memory threshold is returned in GB as 85% of the configured memory.
- Deterministic sampling uses DuckDB `file_row_number` (available in the installed DuckDB 1.5.6); results are tied to Parquet row order and are not invariant to rewriting rows in a different order.
- Generator duplicates copy all feature values and missingness but assign a new `customer_id`, reconciling duplicate feature rows with the required unique identifier.
- The generator keeps all 44 required special columns when `--cols` is smaller than 44; requested and effective counts are both written to the metadata sidecar.
- The final benchmark run used the checked-in `data/synth_2m.parquet`; process-tree RSS was sampled every 50 ms with the Windows peak-working-set cross-check. Its JSON records code commit `3d7db61702e115745ce2fd02235f2c08f106f1c8` and a clean working tree.
- DuckDB approximate distinct counts differed from exact counts by more than 2% on 32/50 columns; median relative error was 6.9574%, maximum 33.8569%, and `customer_id` was underestimated by 6.6537%. Exact all-column counts took 5.404 s / 825.8 MB at 3 GB and 5.237 s / 675.7 MB at 1 GB. The sidecar contains no true distinct-count fields.
- Fresh-process baseline RSS for import + engine setup + a 10-row count was 105.566-107.234 MB across three runs (median 105.707 MB). DuckDB `memory_limit` bounds DuckDB buffers, not process RSS; budgets below 0.5 GB are unsupported.
- `exact_duplicates` spilled 154.03 MB at 1 GB and 438.81-498.56 MB at 0.5/0.25 GB; its 1 GB run peaked at 1,027.97 MB RSS, slightly above the configured DuckDB limit. It failed with typed `MEMORY_LIMIT` at 0.1 GB after writing temp files. `exact_distinct_all` spilled twice and failed once at 0.5 GB, then failed in every trial at 0.25/0.1 GB.
- Corrected correlation validation found 30 undefined pairs, all involving `constant_value`; there were no unexpected NaNs or symmetry/range failures. The seven additional values flagged by the earlier strict range check are diagonal self-correlations for `normal_03`, `normal_05`, `normal_09`, `normal_15`, `support_tickets`, `zero_inflated_count`, and `filler_numeric_01`, each `1.0000000000000002`; the 2.22e-16 overshoot is within the corrected 1e-9 tolerance.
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

M0 engine scan scenarios and environment: [docs/benchmarks.md](docs/benchmarks.md). The run JSON is committed at [benchmarks/results/latest.json](benchmarks/results/latest.json); provenance records code commit `3d7db61702e115745ce2fd02235f2c08f106f1c8` and a clean working tree.

## How to update this file

Move finished items to **Done**, refresh **Next up**, record new decisions with an ADR link, add open questions, and bump **Last updated**.
