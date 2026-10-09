# STATE.md

Living status of the Glassbox project. Update this file at the end of every working session or task. Agents read it first.

**Last updated:** 2026-10-09
**Current milestone:** M2 Intelligence
**Overall status:** M0 and M1 are complete. The corrected clean-tree end-to-end benchmark completed the requested matrix, with Logistic subprocess memory-watchdog failures recorded at several larger sizes; M2 analysis work is next.

## Summary

The design for Glassbox v2.1 is finished: layered architecture (core library and CLI first, service layer later), Decision Ledger, generate-then-execute artifacts, cost-model planner, successive-halving experiments, and in-memory / sampled / out-of-core training. M0 foundations and the M1 walking skeleton are complete; implementation proceeds with M2 intelligence work.

## Done

- [x] Problem definition and scope ([docs/vision.md](docs/vision.md))
- [x] Requirements ([docs/requirements.md](docs/requirements.md))
- [x] Architecture and module layering ([docs/architecture.md](docs/architecture.md))
- [x] Design docs for engine, EDA, ledger, features, training, artifacts, reproducibility
- [x] ADRs 0001-0006
- [x] Repository skeleton and documentation set
- [x] M0: package/core foundations, DataEngine, deterministic generator, benchmark harness, validation, CI and measured results
- [x] M0 exit criterion: 2M-row `row_count_schema` at 3 GB took 1.568 seconds with 108.2 MB sampled peak RSS and 0.00 MB peak temp directory, measured on code commit `3d7db61702e115745ce2fd02235f2c08f106f1c8` with a clean working tree; results are committed in `aec8029`
- [x] M1 part 1: magic-byte validation, streaming CSV-to-Parquet conversion, type fallback decisions, source/schema/dataset hashes, atomic local registration, storage protocol, and `glassbox ingest`
- [x] M1 ingestion benchmarks: 100K-2M CSV ingestion and dataset hashing at 3 GB, 1 GB, and 0.5 GB; corrected results are in `benchmarks/results/latest.json` and [docs/benchmarks.md](docs/benchmarks.md)
- [x] M1 part 2: append-only Decision Ledger, in-memory and SQLite stores, metadata migrations, ingestion registration bridge, and dataset/ledger CLI commands
- [x] M1 part 3: batched ledger appends, typed batched profiler, profile-only cache, column classifier, classification ledger entries, and `glassbox profile`
- [x] M1 profiling benchmark: 100K-2M at 3 GB and 2 GB, three 2M runs per budget, cache-hit timing, and 2M ground-truth validation; results are in [docs/benchmarks.md](docs/benchmarks.md)
- [x] M1 part 4: problem type detection and ledgered metric/imbalance decisions; deterministic train/validation/test split core with one-use test lockbox; frozen linear/GBDT preprocessing specs, planner, train-fitted transformers, builder, projected feature loader, and `glassbox plan`
- [x] M1 part 5: frozen experiment specs, Dummy/Logistic/LightGBM trainers, evaluation and validation-only model comparison, experiment tracking tables, and models/experiments CLI
- [x] M1 part 6 implementation: portable generated training/preprocessing/evaluation/predict scripts, process-tree runner, one-time test evaluation, artifact manifest and `glassbox run` / `glassbox predict`
- [x] M1 generated-code checks: hostile feature names remain in JSON, generated training reruns with identical fixture metrics/predictions, package manifest verifies, and chunked package prediction works
- [x] M1 orchestration integration: all three generated trainers are exercised on a 20K generated dataset; a failed model still permits a dummy package
- [x] Logistic validation threshold tuning uses sorted cumulative counts rather than rescanning every prediction for every score candidate; a 200K-score regression test covers the scalable path
- [x] M1 exit criterion: 10 clean-tree 100K/1M/2M trials at 2/3 GB succeeded; at 2M, max process-tree RSS was 1,935.6 MB at 3 GB and 1,487.2 MB at 2 GB, below the 85% watchdog threshold. The 2M LightGBM package-source rerun matched validation metrics and the 1,000-row prediction sample exactly in 78.775 s; results were measured on clean commit `f5daa7b`.

## In progress

- M2 Intelligence is now active. M1 implementation, tests, generated-code round trip and measured exit criterion are complete.

## Next up (ordered)

1. Implement the M2 cost-model planner and analyzer interfaces from the M2 scope in [ROADMAP.md](ROADMAP.md).
2. Add leakage detection tiers 1-3 and ledgered findings, then integrate warnings into experiment planning.
3. Expand the analyzer set and add split-strategy resolution, successive halving and bootstrap confidence intervals.
4. Add the static HTML report and validate the M2 fault-isolation exit criterion.

## Decisions made

| ADR | Decision |
|---|---|
| [0001](docs/adr/0001-duckdb-parquet-engine.md) | DuckDB + Parquet + PyArrow as the data engine |
| [0002](docs/adr/0002-layered-library-first.md) | Library + CLI first; API, UI, cloud later |
| [0003](docs/adr/0003-generate-then-execute.md) | Generated `training.py` is the executed experiment |
| [0004](docs/adr/0004-sqlite-first-metadata.md) | SQLite first, PostgreSQL later, behind `MetadataStore` |
| [0005](docs/adr/0005-training-modes-and-out-of-core.md) | In-memory, sampled and out-of-core training modes |
| [0006](docs/adr/0006-venv-and-requirements-txt.md) | `venv` + `requirements.txt` for dependency management |
| M0 audit | DuckDB `approx_count_distinct` had 6.9574% median and 33.8569% maximum relative error on this data; use exact counts for decisions. Approximate counts for float columns may be used as a screening signal only. |
| M1 ingestion | `source_filename` is escaped metadata only; storage paths use the dataset hash. If sampled CSV types conflict and DuckDB does not identify a column, retry with all columns as VARCHAR. |
| M1 memory calibration | DuckDB's `memory_limit` is `memory_gb * Settings.duckdb_memory_fraction`; the fraction is configurable from 0.3 to 0.9 and defaults to 0.7. The supported `ResourceBudget` minimum is 2 GB: 1 GB failed the all-scenario/RSS criterion; at 2 GB and 0.7 all four measured scenarios succeeded without spills and stayed below 0.85 RSS/budget. |
| M1 metadata | SQLite migrations are packaged with the metadata module and applied on store open. Ingestion runs use the minimal generic `runs` table; experiment-specific tables are deferred. |
| M1 profiling | Integer/string/boolean/date/timestamp cardinalities are exact; float/decimal approximate counts are marked and excluded from decisions. Classifier overrides are ledgered as appended overrides. |
| M1 experiments | LightGBM uses validation data for early stopping with patience 50; class weights remain unset to preserve observed class prevalence. Validation metrics alone choose a model; ties resolve by model name. Current scikit-learn retained float32 LogisticRegression coefficients in the local probe; memory estimates reserve extra solver workspace conservatively. |
| M1 artifacts | Validation F1 threshold selection sorts the validation scores once and uses cumulative positive counts, preserving the highest-threshold tie break in O(n log n) instead of evaluating every threshold against all rows. |
| M1 generated execution | `training.py` is the only production training path; all selected models use the same deterministic nested train sample and full validation set. `evaluation.py --final` claims a one-use marker before reading test rows. |
| M1 modeling | Problem, split and preprocessing choices are frozen JSON-safe specs; learned transformer state is fitted on train only. The memory estimator compares estimated process peak RSS with 70% of budget; out-of-core behavior is deferred to M4. Standalone preprocessing calibration still shows underestimation cases, so estimates remain advisory; actual M1 end-to-end runs stayed below watchdog thresholds. |
| Preprocessing calibration | Peak RSS uses a component estimate (256 MiB baseline, 0.75x profiler width for scan/setup residency, raw frame, transformed matrix, 0.5x raw and matrix transient factors, 10% margin); the planner caps estimates at 70% of the memory budget. A too-large train split selects a deterministic nested sample with a 50,000-row minimum. |
| Profiler performance audit | High-cardinality validation compares exact cardinalities with the uniform occupancy expectation `levels * (1 - exp(-nonnull_rows / levels))` at 10% tolerance; approximate sketches are not suitable for that validation at small row counts. Approximate profile counts are clamped to non-null rows but remain marked approximate. |
| Profiler performance audit | Reuse one deterministic Arrow sample for sampled mode shares, cache classifier evidence and identifier-excluded duplicates by the full relevant inputs, and skip the full-row duplicate scan when an exact unique column proves there are no full-row duplicates. Golden fixtures change only with explained profiling behavior changes. |

## Open questions

- Lending Club’s requested temporal validation was not run: generated M1 experiment configs only support random row indices; a defensible issue-date split needs the M2 split/planning interface. The audit’s binary run did not reach model training.
- Portable subprocess controls enforce timeout and sampled process-tree RSS only. Network isolation and OS-specific rlimits/job objects are not implemented in M1.

- Generator metadata roles `leaky` and `temporal_leaky` are compared to BOOLEAN and DATETIME respectively because the generator's metadata describes their leakage purpose while the current classifier only assigns underlying column types; the target maps to TARGET.
- Profile cache filenames use the first 20 hex characters of validated profiler/config hashes to keep paths usable on Windows; full hash inputs still determine the cache key material.
- `glassbox plan` is an M1 planning preview and writes `spec.json`; the separate `plan.yaml` human review gate remains an M2 design step. An explicit attempt to include the target as a predictor is rejected to prevent target leakage even though other default exclusions may be overridden.
- Temporal and group split strategies remain unsupported; regression defaults to random splitting because quantile stratification is not implemented. Implement these as part of M2 split strategy work.

- License (Apache-2.0)?
- Minimum Python version is Python >=3.11 as requested; maintain Python 3.11 compatibility.
- Trainer/experiment benchmark wall time is the fit operation after profile/classify/plan/split setup; measured subprocess peak RSS includes setup. 2M runs use three repetitions and report median operation time and maximum process-tree RSS.
- ResourceBudget uses finite `memory_gb >= 2.0` and positive finite `time_minutes`, and an integer `threads >= 1`; watchdog memory threshold is returned in GB as 85% of the configured memory.
- Deterministic sampling uses DuckDB `file_row_number` (available in the installed DuckDB 1.5.6); results are tied to Parquet row order and are not invariant to rewriting rows in a different order.
- Generator duplicates copy all feature values and missingness but assign a new `customer_id`, reconciling duplicate feature rows with the required unique identifier.
- The generator keeps all 44 required special columns when `--cols` is smaller than 44; requested and effective counts are both written to the metadata sidecar.
- The final benchmark run used the checked-in `data/synth_2m.parquet`; process-tree RSS was sampled every 50 ms with the Windows peak-working-set cross-check. Its JSON records code commit `3d7db61702e115745ce2fd02235f2c08f106f1c8` and a clean working tree.
- DuckDB approximate distinct counts differed from exact counts by more than 2% on 32/50 columns; median relative error was 6.9574%, maximum 33.8569%, and `customer_id` was underestimated by 6.6537%. Exact all-column counts took 5.404 s / 825.8 MB at 3 GB and 5.237 s / 675.7 MB at 1 GB. The sidecar contains no true distinct-count fields.
- Fresh-process baseline RSS for import + engine setup + a 10-row count was 105.566-107.234 MB across three runs (median 105.707 MB). DuckDB `memory_limit` bounds DuckDB buffers, not process RSS. The M1 watchdog kills at 85% of the budget, so DuckDB is configured to 70% of the budget after calibration. The supported minimum is now 2 GB.
- Historical M1 ingestion runs at 0.5 GB peaked at 733.0 MB RSS for 2M-row CSV ingestion and 635.0 MB for dataset hashing. Those earlier measurements used a 60% DuckDB cap and pre-buffered dataset hashing; they are not supported-budget guarantees.
- `exact_duplicates` spilled 154.03 MB at 1 GB and 438.81-498.56 MB at 0.5/0.25 GB; its 1 GB run peaked at 1,027.97 MB RSS, slightly above the configured DuckDB limit. It failed with typed `MEMORY_LIMIT` at 0.1 GB after writing temp files. `exact_distinct_all` spilled twice and failed once at 0.5 GB, then failed in every trial at 0.25/0.1 GB.
- Corrected correlation validation found 30 undefined pairs, all involving `constant_value`; there were no unexpected NaNs or symmetry/range failures. The seven additional values flagged by the earlier strict range check are diagonal self-correlations for `normal_03`, `normal_05`, `normal_09`, `normal_15`, `support_tickets`, `zero_inflated_count`, and `filler_numeric_01`, each `1.0000000000000002`; the 2.22e-16 overshoot is within the corrected 1e-9 tolerance.
- Which real dataset will be used for the demo besides synthetic data? YES
- Primary development OS (affects path handling and subprocess limits; `resource` limits are Unix-only)? WINDOWS 11
- Will the React UI be needed for the portfolio, or is CLI + HTML report enough? REACT UI NEEDED
- CSV ingestion assumes comma-delimited records and a header row. DuckDB uses a 100,000-row inference sample; malformed rows fail with DuckDB's diagnostic unless explicit `lenient=True` is used.
- `schema_hash` uses ordered Arrow logical types and field nullability. `dataset_hash` feeds fixed 65,536-row Arrow IPC column batches into SHA-256 across Parquet row-group boundaries; CSV and Parquet identities differ when CSV inference changes a logical dtype.
- CSV conversion is a write operation beyond the read-only `DataEngine` protocol, exposed on `DuckDBEngine`; the protocol remains read-only.
- SQLite does not preserve timezone offsets in `DateTime` values; ledger reads interpret stored timestamp values as UTC. All writer timestamps are normalized to UTC before insertion.
- Ingestion registration uses the escaped `source_filename` as `datasets.name` because the current ingest report has no separate display-name field. The SQLite `runs` table stays generic/minimal until experiment-specific metadata is implemented.
- Dataset hashing must construct `ParquetFile(pre_buffer=False)`: PyArrow's default pre-buffering accumulated source column buffers across a file (2M/4M end RSS 638.7/804.1 MB). The bounded reader retains the same hash with end RSS 221.5/216.7 MB and Arrow pool high-water mark 102.7 MB; Arrow allocated bytes at completion are zero.
- Calibration: no tested fraction (0.5, 0.6, 0.7) met the all-scenario success/no-spill and <=0.85 RSS/budget criterion at 1 GB. At 0.5, exact distinct and duplicate scans spilled; at 0.6 exact distinct failed typed; at 0.7 exact duplicates spilled and peaked at 870.7 MB (0.8503 ratio). At 2 GB with 0.7 all four measured scenarios succeeded without spills; max peak RSS was 984.3 MB (0.481 ratio). Calibration values and clean-tree provenance are in [docs/benchmarks.md](docs/benchmarks.md).

## Known risks

- The generated-code runner enforces timeout and sampled process-tree RSS but does not enforce network isolation or OS-specific resource limits.

- Historical 2M/2GB fit runs peaked at 1,888.2 MiB (linear) and 1,839.5 MiB (GBDT), above the 1,740.8 MiB 85% watchdog limit. The previous estimate omitted process baseline and transformation temporaries. The new 70% peak-RSS guard and sampled mode are intended to keep planning below this observed risk; clean-tree benchmark results still need to validate the model across all sizes.

- Exact duplicate scans and exact string/integer cardinalities remain major profile costs when no complete unique column proves that full-row duplicates are zero; the 2M identifier-excluded duplicate count still requires an exact scan.
- The profiler performance audit found approximate high-cardinality estimates are the source of the old 20K validator warning. At 20K rows, `email_domain_id` had 1,008 nulls, 18,992 non-null values, 15,729 exact distinct values (0.828191 unique ratio); `merchant_id` had 2,049 nulls, 17,951 non-null values, 15,003 exact distinct values (0.835775). Uniform occupancy expectations were 15,801.46 and 15,081.98. At 2M rows, both exact counts were 50,000. The generator is uniform and unchanged; validation now checks exact counts with the occupancy formula and 10% tolerance.
- The classifier correctly does not call `email_domain_id` or `merchant_id` identifiers at 20K: the exact non-null unique ratios (0.828191 and 0.835775) are below the configured 0.99 identifier threshold. Their identifier-like names alone are insufficient.
- `approx_count_distinct` can overestimate beyond the non-null row count; profile counts are now clamped while retaining `distinct_is_exact=false`.
- Profile timing records include sampled in-process RSS. The exact identifier-excluded duplicate aggregation is still the largest remaining RSS stage; profile/cache code keeps no per-row result lists on the optimized path.
- Clean-tree profiling took 34.206 s median at 2M/3 GB and 31.872 s at 2M/2 GB; stage timings show identifier-excluded duplicate aggregation peaked at 1,056.5 MB. RSS remained near the old ~1.06 GB 2M level after optimizations because that exact DuckDB aggregate dominates; this is below the 2 GB nominal budget's 85% watchdog threshold (1,054.5/2,048 = 0.515), and is within the 3 GB budget. At 1M/2 GB, maximum RSS was 648.0 MB versus the prior 707.5 MB result. PyArrow retained zero allocated bytes at process end with a 16.3 MB pool high-water mark; RSS start/end at 2M was about 73/170 MB, so Python-held Arrow data does not explain the ~1.06 GB stage peak.

- Out-of-core training (M4) is the highest-effort item; keep it behind the `BatchSource` interface.
- Subprocess memory limits differ on Windows; plan a watchdog (psutil) fallback.
- Reproducibility is tiered (T1/T2/T3); never claim bit-exact results across machines.
- `approx_count_distinct` is inaccurate on this synthetic dataset (median relative error 6.9574%, maximum 33.8569%). The profiler must use exact counts for decisions; approximate float cardinalities are acceptable only as a screening signal.
- The M0 correlation audit passed after excluding the 30 undefined values involving the constant column; no unexpected undefined pairs, diagonal failures, or symmetry failures remained.
- Lending Club real-data audit (2026-10-09): ingestion accepted two padded funding-summary footer rows and fell back all 151 columns to VARCHAR; profile/classify peaked around 1.7 GB and the default Windows console encoding caused a UnicodeEncodeError until PYTHONUTF8 was enabled.
- `glassbox plan --target loan_status` fails because the null target group is passed to `count(target)` and becomes a zero-sized class; all four plans failed despite observed class counts being at least 40.
- The binary Lending Club runs at 2 GB and 3 GB could not find an eligible trainer for even the 50,000-row minimum after excluding identified payment, servicing, hardship and settlement fields; no model metrics/artifact were produced. This dataset remains unsupported by the current all-in-memory plan path.
- Manual 200K association screen found strong post-outcome signals (`next_pymnt_d` NMI 0.7826, `out_prncp` stump accuracy lift 0.3880) and a 38.4% shared missingness pattern in later-vintage bureau fields. The numeric stump screen is in-sample and is evidence for leakage review, not an unbiased predictive metric.
- The real-data audit’s projected leakage scan took 102.96 s and peaked at 3,725.0 MB RSS even though it projected one column at a time; the process-level memory cost of repeated DuckDB scans / Windows runtime remains high and should be measured before scaling this audit method further.
- Sampled process-tree RSS can exceed DuckDB's `memory_limit` and the nominal ResourceBudget because the DuckDB limit covers its buffers, not the full Python/Arrow process. The 0.5 GB ingestion/hash results above are a concrete example.
- Preprocessing benchmark stage runs currently include unmeasured profile/classify/plan setup in the subprocess RSS peak; operation wall times and in-process stage RSS are reported separately. Do not interpret process-level peak RSS as the isolated stage peak.
- The 1 GB calibration failed the no-spill and <=0.85 RSS/budget criterion at fractions 0.5, 0.6, and 0.7; the supported minimum was raised to 2 GB, where fraction 0.7 passed all four scenarios without spilling.
- The stage-accurate preprocessing benchmark on `9e89002` found process-tree RSS above the in-process stage RSS during transient sklearn fit allocations. The proposed memory model underestimates 22 fit measurements; several sampled fits exceed the 85% watchdog threshold (including 2M linear at both 2 GB and 3 GB). The 1–1.6x calibration criterion is therefore not met and must not be treated as validated. Follow-up: capture transient allocations more frequently and reduce dense intermediate copies before recalibrating the model. Full numbers and stage timings are in [docs/benchmarks.md](docs/benchmarks.md).
  - The linear preprocessing fix bounds and scales numeric-like outputs; successful clean generated runs now give Logistic AP 0.332233 at 100K, 0.333451 at 1M/3GB and 0.334246 at 2M/2GB, with convergence. However, Logistic was killed by the RSS watchdog at 1M/2GB, all three 2M/3GB trials, and the first 2M/2GB trial. The failure reason is recorded in benchmark JSON; predictor memory is still a risk.
  - The corrected end-to-end run exceeded the 85% watchdog RSS threshold at 1M/2GB and all six 2M trials (both budgets), although runs completed unless an individual model was killed. See the per-trial table in `docs/benchmarks.md`.
- `approx_count_distinct` expected range for high-cardinality columns uses the generator's documented 50,000 levels and intended null rate; the metadata sidecar records role/null rate but not the cardinality count.

## Benchmarks

M0-M1 results are carried forward in [docs/benchmarks.md](docs/benchmarks.md). The corrected end-to-end matrix is in [benchmarks/results/latest.json](benchmarks/results/latest.json), measured on code commit `62b46fea29b7658754fb79ce396b4495694a5549` with `working_tree_dirty: false`. All 10 orchestration trials completed; Logistic failed with typed MEMORY_LIMIT in five model runs. The 2M package-source rerun took 39.071 s and matched validation metrics and the 1,000-row prediction sample exactly.

## How to update this file

Move finished items to **Done**, refresh **Next up**, record new decisions with an ADR link, add open questions, and bump **Last updated**.
