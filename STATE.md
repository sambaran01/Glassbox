# STATE.md

Living status of the Glassbox project. Update this file at the end of every working session or task. Agents read it first.

**Last updated:** 2026-10-13
**Current milestone:** M2 Intelligence
**Overall status:** M0 and M1 are complete. M2 advanced analysis, leakage screening, target-aware splits, offline reporting, and the reviewable plan approval path are delivered; M2 remains in progress.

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
- [x] M1 memory regression correction: bounded linear scaling and a recalibrated estimator passed all 36 trainer/size peak checks; all 12 clean-tree 100K-2M end-to-end runs completed without a watchdog kill.
- [x] Real-data hardening follow-up: trailing footer evidence/removal, per-column type fallback, null-token settings, source-hash fast re-ingest, lenient mode, date-string formats, safe bounded CLI output and cancellation handling.
- [x] Lending Club verification: 2,260,699 rows × 151 columns ingested in 58.360 s at 986.8 MB peak RSS; two terminal rows removed. Profile completed at configured 3 GB in 84.536 s (2,306.8 MB peak); full results are in [docs/benchmarks.md](docs/benchmarks.md).
- [x] M2 part 1 implementation: exact distribution/category engine methods, cost-model planner, cache-aware scheduler, numerical and categorical analyzers, ledger stages, and `glassbox eda`.
- [x] M2 part 1 benchmark: 36 clean-tree analyzer runs on commit `012ef500dd64e789abcbf1153a41541a58cd089e`; all 16 size/budget cost checks passed, peak RSS/budget was 0.169, and the 2M `eda_all` median was 5.755 s at 2 GB / 5.710 s at 3 GB. The 2M sampled-vs-exact maximum absolute error was 0.136903 (categorical entropy); median was 0.000147 over 1,536 comparisons.
- [x] H3 partial real-data verification: all 16 binary plans completed; eight original multi-model configurations were resource-skipped with measured host requirements; excluded 2 GB and no-exclusion 3 GB dummy-only runs completed with generated package prediction and exact source replay checks. See [the H3 audit](docs/audits/lending-club-model-runs.md).
- [x] M2 part 2 advanced analyzers: datetime, target, data quality, and bounded mixed-type association integrated with the existing planner, scheduler, cache, Ledger, DataEngine, and EDA CLI; synthetic reference, CLI, cache, resource, and regression coverage added.
- [x] M2 part 2 clean-tree benchmark: 60 cold/cache-hit analyzer invocations across 100K/1M/2M rows, 50 columns, and 2 GB/3 GB budgets succeeded on clean commit `208d47b`; max process-tree RSS was 362.6 MiB. Full matrix and estimates are in [docs/benchmarks.md](docs/benchmarks.md).
- [x] Lending Club bounded EDA follow-up: binary subset measured at 1,345,310 × 151 with exact `loan_status` counts and sampled `%b-%Y`, missingness, and association evidence. H3 model training was not run. The audit-home full Parquet has 2,260,701 rows versus the prior H4 fresh-ingest record of 2,260,668; this 33-row discrepancy remains unresolved.
- [x] Correlation pair accounting fix: a pair-cap regression exposed a negative reported evaluated-pair count; fixed and versioned advanced analyzer caches before the final benchmark run.
- [x] Final M2 Part 2 verification: 301 passed, 2 skipped in 350.40 s; Ruff check and format verification passed; strict mypy passed on 30 checked source files.
- [x] M2 part 3: review-only three-tier leakage analyzer, pattern/metadata prioritization, temporal and group split strategies, frozen generated training/evaluation integration, partition identity, CLI controls, and focused test coverage.
- [x] M2 part 3 clean-tree lightweight benchmark: 36 leakage/temporal/group operations at 10K/50K/100K and 2 GB/3 GB all succeeded on `cef661c71fc24435e503a2b51af74fd49483284`; max process-tree RSS was 245.5 MiB. Cold leakage analysis measured 0.778–1.511 s; temporal/group helper construction measured 0.003–0.093 s.
- [x] Bounded Lending Club leakage follow-up on clean `2795084e68a6a42bea1ab41a6ebd0a93e2ceb38d` used the existing 1,345,310-row binary subset and completed a 20,220-row sample screen in 0.997 s at 2 GB. Configured payment, hardship, settlement, identifier, and `issue_d` fields were prioritized; the profiler evidence records `%b-%Y` coverage 1.0 on a 10,000-value sample. No model training or test evaluation was run.
- [x] M2 part 3 leakage probe split-identity follow-up: cache-versioned analyzer v2 passed 12 clean-tree synthetic leakage runs on `57195ac4e13d515f45541fb38262bea784986ebc`; all succeeded, max process-tree RSS 245.0 MiB. The same version-2 Lending Club screen took 1.188 analyzer seconds at 20,220 sampled rows and recorded its deterministic split digest.
- [x] M2 part 3 final verification: 314 passed, 2 skipped in 391.92 s; Ruff check/format passed; strict mypy passed on 53 checked source files and the benchmark runner passed its strict targeted check. Generated temporal/group reruns retained identical validation metrics, partition digests, and package predictions on test-only fixture rows.
- [x] M2 part 4 local implementation: deterministic nested successive-halving search, resource eligibility, Random Forest and HistGradientBoosting trainers, validation/final one-use test bootstrap intervals, CLI controls and ledger/metadata evidence. Candidate fitting and the multi-round coordinator both execute generated scripts.
- [x] M2 part 4 clean-tree 10K/50K/100K benchmark on `ef5c75f24325357177fd738c750884e51661c2ae`: all six successive-halving runs (2 GB/3 GB at each size) succeeded. Peak RSS was 504.648–739.668 MiB; highest RSS/budget was 0.3612. Selected-model validation AP by size was 0.295661, 0.326378 and 0.333407. Full measurements and calibration caveat are in [docs/benchmarks.md](docs/benchmarks.md).
- [x] M2 Part 4 follow-up: the generated standalone `source/search.py` now coordinates and executes the complete successive-halving search and its one-use test evaluation. A 3K-row isolated package replay reproduced both rounds, candidate subset identities, validation/bootstrap results, winner, test metrics, and 100 held-out predictions exactly. Candidate timeout cleanup and failure-state fault injection are covered. Focused replay measurements and the dirty-tree provenance are in [docs/benchmarks.md](docs/benchmarks.md).
- [x] M2 Part 6 reviewable plan gate: versioned safe `plan.yaml` exports canonical `ExperimentConfig` candidates; typed overrides and approvals are Ledgered; shared settings update atomically across candidates; executable identity binds dataset/schema and candidate settings; `run --plan` is gated and executes those exact configs; package manifests and offline reports expose plan provenance. The 5K lifecycle and isolated training replay are tested.
- [x] Corrected memory-calibration interpretation for shared-hash Dummy worker measurements. Runner-shared hash checks are now labeled phase-mismatched; a same-rung 3K comparison measured a 16.05 MiB hash-phase difference plus remaining conservative featureless-preprocessing estimation. Safety gates are unchanged; large-row Dummy recalibration remains unverified.
- [x] Offline HTML reporting: reports render from saved AnalysisBundles, persisted experiment metadata, and package JSON; Decision Ledger entries are schema-validated and expandable; report content is escaped, deterministic, offline, and bounded. The 50/150/500-column synthetic benchmark and an existing generated-package smoke test are recorded in [docs/benchmarks.md](docs/benchmarks.md).

## In progress

- M2 Intelligence is active. Advanced analyzers, leakage screening, target-aware splits, generated successive-halving replay, new in-memory trainers, bootstrap uncertainty, offline HTML reporting, and the optional human plan gate are delivered. Remaining reliability exit criteria and reusable analysis presets remain. H3 Lending Club model verification remains partial and resource-blocked.

## Next up (ordered)

1. Resolve the recorded 33-row Lending Club lineage discrepancy (2,260,701 existing full-Parquet rows versus 2,260,668 prior fresh-ingest rows) without rewriting the source; keep provenance explicit.
2. Retry the original Lending Club H3 training matrix only when stable host RAM meets its recorded per-run preflight requirements; plans and dummy-only baselines are verified, while real-data Logistic and LightGBM remain unrun.
3. Finish remaining M2 reliability benchmarks and fault-isolation exit criteria; reusable analysis presets remain a separate open item.
4. Defer 1M+ search scaling, calibrated RF/HistGradientBoosting memory, full generated search-coordinator replay and temporal/group model-scale validation to cloud infrastructure.

## Decisions made

| ADR | Decision |
|---|---|
| [0001](docs/adr/0001-duckdb-parquet-engine.md) | DuckDB + Parquet + PyArrow as the data engine |
| [0002](docs/adr/0002-layered-library-first.md) | Library + CLI first; API, UI, cloud later |
| [0003](docs/adr/0003-generate-then-execute.md) | Generated `training.py` is the executed experiment |
| [0004](docs/adr/0004-sqlite-first-metadata.md) | SQLite first, PostgreSQL later, behind `MetadataStore` |
| [0005](docs/adr/0005-training-modes-and-out-of-core.md) | In-memory, sampled and out-of-core training modes |
| [0006](docs/adr/0006-venv-and-requirements-txt.md) | `venv` + `requirements.txt` for dependency management |
| [0007](docs/adr/0007-leakage-screening-and-target-aware-splits.md) | Review-only bounded leakage tiers; explicit temporal/group split semantics; combined constraint rejected |
| M0 audit | DuckDB `approx_count_distinct` had 6.9574% median and 33.8569% maximum relative error on this data; use exact counts for decisions. Approximate counts for float columns may be used as a screening signal only. |
| M1 ingestion | `source_filename` is escaped metadata only; storage paths use the dataset hash. Named conversion conflicts retry only that column as VARCHAR; whole-file `all_varchar` is a warning-level last resort. Fast re-ingest keys source SHA-256 plus footer/null/lenient/version options. |
| M2 part 1 cost model | Numerical estimate is 0.6 s + 0.137 s per million row-columns; categorical estimate is 0.11 s + 0.045 s per million row-columns, calibrated on local 100K–2M synthetic data. See docs/benchmarks.md for measured validation. |
| M1 memory calibration | DuckDB's `memory_limit` is `memory_gb * Settings.duckdb_memory_fraction`; the fraction is configurable from 0.3 to 0.9 and defaults to 0.7. The supported `ResourceBudget` minimum is 2 GB: 1 GB failed the all-scenario/RSS criterion; at 2 GB and 0.7 all four measured scenarios succeeded without spills and stayed below 0.85 RSS/budget. |
| M1 metadata | SQLite migrations are packaged with the metadata module and applied on store open. Ingestion runs use the minimal generic `runs` table; experiment-specific tables are deferred. |
| M1 profiling | Integer/string/boolean/date/timestamp cardinalities are exact; float/decimal approximate counts are marked and excluded from decisions. Classifier overrides are ledgered as appended overrides. |
| M1 experiments | LightGBM uses validation data for early stopping with patience 50; class weights remain unset to preserve observed class prevalence. Validation metrics alone choose a model; ties resolve by model name. Current scikit-learn retains float32 LogisticRegression coefficients; calibrated estimates reserve solver workspace. |
| M1 artifacts | Validation F1 threshold selection sorts the validation scores once and uses cumulative positive counts, preserving the highest-threshold tie break in O(n log n) instead of evaluating every threshold against all rows. |
| M1 generated execution | `training.py` is the only production training path; all selected models use the same deterministic nested train sample and full validation set. `evaluation.py --final` claims a one-use marker before reading test rows. |
| M2 approved plans | Executable identity hashes schema version, registered dataset/schema fingerprints and all candidate `ExperimentConfig` fields. Approval is an integrity binding, not an authenticated signature. `run --plan` is gated; legacy `run DATASET --target ...` remains intentionally ungated. |
| M1 modeling | Problem, split and preprocessing choices are frozen JSON-safe specs; learned transformer state is fitted on train only. The calibrated process peak estimate is checked against 70% of budget; out-of-core behavior is deferred to M4. The dummy estimate includes the source hash scan. |
| Preprocessing calibration | Linear quantile fitting uses a deterministic 100,000-row training subsample and at most 1,000 quantiles; other numeric-like columns use train-fitted standard scaling. Transforms use float32 batches with sparse CSR one-hot when wide. The process-tree estimator passed the 1.0-1.6x range at 100K, 500K, 1M and 2M for dummy, logistic and LightGBM (36 recorded model/trial checks). The planner caps estimates at 70% of budget and selects a nested sample with a 50,000-row minimum. |
| Profiler performance audit | High-cardinality validation compares exact cardinalities with the uniform occupancy expectation `levels * (1 - exp(-nonnull_rows / levels))` at 10% tolerance; approximate sketches are not suitable for that validation at small row counts. Approximate profile counts are clamped to non-null rows but remain marked approximate. |
| Profiler performance audit | Reuse one deterministic Arrow sample for sampled mode shares, cache classifier evidence and identifier-excluded duplicates by the full relevant inputs, and skip the full-row duplicate scan when an exact unique column proves there are no full-row duplicates. Golden fixtures change only with explained profiling behavior changes. |

## Open questions

- The profile schema currently exposes 1% and 99% quantiles; numerical histograms use those available bounds rather than 0.5% and 99.5%. Extend the profile quantile set in a later schema change if the tighter histogram range is required.

- Lending Club's mid-file padded summaries are not removed by auto footer detection, per its trailing-only contract; should M2 ingestion offer a user-reviewed malformed/domain-summary row analyzer?
- How should sampled CSV inference widen columns that are null in the initial sample but numeric later? Current full-file DuckDB oracle found twelve secondary-applicant columns of this kind; whole-file `sample_size=-1` costs about 1,941 MB peak RSS.
- Current `glassbox profile` default budget (2 GB) cannot complete the 2.26M-row Lending Club profile. A configured 3 GB run succeeds at about 2.31 GB RSS. Decide later whether profiling commands should expose an explicit budget option or choose a safe dataset-aware default.

- Lending Club model validation with `issue_d` was not run. M2 Part 3 now supports chronological splits and profiler evidence identifies `%b-%Y`, but temporal ordering alone does not prove that each predictor was available at loan issue; H3 model training remains resource-blocked.
- Portable subprocess controls enforce timeout and sampled process-tree RSS only. Network isolation and OS-specific rlimits/job objects are not implemented in M1.

- Generator metadata roles `leaky` and `temporal_leaky` are compared to BOOLEAN and DATETIME respectively because the generator's metadata describes their leakage purpose while the current classifier only assigns underlying column types; the target maps to TARGET.
- Profile cache filenames use the first 20 hex characters of validated profiler/config hashes to keep paths usable on Windows; full hash inputs still determine the cache key material.
- `glassbox plan` retains the M1 `spec.json` preview; `--output-yaml` additionally exports a pending review plan. Executable edits require revalidation and explicit reapproval. The approval hash is not a digital signature or proof of approver identity.
- The approval guarantee applies only to `glassbox run --plan`; legacy runs without a plan remain ungated for backwards compatibility.
- Combined temporal and group splitting is explicitly unsupported because no bounded assignment guarantees both constraints. Group splitting does not guarantee class stratification; temporal splitting rejects missing or invalid timestamps instead of falling back.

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

- H3 verification on this host completed all 16 binary plans, but the eight original multi-model runs had only 1,919.4–2,250.6 MiB available versus 2,439.6–4,590.0 MiB required. An early dummy probe was stopped when host available RAM fell below 256 MiB. No new Logistic/LightGBM leakage comparison or learning curve is supported by this evidence.
- M2 Part 3 leakage findings are review signals, not proof or automatic exclusions. The local screen is capped at 30 candidate features, 20,000 sampled rows, and 20 probes; broader or scale claims require a focused audit and deferred cloud measurement. It has not produced Lending Club validation-vs-test model comparisons.
- Temporal/group construction passed deterministic fixture replay, but local performance evidence stops at 100K rows. The split helpers are not planner-managed analyzers and the combined temporal-plus-group constraint is explicitly unsupported; group splitting does not preserve class proportions by guarantee.
- The registered H3 full multiclass dataset has 2,260,701 rows, while the separate H4 fresh ingest has 2,260,668. Resolve that lineage before retrying the full multiclass case. A real-data dummy package previously ignored its tuned threshold at prediction; commit `a413b43` fixed and verified this, but earlier generated packages require regeneration.

- Lending Club ingest now meets the measured 90 s / 1.5 GB target at 2 GB configured memory on this host, but the real-file harness records DuckDB spilling 808.5 MiB to temporary storage. The full-file schema oracle reports one explained type difference: `id` is `VARCHAR` in DuckDB's `sample_size=-1` inference because it sees sparse summary rows and `BIGINT` in Glassbox after their removal. See `docs/audits/lending-club-audit.md`.

- H3 clean-tree Lending Club matrix: commit `2ceb32e1958e6fddb36eea0db22b1ef5fc6975e` remained clean across 24 independently gated plan/run operations. Every operation reached 20 RAM checks and skipped before launching Glassbox; available RAM at skip ranged from 1.726 to 2.105 GiB, below the 2 GB operation requirement of 3.363 GiB. The later M2 Part 3 EDA screen does not change this status: no H3 model metrics, packages, or learning-curve evidence were produced. See [docs/audits/lending-club-model-runs.md](docs/audits/lending-club-model-runs.md), the [bounded leakage follow-up](docs/audits/lending-club-audit.md#m2-part-3-configured-leakage-screen), and ignored results under `benchmarks/results/audit/`.
- Historical real-data hardening findings: LC-01 was fixed for null/whitespace target handling; LC-06 improved warmed profile/classification cache hits; LC-09 added safe, lineage-preserving derive. Round-3 generated classification now encodes string labels for LightGBM, but the H3 clean-tree matrix did not launch, so fresh real-data trainer compatibility remains unverified.
- Historical H2 Lending Club metrics remain useful context only: the no-exclusion 2 GB attempt reported Logistic validation AP 0.999485, while an excluded 2 GB Dummy/Logistic run used 218,034 rows and reported validation/test AP 0.395149 / 0.400200. H2 LightGBM string-label failures predate Round-3 label encoding. These values are not H3 results; the fresh H3 matrix skipped every command at RAM preflight, so no H3 leakage effect or model comparison exists.
- The corrected real-data loader normalizes string boolean values such as `Y/N`; before this fix the generated linear/GDBT loaders failed on `debt_settlement_flag` (`ValueError: could not convert string to float: 'N'` / `TypeError: Need to pass bool-like values`). Regression coverage exists in the portable preprocessing tests.
- `glassbox derive` is streaming and filters/projections are safely bound, but its current user filter grammar intentionally supports only comparisons, membership and null checks; arbitrary expressions and row-wise transformations remain unsupported.
- Historical H2 package prediction created adjacent Python bytecode; Round-3 manifest verification now ignores only `__pycache__` and `*.pyc`. Fresh H3 package prediction and manifest verification did not run because the matrix produced no package.
- Real-data audit follow-up: LC-03 per-column fallback, LC-05 terminal encoding, LC-07 trailing footer handling, LC-10 bounded output, and the date-string portion of LC-04 are implemented. LC-08 is improved versus the audit measurement (58.360 s / 986.8 MB versus 64.34 s / 1,254.9 MB), but CSV conversion remains a substantial cost. Numeric-looking semantic strings such as `term` and `emp_length` are intentionally not cast in this task.
- The classifier still assigns `next_pymnt_d` to NEAR_CONSTANT before DATETIME even though `%b-%Y` parses at 100%; evidence retains the detected date format.
- The default 2 GB profile budget fails with typed `MEMORY_LIMIT` on the 2,260,699-row/151-column Lending Club dataset during the duplicate scan. Setting `GLASSBOX_MEMORY_GB=3` succeeds at about 2.31 GB RSS, within the 3 GB watchdog threshold.
- The Lending Club full-file schema oracle now agrees on 150 of 151 columns. The remaining `id` difference is explained by the source's sparse summary records; Glassbox removes these before typing. The exact measured comparison is in `docs/audits/lending-club-audit.md`.
- The input includes two additional padded policy-total rows around lines 421,097-421,098. They are outside the trailing block and remain in the ingested file by design; the end-only footer detector must not remove middle records.

- The generated-code runner enforces timeout and sampled process-tree RSS but does not enforce network isolation or OS-specific resource limits.

- The latest memory model is calibrated on the synthetic workload and this Windows/Python/library environment. It is not a guarantee for different dtypes, encoders, sklearn versions or datasets; keep watching measured process-tree peaks as workloads change.
- Dummy memory estimates remain deliberately conservative: on the recorded 3K replay they were 359.16–363.54 MiB versus worker peaks of 171.13–188.30 MiB. The generic featureless preprocessing baseline and the once-per-search hash phase are now separately visible in reports. Do not lower the 70% planner or 85% watchdog from this small fixture; collect comparable worker measurements at larger sizes first.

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
- A direct `glassbox profile` capture against the Lending Club binary derivative did not produce output before the observation window ended; at the last live check the output file was empty and available RAM had fallen below 2 GiB. The bounded leakage analyzer completed separately using existing profile evidence; retry a standalone full profile only with monitored host headroom.
- The binary Lending Club runs at 2 GB and 3 GB could not find an eligible trainer for even the 50,000-row minimum after excluding identified payment, servicing, hardship and settlement fields; no model metrics/artifact were produced. This dataset remains unsupported by the current all-in-memory plan path.
- Manual 200K association screen found strong post-outcome signals (`next_pymnt_d` NMI 0.7826, `out_prncp` stump accuracy lift 0.3880) and a 38.4% shared missingness pattern in later-vintage bureau fields. The numeric stump screen is in-sample and is evidence for leakage review, not an unbiased predictive metric.
- The real-data audit’s projected leakage scan took 102.96 s and peaked at 3,725.0 MB RSS even though it projected one column at a time; the process-level memory cost of repeated DuckDB scans / Windows runtime remains high and should be measured before scaling this audit method further.
- H3 clean-tree model verification is incomplete: the matrix recorded 24 independent preflights, each waited 20 checks, and all skipped before launch because available RAM ranged from 1.726 to 2.105 GiB. Do not treat historical H2 metrics as H3 measurements.
- The local M2 Part 4 synthetic search benchmark succeeded at 10K–100K, but it is not large-data or real Lending Club verification. Search orchestration currently coordinates separate generated candidate/rung scripts; a single portable artifact replay of the full coordinator remains outstanding. The dummy memory estimate exceeded measured worker RSS beyond benchmark calibration tolerance because it includes hash-scan costs already avoided by shared runner hash verification.
- Fresh label-encoded 3-model Lending Club runs, leakage artifacts, package verification, and real-file analyzer cost-model validation still require an adequately resourced measurement. Existing source-level fixes and historical audits do not establish those fresh results.

## Round-3 implementation notes

- Generated classification code now encodes labels using the ordered class list stored in `config.json`; predictions and class probabilities are mapped back to original labels. Hostile labels remain JSON data, never Python source.
- CSV conversion now uses DuckDB typed-read rejection to identify sparse interior summary records, validates sparse shape before removal, and promotes VARCHAR columns only when every non-null value satisfies the strict numeric grammar. Fixture coverage includes interior summaries, sparse numerics, leading-zero codes and a string target.
- Wide duplicate counts use dual salted 64-bit hashes; narrow tables and explicit exact requests retain exact grouping. Sampled category entropy uses Miller-Madow correction and is labeled approximate.
- The runner verifies dataset identity once before training scripts and exposes that state in run metadata. Generated subprocesses use `-B` and `PYTHONDONTWRITEBYTECODE`; manifest verification ignores only Python bytecode/cache artifacts.
- These code changes are not yet accompanied by round-3 Lending Club timings, run metrics or real-file EDA measurements; prior audit data remain historical.
- Round-3 measurements are now available for a fresh local ingest, profile and full/binary EDA, but they were taken with a dirty worktree before the follow-up batching/cost-model commit. Ingest was 184.35 s / 1,911.2 MB for 2,260,668 rows; full profile was 71.35 s / 910.7 MB; full EDA was 21.11 s / 318.9 MB and binary EDA 60.68 s / 743.7 MB. The original CSV has 33 sparse summary records meeting the configured removal rule, so it does not produce the task's expected 2,260,697 row count.
- Round-3 training matrix remains unmeasured: available RAM did not provide safe headroom for the requested 2–4 GB process budgets. Do not treat historical H2 results as round-3 evidence.
- Fresh full profile/EDA measurement is not clean-tree evidence and did not meet the profile targets (60 s and 1.2 GB); EDA numerical analysis takes 16.23 s on the full schema. Ingestion target (<90 s and <1.5 GB) was also missed.
- Sampled process-tree RSS can exceed DuckDB's `memory_limit` and the nominal ResourceBudget because the DuckDB limit covers its buffers, not the full Python/Arrow process. The 0.5 GB ingestion/hash results above are a concrete example.
- Preprocessing benchmark stage runs currently include unmeasured profile/classify/plan setup in the subprocess RSS peak; operation wall times and in-process stage RSS are reported separately. Do not interpret process-level peak RSS as the isolated stage peak.
- The 1 GB calibration failed the no-spill and <=0.85 RSS/budget criterion at fractions 0.5, 0.6, and 0.7; the supported minimum was raised to 2 GB, where fraction 0.7 passed all four scenarios without spilling.
- The corrected clean-tree matrix on `6088b3dd479bcd8bf4aa549e33085b6c04059c86` completed all 12 runs. Maximum whole-run RSS was 1,928.2 MB at 3 GB (0.628 ratio) and 1,528.1 MB at 2 GB (0.746); no trial crossed 85%, no logistic job was killed, and maximum observed watchdog overshoot was 0 MB. All 36 estimate/peak comparisons were within 1.0-1.6x.
- `approx_count_distinct` expected range for high-cardinality columns uses the generator's documented 50,000 levels and intended null rate; the metadata sidecar records role/null rate but not the cardinality count.

## Benchmarks

M0-M1 results are carried forward in [docs/benchmarks.md](docs/benchmarks.md). The corrected matrix is in [benchmarks/results/latest.json](benchmarks/results/latest.json), measured on clean code commit `6088b3dd479bcd8bf4aa549e33085b6c04059c86`. All 12 trials succeeded. At 2M, the shared train sample was 956,569 rows at 3 GB and 563,508 at 2 GB; Logistic validation AP was 0.334728 and 0.334677, converged in 28 and 27 iterations. A 2M generated-source replay matched validation metrics exactly in 36.624 s; prediction equality was not measured for this task.

## How to update this file

Move finished items to **Done**, refresh **Next up**, record new decisions with an ADR link, add open questions, and bump **Last updated**.
