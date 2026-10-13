# M2 Part 7 reliability audit

## Coverage checklist

| Requirement | Implementation | Verification evidence | Classification / limitation |
|---|---|---|---|
| Reusable analysis presets | `src/glassbox/eda/presets.py`, `glassbox eda --preset` | `tests/unit/test_eda_presets.py`; 5K EDA lifecycle measurement below | Implemented and locally verified. Custom YAML is capped at 64 KiB, safe-loaded, strict, duplicate/alias/tag/non-finite/unknown-field rejecting. |
| Analyzer failure isolation | `src/glassbox/eda/scheduler.py` | `tests/unit/test_eda_framework.py`, `tests/unit/test_eda_advanced.py` | Exceptions become per-analyzer FAILED results. Deadlines are cooperative inside analyzers; the in-process scheduler cannot preempt arbitrary hung Python code. |
| Analyzer cache corruption | Scheduler validates cached JSON plus analyzer/version identity | `test_corrupt_analysis_cache_is_ledgered_and_recomputed` | Implemented and locally verified; corrupt cache is Ledgered and recomputed. Cache writes use a temp file and atomic replace in `LocalDatasetStorage`. |
| Ingestion faults and cleanup | `src/glassbox/ingest/registry.py`, `src/glassbox/storage/local.py` | `tests/unit/test_ingest.py`: malformed/missing inputs, disk preflight, storage failure cleanup, interrupted conversion cleanup; `tests/unit/test_engine.py`: corrupt Parquet | Controlled exception/interrupt cleanup verified. A forced OS process kill and startup scavenging of orphan staging directories remain unverified. Dataset publication uses staged directory rename before metadata registration. |
| Plan tamper / stale approval / resource recheck | `src/glassbox/plans/schema.py`, `src/glassbox/cli/main.py`, `src/glassbox/experiments/run_experiment.py` | `tests/unit/test_plan_schema.py`, `tests/unit/test_plan_cli.py` | Implemented and locally verified. Invalid pending/tampered plans are rejected before generated training starts. |
| Search and generated-script failures | `src/glassbox/experiments/search_runtime.py`, `src/glassbox/orchestration/runner.py`, generated `search.py` | `tests/unit/test_model_search.py`, `tests/unit/test_generator.py`, `tests/unit/test_artifacts_runner.py`, `tests/unit/test_generated_experiment_run.py` | Candidate errors, timeout, corrupt/non-finite output, all-failed state and child cleanup have focused tests. OS-level OOM pressure is simulated rather than induced. |
| Package publication | `src/glassbox/artifacts/package.py` | `test_interrupted_package_build_does_not_publish_partial_directory`; manifest tests in `tests/unit/test_experiment_core.py` | Package is assembled in a sibling staging directory and renamed only after manifest creation. Controlled write interruption cleans staging. A hard process termination can leave an unpublished staging directory; it cannot create the final destination. No orphan scavenger exists. |
| Artifact and report input validation | `src/glassbox/artifacts/package.py`, `src/glassbox/reporting/` | `tests/unit/test_experiment_core.py`, `tests/unit/test_reporting.py` | Missing/modified/extra package files are detected; hostile HTML evidence is escaped; oversized/malformed evidence is rejected; reports use recorded JSON only. Corrupt manifest JSON raises an explicit parse failure. |
| Resource limits | `ResourceBudget`, planner, `src/glassbox/orchestration/runner.py`, ingestion preflight | `tests/unit/test_engine.py`, `tests/unit/test_artifacts_runner.py`, `tests/unit/test_benchmarks.py`, plan tests | Budget validation, planner thresholds, sampled process-tree watchdog, timeout, process-tree cleanup, DuckDB disk preflight and generated thread settings are covered. No cross-process top-level run semaphore exists; simultaneous CLI runs may compete for host resources. |
| End-to-end standard workflow | Existing plan lifecycle plus EDA additions in `tests/unit/test_plan_cli.py` | 5K deterministic dataset: ingest, preset EDA/leakage/quality/target, saved evidence/report, plan override, validate, approve, generated standard run, lockbox metrics, manifest, isolated replay, experiment report | Implemented and locally verified. Metrics, prediction sample, partition identity, plan identity and manifest are compared to recorded package evidence. |
| Successive-halving workflow | Generated experiment/search path | Search integration/replay in `tests/unit/test_generated_experiment_run.py`; measured in the reliability benchmark | Implemented and locally verified as a separate search test/scenario; deliberately not duplicated into the already broad standard lifecycle test. |
| Reproducibility | Dataset/config/plan hashes, deterministic analyzer sampling, split identity, generated scripts, report renderer | Preset tests, plan/search replay tests, reporting tests, benchmark below | Same-host replay comparisons passed for the recorded fixtures. See reproducibility classes below; no universal cross-machine bitwise guarantee. |
| Scale and Lending Club | Existing recorded benchmark suite and H3 audit | `docs/benchmarks.md`, `docs/audits/lending-club-model-runs.md` | Historical 100K–2M EDA/model benchmarks remain valid for their recorded commits. H3 Logistic/LightGBM real-data verification is still resource-blocked. No new 1M+ or Lending Club training was run here. |

## Measured local workflow

`benchmarks/plan_gate.py` was run from a clean tree at commit
`76e677f931dde3ed84a764ad8ca1fb447fd54271` (`dirty=false`) on Windows 11,
Python 3.12.10, 12 logical CPUs and 8,301,043,712 bytes physical RAM. The
deterministic 5,000-row, 3-column fixture with seed 407 used 2 GB configured memory, 1 thread,
and a 15-minute operation limit. It ran target/quality/leakage EDA using the
`thorough` preset, rendered the EDA report, generated/validated/approved a plan,
executed its standard training scripts, verified the package, replayed the
winner's generated `training.py` in isolation, and ran a separate two-candidate,
two-round successive-halving experiment sequentially. The ignored raw JSON is
`benchmarks/results/audit/m2-reliability.json`.

| Measurement | Recorded value |
|---|---:|
| Whole process-tree wall time | 33.8483411 s |
| Peak process-tree RSS | 445.21484375 MiB |
| Peak sampled Glassbox temp-directory disk use | 30,441 bytes |
| Ingest | 0.1714470 s |
| EDA (`target`, `quality`, `leakage`) | 0.4707769 s |
| EDA HTML report | 0.0531714 s; 39,145 bytes |
| Plan generation / validation / approval | 0.3438701 / 0.0920791 / 0.1207949 s |
| Canonicalization | 0.0002703 s |
| Approval-gated standard training | 8.9995086 s |
| Isolated generated `training.py` replay | 3.0640285 s; 173.109375 MiB peak RSS |
| Separate successive-halving run | 16.8135500 s; completed |
| Standard package size | 145,799 bytes |
| Manifest | Passed |
| Validation metrics / validation prediction sample / partition identity | Identical on replay |
| Approved and executed plan identity | Matched: `106239792bb54aa880422b69d8fdd55e192a0aba51b892f73e3a0d015d922071` |

Temporary directory size is sampled every 50 ms during the worker; shorter-lived
files between samples may not have been observed. This fixture is
functional evidence only, not a scale or resource-calibration claim.

## Determinism and recovery guarantees

- **Byte-identical where verified:** canonical plan identity for the same
  executable plan; report HTML for identical evidence/configuration. Preset
  identity is SHA-256 over canonical validated configuration and excludes
  timestamps and source paths.
- **Numerically/data identical where verified:** the local standard replay
  compared validation metric JSON, the saved validation prediction sample and
  partition identity; all matched. Search replay tests compare round/candidate
  decisions and generated outputs on their fixture.
- **Environment-dependent:** wall time, RSS, temp disk, platform/package
  metadata, and any floating-point/model behavior across different numerical
  libraries or CPU architectures.
- **Not guaranteed:** bit-identical model serialization or predictions across
  arbitrary machines/library versions; resource behavior under competing
  processes; interruption recovery after forced OS termination.

Filesystem writes stage data before publication, cache values are atomically
replaced, and package creation now atomically renames a complete staged
directory. Python exceptions and `KeyboardInterrupt` clean their staging
directories. A forced process termination may leave an unreferenced staging
directory; it is not registered or published, and automatic startup cleanup is
not implemented. Top-level concurrent runs are not serialized, so users should
run heavy local experiments sequentially until a concurrency policy is added.

## Deferred cloud verification checklist

Do not execute this checklist locally as part of M2 Part 7. Keep the exact
commit, dataset fingerprint, configuration, host, budgets, per-stage time, peak
process-tree RSS, peak temporary disk, exit reason, metrics and artifact
verification with each result.

| Workload | Deferred run | Acceptance evidence |
|---|---|---|
| Synthetic row scaling | 1M, 2M, 5M rows at 4/8/16 GB; optional 10M stress run | Successful/failed/skipped status, estimate vs measured RSS, watchdog margin, spill/temp disk, stage time and output identity for each budget. |
| Lending Club H3 | Logistic and LightGBM on the recorded binary subset with explicit leakage exclusions and comparable no-exclusion controls | Dataset lineage reconciled first; resource-safe preflight; validation-only selection; one-use test evaluation; generated package prediction, manifest and isolated replay. Do not substitute historical H2 metrics. |
| Temporal credit-risk evaluation | `issue_d` chronological split with prediction-time feature review | Partition chronology/identity, embargo, feature availability audit, class counts and validation/test results; a date column alone is not proof of leakage freedom. |
| Wide/high-cardinality tables | Synthetic wide and high-cardinality cases at 4/8/16 GB | Planner estimates, selected/skipped columns and pairs, time/RSS/temp disk, bounded report size and deterministic outputs. |
| Host-pressure fault matrix | Controlled process failures, watchdog timeout/memory termination, disk-full and concurrent-run contention | No published partial dataset/package; structured failure evidence; child cleanup; safe retry; measured overshoot and remaining host resources. Never kill unrelated processes. |
| Data lineage | Resolve the 33-row full Lending Club discrepancy | Reconcile source and derived fingerprints/counts without modifying the source; preserve prior lineage records and explain the difference. |
| M4 (only after that milestone exists) | Out-of-core training on 2M+ rows under bounded memory | Batch/source correctness, bounded RSS and temp disk, one-use lockbox, metric comparison to supported in-memory baseline, package replay. |

### Milestone decision

M2 remains **In progress**. Local functional evidence now covers presets, a
complete standard approval-gated workflow, a separate successive-halving
workflow, cache corruption recovery, and atomic package publication. M2 is not
locally closed because concurrent top-level resource coordination and hard-kill
orphan recovery lack an implemented policy/verification; large-scale and H3
Lending Club model verification are also still deferred/resource-blocked. No
claim of production-scale reliability is made.
