# STATE.md

Living status of the Glassbox project. Update this file at the end of every working session or task. Agents read it first.

**Last updated:** 2026-10-08
**Current milestone:** M0 Foundations and benchmark harness (in progress)
**Overall status:** M0 parts 1, 2, and 3 complete; benchmark harness remains.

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

- M0 part 1 complete: dependency setup, package metadata, version CLI, core budget/settings/errors/logging, and unit tests.
- M0 part 2 complete: safe identifiers, typed dataset and aggregate specs, the `DataEngine` protocol, configured `DuckDBEngine`, and engine tests.
- M0 part 3 complete: deterministic chunked synthetic Parquet generator, target/leakage ground truth, JSON metadata, and generator tests.

## Next up (ordered)

1. Create GitHub repo `Glassbox`, push this skeleton.
2. M0: benchmark harness recording time, peak RSS, disk, rows/sec.
3. M0: DuckDB scan of 2M-row Parquet under a fixed memory limit; record result in `docs/benchmarks.md`.
4. CI workflow: lint, type check, unit tests.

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
- Which real dataset will be used for the demo besides synthetic data? YES
- Primary development OS (affects path handling and subprocess limits; `resource` limits are Unix-only)? WINDOWS 11
- Will the React UI be needed for the portfolio, or is CLI + HTML report enough? REACT UI NEEDED

## Known risks

- Out-of-core training (M4) is the highest-effort item; keep it behind the `BatchSource` interface.
- Subprocess memory limits differ on Windows; plan a watchdog (psutil) fallback.
- Reproducibility is tiered (T1/T2/T3); never claim bit-exact results across machines.

## Benchmarks

No measurements recorded yet. See [docs/benchmarks.md](docs/benchmarks.md).

## How to update this file

Move finished items to **Done**, refresh **Next up**, record new decisions with an ADR link, add open questions, and bump **Last updated**.
